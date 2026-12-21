"""Measurement receiver (stage 3): RSSI, lost frames and PER per measurement point.

Preview:        uv run python -m measurements.rx --listen
One point:      uv run python -m measurements.rx --dist 2 --label LOS --out ../measurements/LOS
Walk a route:   uv run python -m measurements.rx --plan 1,2,4,8,16,32 --label LOS --out ../measurements/LOS
Interference:   uv run python -m measurements.rx --dist 4 --label J+1 --scan --note "TX-RX 2 m" --out ...

--plan: the n-th series of the transmitter (lab_meas, button B1; series numbers grow from 1 after
reset) is the n-th distance on the list, counted from the first series received. A series that
never arrives (out of range) is saved with PER 100 %.

--scan: before each series, mean RSSI on channels -2..+2 (the jammer's channel stands out).
The gateway service must be stopped while measuring (both use the radio).
"""
import argparse
import csv
import math
import os
import signal
import time
from datetime import datetime

from radio.sx1276 import SX1276, load_params
from measurements import frame

SCAN_CHANNELS = (-2, -1, 0, 1, 2)
FRAMES_HEADER = ["time", "label", "distance_m", "series", "seq", "rssi_dBm", "crc_ok"]
POINTS_HEADER = ["time", "label", "distance_m", "series", "sent", "received", "crc_errors", "lost", "per",
                 "rssi_mean_dBm", "rssi_min_dBm", "rssi_max_dBm",
                 "scan_m2_dBm", "scan_m1_dBm", "scan_0_dBm", "scan_p1_dBm", "scan_p2_dBm", "note"]


JAM_MIN_DBM = -80.0         # --jam-channel: weaker than this = jammer off (background about -87 dBm)


def mean_dbm(values):
    """Average power in linear scale (mW), result in dBm."""
    mw = [10 ** (v / 10) for v in values]
    return 10 * math.log10(sum(mw) / len(mw))


def append_csv(path, header, rows):
    """Append rows to a CSV file, writing the header only when the file is new.

    fsync: the gateway is often unplugged right after the last point; without it the page cache
    was lost on 15.12 and the last point turned into NUL bytes (restored from rx.log)."""
    new_file = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(header)
        writer.writerows(rows)
        f.flush()
        os.fsync(f.fileno())


def scan(radio, dwell=0.4):
    """Mean RSSI [dBm] on channels -2..+2 (linear average, first 30 ms of each channel skipped)."""
    out = {}
    for k in SCAN_CHANNELS:
        radio.set_channel(k)
        radio.restart_rx()
        t0 = time.time()
        samples = []
        while time.time() - t0 < dwell:
            if time.time() - t0 > 0.03:
                samples.append(radio.rssi())
            time.sleep(0.005)
        out[k] = mean_dbm(samples)
    radio.set_channel(0)
    radio.restart_rx()
    return out


