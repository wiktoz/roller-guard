# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "matplotlib"]
# ///
"""Stage 3 analysis (laptop): power-law model, d_max, interference d_min, plots and Typst rows.

    uv run gateway/measurements/analyze.py --los measurements/LOS --nlos measurements/NLOS \
        --jam-near measurements/J_blisko --jam-far measurements/J_daleko --out sprawozdanie/wyniki

Input: points.csv written by measurements/rx.py (one row per series).

Model (sprawozdanie, eq. model): P_r(d) = P_r(d0) - 10 n log10(d/d0) + X_sigma, fitted by least squares
on the mean RSSI of points with at least one frame received. P_min is the lowest mean RSSI among points
with PER <= 10 % (LOS and NLOS together: it is a property of the receiver); d_max follows from eq. dmax.
Interference: d_min is the smallest jammer distance from which every series (that one and all farther)
was received without loss; C/I = useful RSSI - jammer RSSI on its channel (rx.py --scan).
"""
import argparse
import csv
import math
import os
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt     # noqa: E402
from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter  # noqa: E402
import numpy as np                  # noqa: E402

OLIVE, OLIVE_LIGHT, INK, RED, GRID = "#6B6C34", "#A2A372", "#262712", "#B3361F", "#DCDDC6"
F0_MHZ, SPACING_MHZ = 868.3, 0.1
PER_LIMIT = 0.10


def num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return math.nan


def load(path):
    """points.csv of one directory, or of several joined with commas (one scenario measured in parts)."""
    rows = []
    for one in path.split(","):
        with open(os.path.join(one, "points.csv")) as f:
            rows += list(csv.DictReader(f))
    for r in rows:
        for k in ("distance_m", "sent", "received", "crc_errors", "per", "rssi_mean_dBm",
                  "scan_m2_dBm", "scan_m1_dBm", "scan_0_dBm", "scan_p1_dBm", "scan_p2_dBm"):
            r[k] = num(r.get(k))
    return rows


def fmt(x, nd=1):
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{nd}f}".replace(".", ",")


def distance_axis(ax, distances):
    """Log axis labelled with the measured distances (1; 1,5; 2 ...) instead of 10^0, 10^1."""
    ax.set_xscale("log")
    ticks = sorted(set(distances))
    shown, last = set(), None
    for v in ticks:                             # skip a label that would overlap the previous one (25 / 28)
        if last is None or math.log10(v / last) >= 0.05:
            shown.add(v)
            last = v
    ax.xaxis.set_major_locator(FixedLocator(ticks))
    ax.xaxis.set_major_formatter(FuncFormatter(
        lambda v, _: f"{v:g}".replace(".", ",") if any(abs(v - t) < 1e-9 for t in shown) else ""))
    ax.xaxis.set_minor_formatter(NullFormatter())


def fit(points, d0):
    """Least squares on points with RSSI: returns (P_r(d0), n, sigma)."""
    pts = [p for p in points if not math.isnan(p["rssi_mean_dBm"]) and p["distance_m"] > 0]
    x = np.array([10 * math.log10(p["distance_m"] / d0) for p in pts])
    y = np.array([p["rssi_mean_dBm"] for p in pts])
    if len(pts) < 2 or np.ptp(x) == 0:
        return math.nan, math.nan, math.nan
    a, b = np.polyfit(x, y, 1)                  # y = a x + b, a = -n
    res = y - (a * x + b)
    sigma = float(np.sqrt(np.sum(res ** 2) / max(1, len(pts) - 2)))
    return float(b), float(-a), sigma


