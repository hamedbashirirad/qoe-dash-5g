#!/usr/bin/env python3
"""
Extract a bandwidth trace (Mbps, one value per line) from the
5G production dataset (Raca et al., MMSys 2020).

Example:
    python3 tools/extract_trace.py \
        ~/5Gdataset/5G-production-dataset/Download/Driving/B_2019.12.16_11.49.59.csv \
        data/5g_trace.txt --count 60
"""

import argparse
import csv


def main():
    p = argparse.ArgumentParser(description="Extract DL bitrate trace from 5G dataset CSV")
    p.add_argument("input_csv", help="5G dataset CSV file (needs a DL_bitrate column, kbps)")
    p.add_argument("output", help="output trace file (Mbps per line)")
    p.add_argument("--count", type=int, default=60,
                   help="number of values to keep, one per segment (default: 60)")
    p.add_argument("--offset", type=int, default=0,
                   help="skip this many positive samples first (choose a different slice)")
    args = p.parse_args()

    values = []
    with open(args.input_csv) as f:
        for row in csv.DictReader(f):
            try:
                val = float(row["DL_bitrate"])
            except (ValueError, KeyError):
                continue
            if val > 0:
                values.append(val / 1000)  # kbps -> Mbps

    values = values[args.offset:args.offset + args.count]
    if not values:
        raise SystemExit("No positive DL_bitrate values found.")

    with open(args.output, "w") as f:
        for v in values:
            f.write(f"{v:.4f}\n")

    print(f"Extracted {len(values)} values -> {args.output}")
    print(f"Range: {min(values):.2f} - {max(values):.2f} Mbps")


if __name__ == "__main__":
    main()
