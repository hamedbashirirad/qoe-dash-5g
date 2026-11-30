#!/usr/bin/env python3
"""
Transparent DASH client with two Adaptive Bitrate Streaming (ABS) algorithms:

  * BBA      - Buffer-Based Adaptation (quality chosen from buffer level)
  * Logistic - throughput-history adaptation (harmonic mean of the last
               3 downloads with a 15% safety margin)

It downloads NUM_SEGMENTS DASH segments over HTTP, simulates a playback
buffer and logs per-segment metrics to CSV. The same script runs inside
Mininet (on the `client` host) and inside a Kubernetes Job.

Usage:
    python3 dash_client.py <bba|logistic> <log_file.csv> [--server HOST] [--port PORT] [--print-csv]

The server and port can also be set with the DASH_SERVER / DASH_PORT
environment variables (used by the Kubernetes Job).
"""

import argparse
import csv
import os
import sys
import time

import requests

# ── Configuration ─────────────────────────────────────────────────────────────
NUM_SEGMENTS     = 60        # paper uses 60 segments
SEGMENT_DURATION = 4         # each segment is 4 seconds
INIT_BUFFER      = 2         # segments downloaded before playback starts
MAX_BUFFER       = 30        # maximum buffer size in seconds
VIDEO_PATH       = "bbb_30fps"

CSV_HEADER = ["segment", "algorithm", "quality", "bandwidth_bps",
              "rtt_ms", "delivery_kbps", "stall_ms", "buffer_s"]

# ── Quality ladder from lowest to highest bitrate (Big Buck Bunny, 30 fps) ────
REPRESENTATIONS = [
    {"id": "bbb_30fps_320x180_200k",    "bandwidth": 254320},
    {"id": "bbb_30fps_320x180_400k",    "bandwidth": 507246},
    {"id": "bbb_30fps_480x270_600k",    "bandwidth": 759798},
    {"id": "bbb_30fps_640x360_800k",    "bandwidth": 1013310},
    {"id": "bbb_30fps_640x360_1000k",   "bandwidth": 1254758},
    {"id": "bbb_30fps_768x432_1500k",   "bandwidth": 1883700},
    {"id": "bbb_30fps_1024x576_2500k",  "bandwidth": 3134488},
    {"id": "bbb_30fps_1280x720_4000k",  "bandwidth": 4952892},
    {"id": "bbb_30fps_1920x1080_8000k", "bandwidth": 9914554},
]


# ── BBA Algorithm ─────────────────────────────────────────────────────────────
def bba_select(buffer_level, history):
    """
    Buffer-Based Algorithm (BBA):
    Selects quality based purely on current buffer level.
    - reservoir = lower threshold (below this = lowest quality)
    - cushion   = upper threshold (above this = highest quality)
    - between   = linear mapping
    """
    n         = len(REPRESENTATIONS)
    reservoir = INIT_BUFFER * SEGMENT_DURATION   # 8 seconds
    cushion   = MAX_BUFFER - reservoir            # 22 seconds

    if buffer_level <= reservoir:
        return 0                                  # lowest quality
    elif buffer_level >= reservoir + cushion:
        return n - 1                              # highest quality
    else:
        ratio = (buffer_level - reservoir) / cushion
        return min(int(ratio * (n - 1)), n - 1)  # linear mapping


# ── Logistic Algorithm ────────────────────────────────────────────────────────
def logistic_select(buffer_level, history):
    """
    Logistic Algorithm:
    Estimates bandwidth using harmonic mean of last 3 downloads,
    applies 0.85 safety factor, picks highest quality that fits.
    """
    if not history:
        return 0
    recent  = history[-3:]
    # harmonic mean gives more weight to lower values (conservative estimate)
    est_bw  = len(recent) / sum(1.0 / max(t, 1) for t in recent)
    safe_bw = est_bw * 0.85   # 15% safety margin
    selected = 0
    for i, rep in enumerate(REPRESENTATIONS):
        if rep["bandwidth"] <= safe_bw:
            selected = i
    return selected


ALGORITHMS = {"bba": bba_select, "logistic": logistic_select}


