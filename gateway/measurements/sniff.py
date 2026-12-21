# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy"]
# ///
"""Passive frame decoder (laptop): what an eavesdropper with an SDR reads from our 868 MHz traffic.

Input: an IQ recording around 868 MHz, e.g. from URH (Record signal, saved as .complex16s or
.complex), SDR++ (Recorder, baseband, WAV int16) or hackrf_transfer (8-bit, .iq/.cs8):

    uv run gateway/measurements/sniff.py capture.complex16s --center 868.0 --rate 2.0

For every burst: channel, relative power, frequency error, and the frame after the physical layer is
undone exactly as an attacker would do it: FSK demodulation, preamble and sync word C1 94 C1,
de-whitening (PN9, x^9 + x^5 + 1, seed 0x1FF), CRC-16 check (CCITT, init 0x1D0F, inverted).
None of this needs a key; it only shows what is in clear:
- measurement frames (lab_meas, tx.py, type 0xB3): everything, including the "BIRC-STAGE" padding;
- system frames (44 B): the header (version, class, net_id, src, dst, fcnt, sid, ttl) in clear,
  the 24-byte payload as AES-CCM ciphertext and the 8-byte MIC.
"""
import argparse
import os
import wave

try:
    import numpy as np
except ImportError:     # pn9() and crc_ccitt_sx() work without numpy (gateway tests)
    np = None

BITRATE = 50_000
CHANNELS_MHZ = {-2: 868.1, -1: 868.2, 0: 868.3, 1: 868.4, 2: 868.5}
SYNC = bytes([0xC1, 0x94, 0xC1])
MEAS_TYPE = 0xB3
RG_FRAME_LEN = 44
CLASSES = {0: "JOIN_REQ", 1: "JOIN_ACK", 2: "DATA"}
SPS = 8                                  # samples per bit after decimation (400 kS/s)


def load(path, fmt):
    if fmt == "auto":
        # URH names count bits per complex sample: .complex16s = int8 I + int8 Q, .complex32s = 2 x int16
        fmt = {".complex": "f32", ".cf32": "f32", ".complex16s": "s8", ".complex16u": "u8",
               ".complex32s": "s16", ".complex32u": "u16", ".cs16": "s16", ".wav": "wav",
               ".iq": "s8", ".cs8": "s8", ".cu8": "u8"}.get(os.path.splitext(path)[1], "s8")
    if fmt == "wav":
        with wave.open(path) as w:
            assert w.getnchannels() == 2 and w.getsampwidth() == 2, "WAV: expected stereo int16 (I/Q)"
            raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    elif fmt == "f32":
        raw = np.fromfile(path, dtype=np.float32)
    elif fmt == "s16":
        raw = np.fromfile(path, dtype=np.int16).astype(np.float32) / 32768
    elif fmt == "u16":
        raw = (np.fromfile(path, dtype=np.uint16).astype(np.float32) - 32768) / 32768
    elif fmt == "u8":
        raw = (np.fromfile(path, dtype=np.uint8).astype(np.float32) - 128) / 128
    else:
        raw = np.fromfile(path, dtype=np.int8).astype(np.float32) / 128
    return raw[0::2] + 1j * raw[1::2]


def pn9(n):
    """Whitening sequence of the SX1276: PN9 x^9 + x^5 + 1, seed 0x1FF.

    Same generator as TI CC1101 (DN509), but each byte bit-reversed: FF 87 B8 59 B7 A1 CC 24 ...
    instead of FF E1 1D 9A ED 85 33 24 ... (found on a capture of frames with known content)."""
    key, out = 0x1FF, bytearray()
    for _ in range(n):
        out.append(int(f"{key & 0xFF:08b}"[::-1], 2))
        for _ in range(8):
            key = (key >> 1) | ((((key >> 5) ^ key) & 1) << 8)
    return bytes(out)


def crc_ccitt_sx(data):
    crc = 0x1D0F
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc ^ 0xFFFF


def bits_of(data):
    return np.unpackbits(np.frombuffer(data, dtype=np.uint8))


def lowpass(n_taps, cutoff, fs):
    t = np.arange(n_taps) - (n_taps - 1) / 2
    h = np.sinc(2 * cutoff / fs * t) * np.hamming(n_taps)
    return (h / h.sum()).astype(np.float32)


def bursts(iq, fs, block_s=100e-6, min_s=1e-3, thresh_db=12):
    """Bursts in the whole band: start and end sample of every stretch well above the noise."""
    blk = int(fs * block_s)
    n = len(iq) // blk
    p = (np.abs(iq[: n * blk]) ** 2).reshape(n, blk).mean(axis=1)
    noise = np.percentile(p, 20) + 1e-20
    on = p > noise * 10 ** (thresh_db / 10)
    edges = np.diff(np.concatenate(([0], on.astype(np.int8), [0])))
    starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
    for s, e in zip(starts, ends):
        if (e - s) * block_s >= min_s:
            yield max(0, (s - 2) * blk), min(len(iq), (e + 2) * blk), 10 * np.log10(p[s:e].mean())