def propagation(scenarios, d0, pmin_override, out, compare=None):
    """compare: {name: points} drawn for comparison only (e.g. a rejected first run), not in P_min."""
    good = [p for pts in scenarios.values() for p in pts
            if p["per"] <= PER_LIMIT and not math.isnan(p["rssi_mean_dBm"])]
    pmin = pmin_override if pmin_override is not None else (min(p["rssi_mean_dBm"] for p in good) if good else math.nan)
    reached = any(p["per"] > PER_LIMIT for pts in scenarios.values() for p in pts)
    print(f"\nP_min = {pmin:.1f} dBm" + ("" if pmin_override is None else " (given)") +
          ("" if reached or pmin_override is not None else
           "  [no point with PER > 10 %: P_min is an upper bound, d_max a lower bound]"))

    model = {}
    for name, pts in scenarios.items():
        pts.sort(key=lambda p: p["distance_m"])
        p0, n, sigma = fit(pts, d0)
        dmax = d0 * 10 ** ((p0 - pmin) / (10 * n)) if n and not math.isnan(n) else math.nan
        ok = [p["distance_m"] for p in pts if p["per"] <= PER_LIMIT]
        model[name] = (p0, n, sigma, dmax, max(ok) if ok else math.nan)

        print(f"\n// ---- {name}: tabela pomiarów (tab:{name.lower()})")
        for p in pts:
            extra = "[], " if name == "NLOS" else ""
            print(f"    [{fmt(p['distance_m'], 1)}], {extra}[{int(p['sent'])}], [{int(p['received'])}], "
                  f"[{int(p['crc_errors'])}], [{fmt(100 * p['per'])}], [{fmt(p['rssi_mean_dBm'])}],")
    print("\n// ---- tab:model")
    for name, (p0, n, sigma, dmax, dok) in model.items():
        print(f"    [{name}], [{fmt(d0, 0)}], [{fmt(p0)}], [{fmt(n, 2)}], [{fmt(sigma)}], [{fmt(dmax, 0)}],"
              f"   // największa odległość z PER <= 10 %: {fmt(dok, 1)} m")

    # RSSI(log d) with the fitted lines
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    colors = {"LOS": OLIVE, "NLOS": RED}
    for name, pts in scenarios.items():
        c = colors.get(name, INK)
        ok = [p for p in pts if not math.isnan(p["rssi_mean_dBm"])]
        ax.scatter([p["distance_m"] for p in ok], [p["rssi_mean_dBm"] for p in ok], color=c, zorder=3,
                   label=f"{name}: pomiar")
        p0, n, sigma, dmax, _ = model[name]
        if not math.isnan(n):
            d = np.logspace(math.log10(min(p["distance_m"] for p in ok)),
                            math.log10(max(max(p["distance_m"] for p in ok), dmax if not math.isnan(dmax) else 0)), 100)
            ax.plot(d, p0 - 10 * n * np.log10(d / d0), color=c, lw=1.6,
                    label=f"{name}: model n = {n:.2f}".replace(".", ","))
    floor = (pmin if not math.isnan(pmin) else min(p["rssi_mean_dBm"] for p in good)) - 4
    for name, pts in scenarios.items():         # series sent but nothing received: no RSSI, mark below P_min
        lost = [p["distance_m"] for p in pts if math.isnan(p["rssi_mean_dBm"])]
        if lost:
            ax.scatter(lost, [floor] * len(lost), color=colors.get(name, INK), marker="x", s=50, zorder=3,
                       label=f"{name}: brak odbioru (PER 100 %)")
    for (name, pts), marker in zip((compare or {}).items(), "s^Dv"):    # each extra run its own marker
        ok = [p for p in pts if not math.isnan(p["rssi_mean_dBm"])]
        ax.scatter([p["distance_m"] for p in ok], [p["rssi_mean_dBm"] for p in ok], facecolors="none",
                   edgecolors=OLIVE_LIGHT if marker == "s" else INK, marker=marker, s=44, zorder=2, label=name)
    if not math.isnan(pmin):
        ax.axhline(pmin, color=INK, ls="--", lw=1, label=f"P_min = {pmin:.1f} dBm".replace(".", ","))
    distance_axis(ax, [p["distance_m"] for pts in [*scenarios.values(), *(compare or {}).values()] for p in pts])
    ax.set_xlabel("odległość d [m]")
    ax.set_ylabel("średnie RSSI [dBm]")
    ax.grid(True, which="both", color=GRID, lw=0.6)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "rssi-odleglosc.svg"))
    plt.close(fig)
    return model, pmin


