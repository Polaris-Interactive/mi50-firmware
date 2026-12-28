"""Summarize streaming measurements from one or more JSONL files."""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

print(
    "label,parallel,target,n,actual_prompt_tokens,decode_tps,first_token_s,prompt_tps,peak_junction_C"
)
files = defaultdict(list)
for file in map(Path, sys.argv[1:]):
    files[file.stem.removesuffix("repeat").removesuffix("full")].append(file)
for label, paths in sorted(files.items()):
    groups = defaultdict(list)
    for line in (line for file in paths for line in file.read_text().splitlines()):
        row = json.loads(line)
        groups[row["parallel"], row["depth"]].append(row)
    peak = max(
        (
            float(line.split()[1])
            for file in paths
            for line in file.with_suffix(".tsv").read_text().splitlines()
        ),
        default=0,
    )
    for (parallel, depth), rows in groups.items():

        def med(fn):
            values = [fn(row) for row in rows if fn(row) is not None]
            return round(statistics.median(values), 2) if values else ""

        def prefill(row):
            t = row["timings"]
            if t.get("prompt_ms") and t.get("prompt_n"):
                return t["prompt_n"] * 1000 / t["prompt_ms"]

        print(
            label,
            parallel,
            depth,
            len(rows),
            med(lambda r: r["usage"].get("prompt_tokens")),
            med(lambda r: r["timings"].get("predicted_per_second") or r["tps"]),
            med(lambda r: r["ttft"]),
            med(prefill),
            peak,
            sep=",",
        )
