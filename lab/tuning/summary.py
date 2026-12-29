"""Generate one CSV row per configuration from matched groups of runs."""

import argparse
import csv
import json
import sys
from pathlib import Path
from statistics import median

from .rank import rank


def summarize(root, baseline):
    report = rank(root, baseline)
    for result in report["rows"]:
        directory = root / result["name"]
        manifest = json.loads((directory / "manifest.json").read_text())
        rows = list(
            map(json.loads, (directory / "requests.jsonl").read_text().splitlines())
        )
        cold = [r for r in rows if r["cache_state"] == "cold"]

        def middle(key, group):
            values = [r[group].get(key) for r in cold]
            if values and all(isinstance(v, (float, int)) for v in values):
                return round(median(values), 3)

        batches = {r["batch_id"]: r["batch_s"] for r in cold}
        yield dict(
            group=f"{root.parent.name}/{root.name}",
            baseline=baseline,
            profile=directory.name,
            requests=len(rows),
            passed=sum(r["grade"]["passed"] is True for r in rows),
            failed=sum(r["grade"]["passed"] is False for r in rows),
            ungraded=sum(r["grade"]["passed"] is None for r in rows),
            request_changes=result["request_mismatches"],
            response_changes=result["response_mismatches"]
            if rows and all(r.get("response_sha256") for r in rows)
            else None,
            answer_changes=result["answer_mismatches"],
            cold_prompt_tokens=middle("prompt_tokens", "usage"),
            cold_decode_tps=middle("predicted_per_second", "timings"),
            cold_batch_median_s=round(median(batches.values()), 4) if batches else None,
            total_request_s=result["total_elapsed_s"],
            p95_s=result["p95_elapsed_s"],
            peak_junction_c=manifest.get("telemetry", {}).get("peak_junction_c"),
            winner=report["winner"] == directory.name,
            exclusions=" | ".join(result["reasons"]),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "groups", type=Path, nargs="+", help="Reference directory for each group"
    )
    args = parser.parse_args()
    writer = None
    for reference in args.groups:
        for row in summarize(reference.parent, reference.name):
            if writer is None:
                writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)


if __name__ == "__main__":
    main()
