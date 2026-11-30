#!/usr/bin/env python3
"""
Plot per-segment QoE metrics for one or more DASH client runs and print
a summary table.

Examples:
    python3 tools/plot_results.py results/bba.csv results/logistic.csv
    python3 tools/plot_results.py results/k8s/bba.csv -o results/k8s/bba.png
"""

import argparse
import os

import matplotlib
import pandas as pd

PANELS = [
    ("rtt_ms",        "Segment download time (ms)", "Delivery latency"),
    ("delivery_kbps", "Delivery rate (kbps)",       "Delivery rate"),
    ("stall_ms",      "Stall (ms)",                 "Stall duration"),
    ("bitrate_kbps",  "Bitrate (kbps)",             "Selected bitrate"),
]


def main():
    p = argparse.ArgumentParser(description="Plot DASH QoE results")
    p.add_argument("csv", nargs="+", help="CSV logs produced by dash_client.py")
    p.add_argument("-o", "--output", default="results/results.png")
    p.add_argument("--show", action="store_true", help="open an interactive window")
    args = p.parse_args()

    if not args.show:
        matplotlib.use("Agg")  # headless (servers, Mininet VMs)
    import matplotlib.pyplot as plt

    runs = {}
    for path in args.csv:
        df = pd.read_csv(path)
        df["bitrate_kbps"] = df["bandwidth_bps"] / 1000
        name = df["algorithm"].iloc[0].upper() if "algorithm" in df else os.path.basename(path)
        runs[name] = df
        print(f"{name:<10}: {len(df)} segments loaded from {path}")

    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    fig.suptitle(" vs ".join(runs) + " - DASH QoE metrics per segment",
                 fontsize=13, fontweight="bold")

    for ax, (col, ylabel, title) in zip(axes.flat, PANELS):
        for name, df in runs.items():
            ax.plot(df["segment"], df[col], label=name, linewidth=1.5)
        ax.set_title(title, fontweight="bold")
        ax.set_xlabel("Segment")
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.3)
        ax.legend()

    fig.tight_layout(rect=(0, 0, 1, 0.96))

    # summary table
    names = list(runs)
    print("\n" + "=" * (27 + 13 * len(names)))
    print(f"{'Metric':<27}" + "".join(f"{n:>13}" for n in names))
    print("=" * (27 + 13 * len(names)))
    rows = [
        ("Avg download time (ms)", lambda d: f"{d['rtt_ms'].mean():.1f}"),
        ("Avg delivery (kbps)",    lambda d: f"{d['delivery_kbps'].mean():.1f}"),
        ("Total stall (ms)",       lambda d: f"{d['stall_ms'].sum():.1f}"),
        ("Avg bitrate (kbps)",     lambda d: f"{d['bitrate_kbps'].mean():.1f}"),
        ("Max quality reached",    lambda d: f"Q{d['quality'].max()}"),
    ]
    for label, fn in rows:
        print(f"{label:<27}" + "".join(f"{fn(runs[n]):>13}" for n in names))
    print("=" * (27 + 13 * len(names)))

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    fig.savefig(args.output, dpi=150, bbox_inches="tight")
    print(f"\nPlot saved to: {args.output}")
    if args.show:
        plt.show()


if __name__ == "__main__":
    main()
