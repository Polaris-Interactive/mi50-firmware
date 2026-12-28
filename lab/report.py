"""Summarize streaming benchmarks as CSV. Blank measurements are unknown.

Request metrics are medians and nearest-rank p95s. Aggregate TPS pools
completion tokens and wall seconds across complete batches. Draft acceptance
is the fraction of drafted tokens accepted across measured requests.
"""

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

GROUP = (
    "label",
    "engine",
    "model",
    "quant",
    "task",
    "depth",
    "parallel",
    "cache_state",
)
METRICS = (
    "ttft_s",
    "decode_tps",
    "prompt_tps",
    "cached_tokens",
    "actual_prompt_tokens",
    "completion_tokens",
    "draft_accepted_per_cycle",
)
FIELDS = [
    *GROUP,
    "n",
    "graded",
    "passed",
    "failed",
    *(f"{stat}_{metric}" for metric in METRICS for stat in ("median", "p95")),
    "complete_batches",
    "aggregate_tps",
    "drafted",
    "accepted",
    "draft_acceptance",
]


def _group(row):
    if "label" in row and "engine" not in row:
        # Legacy task numbers rotate within a single benchmark series.
        label = row["label"].removesuffix("repeat").removesuffix("full")
        return (
            label,
            None,
            None,
            None,
            None,
            row.get("depth"),
            row.get("parallel"),
            None,
        )
    return tuple(row.get(key) for key in GROUP)


def _first(*values):
    return next((v for v in values if v is not None), None)


def _metrics(row):
    usage = row.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    t = row.get("timings") or {}
    cached = _first(details.get("cached_tokens"), t.get("cache_n"))
    actual = usage.get("prompt_tokens")
    if actual is None and cached is not None and t.get("prompt_n") is not None:
        actual = cached + t["prompt_n"]
    tokens = _first(usage.get("completion_tokens"), t.get("predicted_n"))
    ttft = _first(row.get("ttft_s"), row.get("ttft"))
    elapsed = _first(row.get("elapsed_s"), row.get("elapsed"))
    decode = _first(t.get("predicted_per_second"), row.get("tps"))
    if decode is None and tokens is not None:
        if (t.get("predicted_ms") or 0) > 0:
            decode = _first(t.get("predicted_n"), tokens) * 1000 / t["predicted_ms"]
        elif tokens > 1 and ttft is not None and elapsed is not None and elapsed > ttft:
            decode = (tokens - 1) / (elapsed - ttft)
    prompt = t.get("prompt_per_second")
    if (
        prompt is None
        and t.get("prompt_n") is not None
        and (t.get("prompt_ms") or 0) > 0
    ):
        prompt = t["prompt_n"] * 1000 / t["prompt_ms"]
    return dict(
        ttft_s=ttft,
        decode_tps=decode,
        prompt_tps=prompt,
        cached_tokens=cached,
        actual_prompt_tokens=actual,
        completion_tokens=tokens,
        draft_accepted_per_cycle=t.get("draft_accepted_per_cycle"),
    )


def _draft_counts(t):
    if t.get("draft_n") is not None and t.get("draft_n_accepted") is not None:
        yield t["draft_n"], t["draft_n_accepted"]
        return
    for source in (t.get("draft") or {}).values():
        if isinstance(source, dict) and None not in (
            source.get("drafted"),
            source.get("accepted"),
        ):
            yield source["drafted"], source["accepted"]


def _throughput(batches, parallel):
    count = tokens = seconds = 0
    for batch in batches.values():
        if len(batch) != parallel:
            continue
        agents = {row.get("agent") for row, _ in batch}
        durations = {row.get("batch_s") for row, _ in batch}
        runs = {row.get("run") for row, _ in batch}
        if (
            None in agents
            or len(agents) != parallel
            or len(durations) != 1
            or len(runs) != 1
        ):
            continue
        duration = durations.pop()
        if not duration or duration <= 0 or any(n is None for _, n in batch):
            continue
        count += 1
        tokens += sum(n for _, n in batch)
        seconds += duration
    return count, tokens / seconds if seconds else None


def _summary(key, rows):
    result = dict(zip(GROUP, key), n=len(rows))
    samples = defaultdict(list)
    batches = defaultdict(list)
    drafts = []
    grades = []
    for row in rows:
        metrics = _metrics(row)
        for name, value in metrics.items():
            if value is not None and math.isfinite(value):
                samples[name].append(value)
        if row.get("batch_id") not in (None, ""):
            batches[row["batch_id"]].append((row, metrics["completion_tokens"]))
        drafts.extend(_draft_counts(row.get("timings") or {}))
        passed = (row.get("grade") or {}).get("passed")
        if isinstance(passed, bool):
            grades.append(passed)

    for name, values in samples.items():
        values.sort()
        result[f"median_{name}"] = median(values)
        result[f"p95_{name}"] = values[math.ceil(0.95 * len(values)) - 1]
    result["graded"] = len(grades)
    if grades:
        result.update(passed=sum(grades), failed=len(grades) - sum(grades))
    if drafts:
        drafted, accepted = map(sum, zip(*drafts))
        result.update(drafted=drafted, accepted=accepted)
        if drafted:
            result["draft_acceptance"] = accepted / drafted
    result["complete_batches"], result["aggregate_tps"] = _throughput(
        batches, result["parallel"]
    )
    return result


def write_csv(paths, output_file_object):
    """Read JSONL paths and write a header and one row per group to a text stream."""
    groups = defaultdict(list)
    for path in paths:
        with Path(path).open(encoding="utf-8") as file:
            for number, line in enumerate(file, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{number}: {exc.msg}") from exc
                groups[_group(row)].append(row)
    writer = csv.DictWriter(output_file_object, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    for key, rows in groups.items():
        writer.writerow(_summary(key, rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", metavar="FILE.jsonl", nargs="+")
    args = parser.parse_args()
    try:
        write_csv(args.paths, sys.stdout)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