def decode_burst(seg, fs, f_off_hz):
    """Mix the burst's channel to 0 Hz, demodulate FSK, find the sync word, read one packet."""
    dec = max(1, int(round(fs / (BITRATE * SPS))))
    n = np.arange(len(seg))
    x = seg * np.exp(-2j * np.pi * f_off_hz / fs * n)
    x = np.convolve(x, lowpass(8 * dec + 1, 60e3, fs), mode="same")[::dec]
    sps = fs / dec / BITRATE
    f = np.angle(x[1:] * np.conj(x[:-1]))                       # instantaneous frequency [rad/sample]
    strong = np.abs(x[1:]) > 0.3 * np.abs(x).max()
    if strong.sum() < 16 * sps:
        return None
    f0 = float(np.mean(f[strong]))                             # whitened data: as many 1s as 0s
    f_err = f0 * fs / dec / (2 * np.pi)
    soft = np.where(strong, f - f0, 0.0)
    pattern = bits_of(bytes([0xAA, 0xAA]) + SYNC).astype(np.float32) * 2 - 1
    tmpl = np.repeat(pattern, int(round(sps)))
    if len(soft) < len(tmpl) * 2:
        return None
    corr = np.correlate(soft, tmpl, mode="valid")
    start = int(np.argmax(np.abs(corr)))
    inverted = corr[start] < 0
    first = start + len(tmpl) + sps / 2                          # centre of the first bit after sync
    n_bits = int((len(soft) - first) / sps)
    if n_bits < 8:
        return None
    raw = (soft[(first + np.arange(n_bits) * sps).astype(int)] > 0).astype(np.uint8)
    if inverted:
        raw ^= 1
    data = np.packbits(raw[: n_bits // 8 * 8]).tobytes()
    white = pn9(len(data))
    plain = bytes(a ^ b for a, b in zip(data, white))
    length = plain[0]
    if len(plain) < 1 + length + 2:
        return {"f_err": f_err, "len": length, "crc": None, "body": plain[1:], "inverted": inverted}
    body = plain[1 : 1 + length]
    crc_rx = int.from_bytes(plain[1 + length : 3 + length], "big")
    return {"f_err": f_err, "len": length, "crc": crc_rx == crc_ccitt_sx(plain[: 1 + length]), "body": body,
            "inverted": inverted}


def describe(body):
    if len(body) == RG_FRAME_LEN:
        ver, cls = body[0] >> 4, body[0] & 0x0F
        src, dst = int.from_bytes(body[2:4], "big"), int.from_bytes(body[4:6], "big")
        fcnt, sid, ttl = int.from_bytes(body[6:10], "big"), body[10], body[11]
        return (f"{CLASSES.get(cls, f'cls {cls}')} v{ver} net {body[1]:02X} src {src:04X} -> dst {dst:04X} "
                f"fcnt {fcnt} sid {sid:02X} ttl {ttl} | szyfrogram {body[12:36].hex()} | MIC {body[36:44].hex()}")
    if len(body) >= 6 and body[0] == MEAS_TYPE:
        pad = body[6:].decode("ascii", "replace")
        return (f"POMIAR seq {int.from_bytes(body[1:3], 'big')} moc {int.from_bytes(body[3:4], 'big', signed=True)} dBm "
                f"kanał {int.from_bytes(body[4:5], 'big', signed=True)} seria {body[5]} \"{pad}\"")
    if body and all(32 <= b < 127 for b in body):
        return f'TEKST JAWNY "{body.decode()}"'
    return body.hex()


def main():
    ap = argparse.ArgumentParser(description="Decode our 868 MHz FSK frames from an IQ recording")
    ap.add_argument("iq")
    ap.add_argument("--center", type=float, default=868.0, help="tuning frequency [MHz]")
    ap.add_argument("--rate", type=float, default=2.0, help="sample rate [MS/s]")
    ap.add_argument("--format", default="auto", choices=["auto", "f32", "s16", "u16", "s8", "u8", "wav"])
    ap.add_argument("--all", action="store_true", help="also print bursts without a valid packet")
    args = ap.parse_args()

    fs = args.rate * 1e6
    iq = load(args.iq, args.format)
    print(f"{args.iq}: {len(iq) / fs:.1f} s, {fs / 1e6:.1f} MS/s, środek {args.center:.3f} MHz")
    ok = total = 0
    per_channel = {}
    for s, e, p_db in bursts(iq, fs):
        seg = iq[s:e]
        spec = np.abs(np.fft.fftshift(np.fft.fft(seg * np.hanning(len(seg))))) ** 2
        freqs = np.fft.fftshift(np.fft.fftfreq(len(seg), 1 / fs))
        # peak of the spectrum smoothed over ~100 kHz (one channel); a centroid would be pulled
        # towards the tuning frequency by the noise of the whole band when the burst is weak
        width = max(1, int(100e3 / (fs / len(seg))))
        smooth = np.convolve(spec, np.ones(width) / width, mode="same")
        f_peak = args.center + float(freqs[np.argmax(smooth)]) / 1e6
        k = min(CHANNELS_MHZ, key=lambda c: abs(CHANNELS_MHZ[c] - f_peak))
        if abs(CHANNELS_MHZ[k] - f_peak) > 0.06:
            if args.all:
                print(f"{s / fs:8.3f} s  poza kanałami ({f_peak:.3f} MHz)  {p_db:6.1f} dBFS")
            continue
        total += 1
        r = decode_burst(seg, fs, (CHANNELS_MHZ[k] - args.center) * 1e6)
        head = f"{s / fs:8.3f} s  kanał {k:+d} ({CHANNELS_MHZ[k]:.1f})  {p_db:6.1f} dBFS"
        if r is None or r["crc"] is None:
            if args.all:
                print(f"{head}  brak pełnego pakietu")
            continue
        crc = "CRC OK " if r["crc"] else "CRC ZŁE"
        ok += r["crc"]
        per_channel[k] = per_channel.get(k, 0) + 1
        print(f"{head}  Δf {r['f_err'] / 1e3:+5.1f} kHz  dł. {r['len']:2d}  {crc}  {describe(r['body'])}")
    print(f"\nimpulsy na kanałach: {total}, pakiety z poprawnym CRC: {ok}, "
          f"na kanał: {', '.join(f'{k:+d}: {v}' for k, v in sorted(per_channel.items())) or '-'}")


if __name__ == "__main__":
    main()
