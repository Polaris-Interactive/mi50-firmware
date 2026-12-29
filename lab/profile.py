"""Read-only inventory, AMDGPU telemetry and rocprofv3 kernel summaries."""

import argparse
import csv
import gzip
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

from .telemetry import Monitor, device_info


def rank(paths, stream, request=None, phase="all"):
    """Sum dispatch durations. Overlapping launches count once per dispatch."""
    window = None
    if phase != "all" and not request:
        raise ValueError("Phase selection requires a request")
    if request:
        # Both clocks use Linux monotonic time on the measured host.
        (row,) = [
            json.loads(line)
            for line in request.read_text().splitlines()
            if line.strip()
        ]
        window = tuple(round(row[k] * 1e9) for k in ("start_s", "end_s"))
        if phase != "all":
            first = window[0] + round(row["ttft_s"] * 1e9)
            window = (
                (window[0], first) if phase == "before-first" else (first, window[1])
            )
    times = defaultdict(list)
    for path in paths:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            fields = {"Kernel_Name", "Start_Timestamp", "End_Timestamp"}
            if not fields.issubset(reader.fieldnames or []):
                raise ValueError(
                    f"{path}: expected rocprofv3 kernel trace CSV with {sorted(fields)}"
                )
            for row in reader:
                start, end = int(row["Start_Timestamp"]), int(row["End_Timestamp"])
                ns = end - start
                if ns < 0:
                    raise ValueError(f"{path}: negative dispatch duration")
                if window:
                    ns = min(end, window[1]) - max(start, window[0])
                    if ns <= 0:
                        continue
                times[row["Kernel_Name"]].append(ns)
    total = sum(map(sum, times.values()))
    if total <= 0:
        raise ValueError("No timed GPU dispatches")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["kernel", "calls", "total_ms", "mean_us", "dispatch_time_pct"])
    for kernel, values in sorted(times.items(), key=lambda x: -sum(x[1])):
        ns = sum(values)
        writer.writerow(
            [kernel, len(values), ns / 1e6, ns / len(values) / 1000, 100 * ns / total]
        )


def sample(out, card, seconds):
    if not 0 < seconds <= 3600 or card < 0:
        raise ValueError("Check card index and duration (0,3600]")
    out.mkdir(parents=True, exist_ok=False)
    info = device_info(card)
    if not info["hwmon"]:
        raise RuntimeError("No GPU hwmon directory")
    m = Monitor(card, out / "samples.jsonl")
    m.start()
    try:
        time.sleep(seconds)
    finally:
        m.stop()
        result = {"gpu": info, "telemetry": m.summary(), "type": "passive"}
        (out / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    capture = sub.add_parser("sample")
    capture.add_argument("out", type=Path)
    capture.add_argument("--card", type=int, required=True)
    capture.add_argument("--seconds", type=float, default=5)
    kernels = sub.add_parser("kernels")
    kernels.add_argument("paths", type=Path, nargs="+")
    kernels.add_argument(
        "--request",
        type=Path,
        help="Restrict to one local requests.jsonl row (excludes startup and warm-up)",
    )
    kernels.add_argument(
        "--phase",
        choices=["all", "before-first", "after-first"],
        default="all",
        help="Split at the first streamed output, an approximation of the prefill/decode boundary",
    )
    a = parser.parse_args()
    if a.action == "kernels":
        rank(a.paths, sys.stdout, a.request, a.phase)
    else:
        print(json.dumps(sample(a.out, a.card, a.seconds)["telemetry"], indent=2))


if __name__ == "__main__":
    main()
