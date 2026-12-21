"""Measurement transmitter on a Raspberry Pi (stage 3): a series of measurement frames.

Grove LoRa module on UART (gold RPi, useful signal in tasks 3-4):
    uv run python -m measurements.tx --grove /dev/serial0
RFM95W on SPI:
    uv run python -m measurements.tx

The frame format and FSK settings are the same as in node/firmware/apps/lab_meas.c (B1).
"""
import argparse
import time

from radio.sx1276 import SX1276, load_params
from measurements import frame


def main():
    params = load_params()
    ap = argparse.ArgumentParser(description="Measurement transmitter: one series of frames")
    ap.add_argument("--grove", metavar="PORT", help="Grove LoRa module on this UART (e.g. /dev/serial0)")
    ap.add_argument("--count", type=int, default=params["MEAS_SERIES_LEN"], help="frames in the series")
    ap.add_argument("--interval-ms", type=int, default=params["MEAS_TX_INTERVAL_MS"], help="frame spacing")
    ap.add_argument("--channel", type=int, default=0, help="channel k: RF_FREQUENCY + k * spacing")
    ap.add_argument("--power", type=int, default=params["TX_OUTPUT_POWER"], help="TX power [dBm], 2..17")
    ap.add_argument("--series", type=int, default=1, help="series number written into the frames")
    ap.add_argument("--delay", type=float, default=0.0, help="wait this many seconds before the first frame")
    args = ap.parse_args()

    if args.grove:
        from radio.grove_uart import GroveSX1276
        radio = GroveSX1276(params, port=args.grove)
    else:
        radio = SX1276(params)
    power = radio.set_tx_power(args.power)
    radio.set_channel(args.channel)
    f_mhz = radio.frequency / 1e6
    print(f"Series {args.series}: {args.count} frames every {args.interval_ms} ms, "
          f"{f_mhz:.3f} MHz (channel {args.channel:+d}), {power} dBm")

    sent = failed = 0
    try:
        time.sleep(args.delay)
        next_t = time.monotonic()
        for seq in range(args.count):
            payload = frame.build(params, seq, power, args.channel, args.series)
            if radio.send(payload):
                sent += 1
            else:
                failed += 1
                print(f"seq {seq}: TX timeout")
            if seq % 10 == 9 or seq == args.count - 1:
                print(f"  {seq + 1}/{args.count}")
            next_t += args.interval_ms / 1000
            time.sleep(max(0.0, next_t - time.monotonic()))
    except KeyboardInterrupt:
        print("interrupted")
    finally:
        radio.close()
    print(f"sent: {sent}, TX timeouts: {failed}")


if __name__ == "__main__":
    main()