def interference(name, pts, out):
    by_label = defaultdict(list)
    for p in pts:
        by_label[p["label"]].append(p)
    scan_col = {-2: "scan_m2_dBm", -1: "scan_m1_dBm", 1: "scan_p1_dBm", 2: "scan_p2_dBm"}
    print(f"\n// ---- zakłócenia, {name}")
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    styles = {1: ("-", OLIVE), 2: ("--", OLIVE_LIGHT), -1: ("-", RED), -2: ("--", "#D98C7E")}
    summary = []
    for label in sorted(by_label, key=lambda s: (abs(int(s[1:])) if s[1:].lstrip("+-").isdigit() else 9, s)):
        try:
            k = int(label.lstrip("Jj"))
        except ValueError:
            print(f"   (pomijam etykietę {label!r}: oczekiwane J+1, J-1, J+2, J-2)")
            continue
        series = sorted(by_label[label], key=lambda p: p["distance_m"])
        if k == 0:                                          # reference point, jammer off
            for p in series:
                print(f"   // odniesienie bez zakłóceń: PER {fmt(100 * p['per'])} %, RSSI {fmt(p['rssi_mean_dBm'])} dBm")
            continue
        dmin = math.nan
        for i, p in enumerate(series):
            if all(q["per"] == 0 for q in series[i:]):
                dmin = p["distance_m"]
                break
        at = next((p for p in series if p["distance_m"] == dmin), None)
        ci = at["rssi_mean_dBm"] - at[scan_col[k]] if at and k in scan_col else math.nan
        summary.append((k, dmin, ci))
        f = F0_MHZ + k * SPACING_MHZ
        for p in series:
            pj = p[scan_col[k]] if k in scan_col else math.nan
            print(f"    [{k:+d} kanał{'y' if abs(k) == 2 else ''}], [{fmt(f, 1)}], "
                  f"[{fmt(p['distance_m'], 2)}], [{int(p['sent'])}], [{int(p['received'])}], [{fmt(100 * p['per'])}],"
                  f"   // RSSI użyteczny {fmt(p['rssi_mean_dBm'])} dBm, zakłócenie {fmt(pj)} dBm")
        ls, c = styles.get(k, ("-", INK))
        ax.plot([p["distance_m"] for p in series], [100 * p["per"] for p in series], ls, color=c, marker="o",
                label=f"kanał {k:+d}")
    for k, dmin, ci in summary:
        if math.isnan(dmin):
            print(f"   // kanał {k:+d}: straty przy każdej odległości: d_min większe niż zmierzony zakres")
        else:
            print(f"   // kanał {k:+d}: d_min = {fmt(dmin, 2)} m, C/I przy d_min = {fmt(ci)} dB")
    distance_axis(ax, [p["distance_m"] for p in pts if p["distance_m"] > 0])
    ax.set_xlabel("odległość zakłócacza od odbiornika [m]")
    ax.set_ylabel("PER [%]")
    ax.set_ylim(-3, 103)
    ax.grid(True, which="both", color=GRID, lw=0.6)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(out, f"zaklocenia-{name}.svg"))
    plt.close(fig)
    return summary


def main():
    ap = argparse.ArgumentParser(description="Stage 3 analysis: model, d_max, interference")
    ap.add_argument("--los", help="directory with LOS points.csv")
    ap.add_argument("--nlos", help="directory with NLOS points.csv (several: comma-separated)")
    ap.add_argument("--jam-near", help="directory with interference points, TX and RX close")
    ap.add_argument("--jam-far", help="directory with interference points, TX and RX far")
    ap.add_argument("--compare", action="append", default=[], metavar="NAME=DIR",
                    help="extra run drawn on the RSSI plot only, e.g. 'LOS, przebieg 1=measurements/LOS_ciagla_nosna'")
    ap.add_argument("--d0", type=float, default=1.0, help="reference distance [m]")
    ap.add_argument("--pmin", type=float, help="override P_min [dBm]")
    ap.add_argument("--out", default="wyniki", help="directory for plots")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    scenarios = {}
    if args.los:
        scenarios["LOS"] = load(args.los)
    if args.nlos:
        scenarios["NLOS"] = load(args.nlos)
    compare = {name: load(path) for name, path in (c.split("=", 1) for c in args.compare)}
    if scenarios:
        propagation(scenarios, args.d0, args.pmin, args.out, compare)
    if args.jam_near:
        interference("blisko", load(args.jam_near), args.out)
    if args.jam_far:
        interference("daleko", load(args.jam_far), args.out)
    print(f"\nWykresy: {args.out}/")


if __name__ == "__main__":
    main()
