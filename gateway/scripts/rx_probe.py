"""Sonda odbiornika: słucha na jednym kanale i wypisuje każdą ramkę (bez kryptografii, bez bramki).

Do diagnostyki na RPi, gdy usługa bramki jest zatrzymana (moduł radiowy ma tylko jeden proces).
Przykład: ile kopii JOIN_REQ czujnika słychać na kanale 1 ze strażnikiem preambuły i bez niego
(docs/05-testy.md, rozdz. 6):

    cd gateway && .venv/bin/python scripts/rx_probe.py --channel 1 --seconds 90
    cd gateway && .venv/bin/python scripts/rx_probe.py --channel 1 --seconds 90 --no-preamble-guard

Kanał 0..4 = 868,1..868,5 MHz (2 = kanał spotkań 868,3 MHz).
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from proto.constants import FRAME_LEN, HOP_CHANNELS, HOP_RENDEZVOUS  # noqa: E402
from radio.sx1276 import REG_PAYLOAD_LENGTH, SX1276, load_params  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--channel", type=int, default=HOP_RENDEZVOUS, choices=range(HOP_CHANNELS))
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--no-preamble-guard", action="store_true", help="wyłącz strażnika preambuły (porównanie)")
    args = ap.parse_args()

    dev = SX1276(load_params())
    dev.write(REG_PAYLOAD_LENGTH, FRAME_LEN)
    dev.set_channel(args.channel - HOP_RENDEZVOUS)
    dev.restart_rx()
    guard = None if args.no_preamble_guard else 0.004
    good = bad = 0
    end = time.time() + args.seconds
    try:
        while time.time() < end:
            got = dev.receive(0.5, max_sync_wait_s=guard)
            if got:
                data, ok, rssi = got
                good, bad = good + ok, bad + (not ok)
                text = "".join(chr(b) if 32 <= b < 127 else "." for b in data)    # np. HELLO-ROLLER z lab_radio_tx
                print(f"{time.strftime('%H:%M:%S')} {len(data)} B, CRC {'OK' if ok else 'BŁĄD'}, "
                      f"rssi {rssi:.0f} dBm, nagłówek {data[:4].hex()}, tekst \"{text}\"", flush=True)
    finally:
        dev.close()
    print(f"kanał {args.channel}, strażnik preambuły {'nie' if guard is None else 'tak'}: ramek {good}, "
          f"złe CRC {bad}, restarty odbiornika: preambuła {dev.preamble_stuck}, ramka {dev.stuck}")


if __name__ == "__main__":
    main()