class Point:
    """One measurement point: frames of one series."""

    def __init__(self, label, dist, series, expected, scan_result=None):
        self.label, self.dist, self.series, self.expected = label, dist, series, expected
        self.scan = scan_result or {}
        self.seqs, self.rssi, self.rows = set(), [], []
        self.crc_errors = 0

    def add(self, now, seq, rssi, crc_ok):
        self.rssi.append(rssi)
        if crc_ok:
            self.seqs.add(seq)
        else:
            self.crc_errors += 1
        self.rows.append([now.isoformat(), self.label, self.dist, self.series,
                          "" if seq is None else seq, f"{rssi:.1f}", int(crc_ok)])

    def done(self):
        return bool(self.seqs) and max(self.seqs) >= self.expected - 1

    def save(self, out, note):
        sent = max(self.expected, max(self.seqs) + 1 if self.seqs else 0)
        received = len(self.seqs)
        lost = sent - received                              # includes frames with CRC errors
        per = lost / sent
        if self.rssi:
            stats = [f"{mean_dbm(self.rssi):.2f}", f"{min(self.rssi):.1f}", f"{max(self.rssi):.1f}"]
        else:
            stats = ["", "", ""]
        scan_cols = [f"{self.scan[k]:.1f}" if k in self.scan else "" for k in SCAN_CHANNELS]
        print(f"\n=== {self.label}, d = {self.dist} m, series {self.series} ===")
        print(f"sent: {sent}   received: {received}   CRC errors: {self.crc_errors}   lost: {lost}")
        print(f"PER: {100 * per:.1f} %   mean RSSI: {stats[0] or '-'} dBm\n")
        os.makedirs(out, exist_ok=True)
        append_csv(os.path.join(out, "frames.csv"), FRAMES_HEADER, self.rows)
        append_csv(os.path.join(out, "points.csv"), POINTS_HEADER,
                   [[datetime.now().isoformat(timespec="seconds"), self.label, self.dist, self.series,
                     sent, received, self.crc_errors, lost, f"{per:.4f}", *stats, *scan_cols, note]])


def print_scan(result):
    print("RSSI per channel: " + "  ".join(f"{k:+d}: {v:6.1f}" for k, v in result.items()) + " dBm")


def stop_on_signal(*_):
    raise KeyboardInterrupt


