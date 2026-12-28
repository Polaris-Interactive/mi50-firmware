"""Pair two completed runs by exact input. Report speedups for matching cold batches."""

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

from .report import _metrics


def load(path):
    manifest = json.loads((path / "manifest.json").read_text())
    if (
        manifest["status"] != "complete"
        or manifest["completed"] != manifest["expected_requests"]
    ):
        raise ValueError(f"{path}: incomplete run")
    rows = (path / "requests.jsonl").read_text().splitlines()
    if len(rows) != manifest["completed"]:
        raise ValueError(f"{path}: unexpected row count")
    pairs = {}
    for line in rows:
        row = json.loads(line)
        if row["cache_state"] != "cold":
            continue
        key = (
            row["task"],
            row["depth"],
            row["parallel"],
            row["run"],
            row["agent"],
            row["request_sha256"],
        )
        if key in pairs:
            raise ValueError("Duplicate input key")
        pairs[key] = row
    if not pairs:
        raise ValueError("No baseline requests")
    return manifest, pairs


def compare(left, right, stream):
    a, old = load(left)
    b, new = load(right)
    if old.keys() != new.keys():
        raise ValueError(
            "Workloads differ, use the same seed, matrix and prompt calibration"
        )
    for field in ("model", "quant", "max_tokens", "no_warmup", "followup"):
        if a["config"][field] != b["config"][field]:
            raise ValueError(f"Different {field} settings")
    if a["config"]["trace"] or b["config"]["trace"]:
        raise ValueError("Exclude instrumented traces from comparisons")
    if a.get("profile") != b.get("profile"):
        raise ValueError("Different engine profiles")
    if [x["sha256"] for x in a.get("artifacts", [])[1:]] != [
        x["sha256"] for x in b.get("artifacts", [])[1:]
    ]:
        raise ValueError("Different weight or drafter hashes")
    groups = defaultdict(list)
    for k, row in old.items():
        groups[k[:3]].append((row, new[k]))
    output = csv.writer(stream, lineterminator="\n")
    output.writerow(
        [
            "task",
            "target",
            "clients",
            "pairs",
            "decode_pairs",
            "median_decode_ratio",
            "median_first_token_speedup",
            "lost_passes",
            "unknown_cache_pairs",
            "substantial_reuse_pairs",
        ]
    )
    for key, pairs in sorted(groups.items()):
        rates = []
        latency = []
        losses = unknown = reuse = 0
        for base, candidate in pairs:
            x, y = _metrics(base), _metrics(candidate)
            losses += (
                base["grade"]["passed"] is True
                and candidate["grade"]["passed"] is not True
            )
            if any(r["cached_tokens"] is None for r in (x, y)):
                unknown += 1
            if key[1] and any(
                (r["cached_tokens"] or 0) > 0.05 * key[1] for r in (x, y)
            ):
                reuse += 1
                continue
            if x["decode_tps"] and y["decode_tps"]:
                rates.append(y["decode_tps"] / x["decode_tps"])
            if x["ttft_s"] and y["ttft_s"]:
                latency.append(x["ttft_s"] / y["ttft_s"])
        output.writerow(
            [
                *key,
                len(pairs),
                len(rates),
                median(rates) if rates else "",
                median(latency) if latency else "",
                losses,
                unknown,
                reuse,
            ]
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("candidate", type=Path)
    args = p.parse_args()
    compare(args.baseline, args.candidate, sys.stdout)
