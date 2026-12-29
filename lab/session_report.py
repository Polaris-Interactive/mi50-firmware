"""Summarize paired multi-turn trials without treating cache hits as quality evidence."""

import argparse
import csv
import json
import sys
from pathlib import Path
from statistics import median


def summarize(path):
    meta = json.loads((path / "manifest.json").read_text())
    rows = list(map(json.loads, (path / "requests.jsonl").read_text().splitlines()))
    repeats = meta["config"]["repeat"]
    if (
        meta["status"] != "complete"
        or len(rows) != meta["completed"]
        or len(rows) != 8 * repeats
    ):
        raise ValueError(f"Incomplete replay in {path}")
    groups = {}
    expected = {
        (run, agent, turn)
        for run in range(repeats)
        for agent in (0, 1)
        for turn in (1, 2)
    }
    for order in ("grouped", "interleaved"):
        group = {
            (r["run"], r["agent"], r["turn"]): r for r in rows if r["order"] == order
        }
        if group.keys() != expected:
            raise ValueError("Missing or repeated session turn")
        groups[order] = group
    base = groups["grouped"]
    for k, r in groups["interleaved"].items():
        if not r["request_sha256"] or r["request_sha256"] != base[k]["request_sha256"]:
            raise ValueError("Cannot compare different requests")
    for order, group in groups.items():
        follows = [r for r in group.values() if r["turn"] == 2]
        cached = [r["cached_tokens"] for r in follows]
        samples = [
            launch["telemetry"]
            for launch in meta["launches"]
            if launch["order"] == order and "telemetry" in launch
        ]
        yield dict(
            trial=path.name,
            depth=meta["config"].get("depth", 0),
            order=order,
            turns=len(group),
            passed=sum(r["grade"]["passed"] is True for r in group.values()),
            changed_answers=sum(
                r["answer_sha256"] != base[k]["answer_sha256"] for k, r in group.items()
            ),
            changed_responses=sum(
                r["response_sha256"] != base[k]["response_sha256"]
                for k, r in group.items()
            ),
            followup_cache_tokens=sum(cached) if None not in cached else None,
            followup_median_ttft_s=round(median(r["ttft_s"] for r in follows), 4),
            total_request_s=round(sum(r["wall_s"] for r in group.values()), 3),
            peak_junction_c=max(
                (s["peak_junction_c"] for s in samples if s.get("peak_junction_c")),
                default=None,
            ),
            peak_vram_bytes=max(
                (s["peak_vram_bytes"] for s in samples if s.get("peak_vram_bytes")),
                default=None,
            ),
        )


def compare_trials(left, right):
    """Compare equivalent turns across two configurations, including reasoning."""

    def index(path):
        rows = map(json.loads, (path / "requests.jsonl").read_text().splitlines())
        return {(r["run"], r["order"], r["agent"], r["turn"]): r for r in rows}

    a, b = index(left), index(right)
    if (
        not a
        or a.keys() != b.keys()
        or any(a[k]["request_sha256"] != b[k]["request_sha256"] for k in a)
    ):
        raise ValueError("Trials need identical requests and turns")
    return {
        "pairs": len(a),
        "changed_answers": sum(
            a[k]["answer_sha256"] != b[k]["answer_sha256"] for k in a
        ),
        "changed_responses": sum(
            a[k]["response_sha256"] != b[k]["response_sha256"] for k in a
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Require two trials with matching outputs",
    )
    parser.add_argument("paths", type=Path, nargs="+")
    args = parser.parse_args()
    reports = [r for p in args.paths for r in summarize(p)]
    if args.compare:
        if len(args.paths) != 2:
            parser.error("--compare requires two trial directories")
        result = compare_trials(*args.paths)
        print(json.dumps(result))
        if (
            result["changed_answers"]
            or result["changed_responses"]
            or any(
                r["passed"] != r["turns"]
                or r["changed_answers"]
                or r["changed_responses"]
                for r in reports
            )
        ):
            raise SystemExit(2)
        return
    writer = csv.DictWriter(
        sys.stdout, fieldnames=reports[0].keys(), lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(reports)


if __name__ == "__main__":
    main()