def main():
    # Started in the background by tools/stage3.sh (setsid ... &), the process inherits SIGINT as ignored;
    # both SIGINT and SIGTERM (tools/stage3.sh stop) must end it the same way: save the current point.
    signal.signal(signal.SIGINT, stop_on_signal)
    signal.signal(signal.SIGTERM, stop_on_signal)
    params = load_params()
    ap = argparse.ArgumentParser(description="Measurement receiver: RSSI and PER")
    ap.add_argument("--listen", action="store_true", help="preview only, nothing is saved")
    ap.add_argument("--dist", type=float, help="distance of this point [m] (TX-RX, or jammer-RX)")
    ap.add_argument("--plan", help="comma-separated distances [m], one per transmitter series")
    ap.add_argument("--label", default="", help="scenario: LOS, NLOS, J+1, J-2, ...")
    ap.add_argument("--note", default="", help="free text saved with each point (e.g. 'TX-RX 2 m')")
    ap.add_argument("--out", help="output directory")
    ap.add_argument("--expected", type=int, default=params["MEAS_SERIES_LEN"],
                    help="frames sent by the transmitter in one series")
    ap.add_argument("--idle", type=float, default=5.0, help="end a series after this many seconds of silence")
    ap.add_argument("--scan", action="store_true", help="RSSI on channels -2..+2 before each series")
    ap.add_argument("--jam-channel", type=int, help="with --scan: stop without a point if the jammer is "
                    "not heard on this channel (RSSI below JAM_MIN_DBM)")
    ap.add_argument("--max-wait", type=float, default=0.0,
                    help="one point: save PER 100 %% if no frame arrives within this many seconds (0 = wait)")
    args = ap.parse_args()
    plan = [float(x) for x in args.plan.split(",")] if args.plan else None
    if not args.listen and ((args.dist is None and plan is None) or not args.out):
        ap.error("give --dist or --plan, and --out; or use --listen")

    radio = SX1276(params)
    radio.start_rx()
    print(f"Receiving on {params['RF_FREQUENCY'] / 1e6:.3f} MHz, "
          f"FSK {params['FSK_DATARATE'] // 1000} kb/s. Ctrl+C to stop.")

    def do_scan():
        if not args.scan:
            return None
        result = scan(radio)
        print_scan(result)
        return result

    point = None            # current point
    first_series = None     # plan: series number of plan[0]
    last_series = None      # plan: series of the previous frame (a lower one = transmitter reset)
    next_index = 0          # plan: index of the next distance not yet measured
    scan_result = do_scan()
    if args.jam_channel is not None and scan_result and scan_result[args.jam_channel] < JAM_MIN_DBM:
        print(f"jammer not heard on channel {args.jam_channel:+d} ({scan_result[args.jam_channel]:.1f} dBm): "
              f"switch it on (B2) first, then run again. No point saved.")
        radio.close()
        raise SystemExit(2)
    if plan:
        print(f"Plan: {plan} m. Waiting for series 1 at {plan[0]} m.")
    last_rx = None
    start = datetime.now()
    try:
        while True:
            result = radio.receive(timeout=0.5)
            now = datetime.now()
            if (not plan and not args.listen and point is None and args.max_wait > 0
                    and (now - start).total_seconds() > args.max_wait):
                print(f"no frame within {args.max_wait:.0f} s")
                Point(args.label, args.dist, 0, args.expected, scan_result).save(args.out, args.note)
                break
            if result is None:
                if point and last_rx and (now - last_rx).total_seconds() > args.idle:
                    point.save(args.out, args.note)         # transmitter finished the series
                    point = None
                    if not plan:
                        break
                    if next_index >= len(plan):
                        break
                    scan_result = do_scan()
                    print(f"Waiting for the series at {plan[next_index]} m.")
                continue
            last_rx = now
            payload, crc_ok, rssi = result
            t = now.strftime("%H:%M:%S.%f")[:-3]

            if not crc_ok:                                  # signal arrived, but corrupted
                print(f"{t}  CRC ERROR          RSSI {rssi:6.1f} dBm")
                if point:
                    point.add(now, None, rssi, False)
                continue

            fields = frame.parse(params, payload)
            if fields is None:                              # valid frame, but not a measurement one
                text = payload.decode() if payload and all(32 <= b < 127 for b in payload) else ""
                print(f"{t}  foreign frame ({len(payload)} B)  RSSI {rssi:6.1f} dBm" + (f"  \"{text}\"" if text else ""))
                continue
            print(f"{t}  series {fields['series']:3d}  seq {fields['seq']:5d}  RSSI {rssi:6.1f} dBm  "
                  f"channel {fields['channel']:+d}  power {fields['tx_power']} dBm")
            if args.listen:
                continue

            s = fields["series"]
            if point is None or s != point.series:
                if point:                                   # a new series started before the idle timeout
                    point.save(args.out, args.note)
                if plan:
                    if first_series is None:
                        first_series = s
                    elif last_series is not None and s < last_series:
                        # transmitter reset: it counts from 1 again, its series is the next point of the plan
                        first_series = s - next_index
                        print(f"transmitter reset: series {s} -> {plan[min(next_index, len(plan) - 1)]} m")
                    last_series = s
                    idx = s - first_series
                    for missing in range(next_index, min(idx, len(plan))):   # series that never arrived
                        print(f"series {first_series + missing} ({plan[missing]} m) not received")
                        Point(args.label, plan[missing], first_series + missing, args.expected).save(
                            args.out, args.note)
                        next_index = missing + 1
                    if idx < next_index - 1 or idx >= len(plan) or (idx < next_index and point is None):
                        print(f"series {s} is outside the plan, ignored")
                        point = None
                        if next_index >= len(plan):
                            break
                        continue
                    point = Point(args.label, plan[idx], s, args.expected, scan_result)
                    next_index = idx + 1
                else:
                    point = Point(args.label, args.dist, s, args.expected, scan_result)
            point.add(now, fields["seq"], rssi, True)
            if point.done():
                point.save(args.out, args.note)
                point = None
                if not plan or next_index >= len(plan):
                    break
                scan_result = do_scan()
                print(f"Waiting for the series at {plan[next_index]} m.")
    except KeyboardInterrupt:
        if point and not args.listen:
            point.save(args.out, args.note)
    finally:
        radio.close()
    if plan and next_index < len(plan):
        print(f"Not measured: {plan[next_index:]} m")


if __name__ == "__main__":
    main()