# ── Main Streaming Function ───────────────────────────────────────────────────
def stream(algo_name, log_file, base_url, print_csv=False):
    """Download all segments, log metrics, simulate playback buffer."""

    select = ALGORITHMS[algo_name]
    rows = []

    buffer_level = 0.0   # playback buffer in seconds
    history      = []    # throughput history for Logistic
    total_stall  = 0.0   # total stall time in seconds

    print(f"\n{'=' * 65}")
    print(f" Algorithm : {algo_name.upper()}")
    print(f" Server    : {base_url}")
    print(f" Segments  : {NUM_SEGMENTS}")
    print(f" Log       : {log_file}")
    print(f"{'=' * 65}\n")

    for seg in range(1, NUM_SEGMENTS + 1):

        # 1. select quality level
        qi  = select(buffer_level, history)
        rep = REPRESENTATIONS[qi]

        # 2. build segment URL
        url = f"{base_url}{rep['id']}/{rep['id']}_{seg}.m4v"

        # 3. download segment and measure time
        t0 = time.time()
        try:
            r       = requests.get(url, timeout=15)
            elapsed = time.time() - t0

            if r.status_code != 200:
                print(f"Seg {seg:3d} | HTTP ERROR {r.status_code}")
                total_stall += SEGMENT_DURATION
                continue

            # 4. calculate metrics
            # NOTE: "rtt_ms" is the full segment download time (request ->
            # last byte), used as a delivery-latency proxy, not a network RTT.
            size          = len(r.content)           # bytes
            throughput    = (size * 8) / elapsed     # bits per second
            rtt           = elapsed * 1000           # milliseconds
            download_time = elapsed                  # seconds

            history.append(throughput)

            # 5. simulate playback buffer
            # buffer grows by one segment and drains during the download
            if buffer_level <= 0 and seg > INIT_BUFFER:
                # buffer empty = stall event
                stall        = download_time
                total_stall += stall
                buffer_level = SEGMENT_DURATION
            else:
                stall        = 0
                buffer_level = buffer_level + SEGMENT_DURATION - download_time
                buffer_level = max(0, min(buffer_level, MAX_BUFFER))

            # 6. print and log results
            print(f"Seg {seg:3d} | Q:{qi + 1}/{len(REPRESENTATIONS)} "
                  f"| {rep['bandwidth'] // 1000:5d} kbps "
                  f"| RTT:{rtt:7.1f} ms "
                  f"| Rate:{throughput / 1000:8.0f} kbps "
                  f"| Buf:{buffer_level:5.1f}s "
                  f"| Stall:{stall * 1000:6.0f} ms")

            rows.append([seg, algo_name, qi + 1, rep["bandwidth"],
                         round(rtt, 2), round(throughput / 1000, 2),
                         round(stall * 1000, 2), round(buffer_level, 2)])

        except requests.RequestException as e:
            print(f"Seg {seg:3d} | NETWORK ERROR: {e}")
            total_stall += SEGMENT_DURATION

    # write CSV log
    os.makedirs(os.path.dirname(os.path.abspath(log_file)), exist_ok=True)
    with open(log_file, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        w.writerows(rows)

    # in Kubernetes the pod filesystem is ephemeral, so the CSV is also
    # printed to stdout between markers and extracted with `kubectl logs`
    if print_csv:
        print("\n=== CSV START ===")
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(CSV_HEADER)
        w.writerows(rows)
        print("=== CSV END ===")

    print(f"\n{'=' * 65}")
    print(f" Total stall : {total_stall * 1000:.0f} ms")
    print(f" Log saved   : {log_file}")
    print(f"{'=' * 65}\n")


# ── Entry Point ───────────────────────────────────────────────────────────────
def main():
    p = argparse.ArgumentParser(description="DASH client with BBA / Logistic ABS")
    p.add_argument("algorithm", choices=ALGORITHMS.keys())
    p.add_argument("log_file", help="output CSV path")
    p.add_argument("--server", default=os.environ.get("DASH_SERVER", "10.0.0.1"),
                   help="DASH server host (default: $DASH_SERVER or 10.0.0.1)")
    p.add_argument("--port", default=os.environ.get("DASH_PORT", "8080"),
                   help="DASH server port (default: $DASH_PORT or 8080)")
    p.add_argument("--print-csv", action="store_true",
                   help="also print the CSV to stdout (for kubectl logs)")
    args = p.parse_args()

    base_url = f"http://{args.server}:{args.port}/{VIDEO_PATH}/"
    stream(args.algorithm, args.log_file, base_url, args.print_csv)


if __name__ == "__main__":
    main()
