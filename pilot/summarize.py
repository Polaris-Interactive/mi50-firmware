"""Summarize streaming measurements from one or more JSONL files."""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path


def median(rows, metric):
    values = [value for row in rows if (value := metric(row)) is not None]
    return round(statistics.median(values), 2) if values else ""


def prefill(row):
    timings = row["timings"]
    if timings.get("prompt_ms") and timings.get("prompt_n"):
        return timings["prompt_n"] * 1000 / timings["prompt_ms"]


def main():
    paths = list(map(Path, sys.argv[1:]))
    if not paths:
        archive = Path(__file__).resolve().parents[1] / "results" / "pilot"
        paths = sorted(archive.glob("*.jsonl"))
        if not paths:
            sys.exit(f"No pilot JSONL files in {archive}")

    print(
        "label,parallel,target,n,actual_prompt_tokens,decode_tps,first_token_s,prompt_tps,peak_junction_C"
    )
    files = defaultdict(list)
    for path in paths:
        label = path.stem.removesuffix("repeat").removesuffix("full")
        files[label].append(path)

    for label, trials in sorted(files.items()):
        groups = defaultdict(list)
        peak = 0
        for trial in trials:
            with trial.open() as stream:
                for row in map(json.loads, stream):
                    groups[row["parallel"], row["depth"]].append(row)
            with trial.with_suffix(".tsv").open() as telemetry:
                for line in telemetry:
                    peak = max(peak, float(line.split()[1]))

        for (parallel, depth), rows in groups.items():
            print(
                label,
                parallel,
                depth,
                len(rows),
                median(rows, lambda r: r["usage"].get("prompt_tokens")),
                median(rows, lambda r: r["timings"].get("predicted_per_second") or r["tps"]),
                median(rows, lambda r: r["ttft"]),
                median(rows, prefill),
                peak,
                sep=",",
            )


if __name__ == "__main__":
    main()
