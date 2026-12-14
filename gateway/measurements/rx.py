"""Measurement receiver (stage 3): RSSI, lost frames and PER for one measurement point.

Preview:      uv run python -m measurements.rx --listen
Measurement:  uv run python -m measurements.rx --dist 2 --label LOS --out ../measurements/2026-12-08_LOS
"""
import argparse
import csv
import math
import os
from datetime import datetime

from radio.sx1276 import SX1276, load_params
from measurements import frame


def mean_dbm(values):
    """Average power in linear scale (mW), result in dBm."""
    mw = [10 ** (v / 10) for v in values]
    return 10 * math.log10(sum(mw) / len(mw))


def append_csv(path, header, rows):
    """Append rows to a CSV file, writing the header only when the file is new."""
    new_file = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(header)
        writer.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description="Measurement receiver: RSSI and PER")
    ap.add_argument("--listen", action="store_true", help="preview only, nothing is saved")
    ap.add_argument("--dist", type=float, help="transmitter-receiver distance [m]")
    ap.add_argument("--label", default="", help="scenario: LOS, NLOS, ADJ+1, ...")
    ap.add_argument("--out", help="output directory")
    ap.add_argument("--expected", type=int, default=100, help="frames sent by the transmitter in one series")
    ap.add_argument("--idle", type=float, default=5.0, help="end the series after this many seconds of silence")
    args = ap.parse_args()
    if not args.listen and (args.dist is None or not args.out):
        ap.error("give --dist and --out, or use --listen")

    params = load_params()
    radio = SX1276(params)
    radio.start_rx()
    print(f"Receiving on {params['RF_FREQUENCY'] / 1e6:.3f} MHz, "
          f"FSK {params['FSK_DATARATE'] // 1000} kb/s. Ctrl+C to stop.")

    rows, seqs, rssi_all = [], set(), []
    crc_errors = foreign = 0
    last_rx = None
    try:
        while True:
            result = radio.receive(timeout=0.5)
            now = datetime.now()
            if result is None:
                if not args.listen and last_rx and (now - last_rx).total_seconds() > args.idle:
                    break                                   # transmitter finished the series
                continue
            last_rx = now
            payload, crc_ok, rssi = result
            t = now.strftime("%H:%M:%S.%f")[:-3]

            if not crc_ok:                                  # signal arrived, but corrupted
                crc_errors += 1
                rssi_all.append(rssi)
                rows.append([now.isoformat(), args.label, args.dist, "", f"{rssi:.1f}", 0])
                print(f"{t}  CRC ERROR          RSSI {rssi:6.1f} dBm")
                continue

            fields = frame.parse(params, payload)
            if fields is None:                              # valid frame, but not a measurement one
                foreign += 1
                print(f"{t}  foreign frame ({len(payload)} B)  RSSI {rssi:6.1f} dBm  {payload!r}")
                continue

            seqs.add(fields["seq"])
            rssi_all.append(rssi)
            rows.append([now.isoformat(), args.label, args.dist, fields["seq"], f"{rssi:.1f}", 1])
            print(f"{t}  seq {fields['seq']:5d}  RSSI {rssi:6.1f} dBm  "
                  f"channel {fields['channel']:+d}  power {fields['tx_power']} dBm")
            if not args.listen and max(seqs) >= args.expected - 1:
                break                                       # last frame of the series received
    except KeyboardInterrupt:
        pass
    finally:
        radio.close()

    if args.listen:
        return

    # ------------------------------------------------ summary of the measurement point
    sent = max(args.expected, max(seqs) + 1 if seqs else 0)
    received = len(seqs)
    lost = sent - received                                  # includes frames with CRC errors
    per = lost / sent
    rssi_avg = mean_dbm(rssi_all) if rssi_all else float("nan")

    print(f"\n=== {args.label}, d = {args.dist} m ===")
    print(f"sent: {sent}   received: {received}   CRC errors: {crc_errors}   lost: {lost}")
    print(f"PER: {100 * per:.1f} %   mean RSSI: {rssi_avg:.1f} dBm")

    os.makedirs(args.out, exist_ok=True)
    append_csv(os.path.join(args.out, "frames.csv"),
               ["time", "label", "distance_m", "seq", "rssi_dBm", "crc_ok"], rows)
    append_csv(os.path.join(args.out, "points.csv"),
               ["time", "label", "distance_m", "sent", "received", "crc_errors",
                "lost", "per", "rssi_mean_dBm"],
               [[datetime.now().isoformat(timespec="seconds"), args.label, args.dist,
                 sent, received, crc_errors, lost, f"{per:.4f}", f"{rssi_avg:.2f}"]])
    print(f"Saved to {args.out}/")


if __name__ == "__main__":
    main()
