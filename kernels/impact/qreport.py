"""Recompute the equal-request Qwen HTTP comparisons, including reversed order."""
import csv
from pathlib import Path
import sys

from kernels.impact.report import load, pair_http, stats


def report(root):
    base = load(root / "q-bin.jsonl")
    controls = base + load(root / "repeat-bin.jsonl")
    candidates = load(root / "q-active.jsonl") + load(root / "repeat-qcopy.jsonl")
    for group in (controls[:12], controls[12:], candidates[:12], candidates[12:]):
        pair_http(base, group, 12)
        if any(row["finish"] != "stop" or row["timings"]["cache_n"] for row in group):
            raise ValueError("Incomplete or cached request")
    for name,rows in [("stock",controls),("copy",candidates)]:
        for task in ("rank","load","sensor","new","edits"):
            subset = [r for r in rows if (r["task"] != "new" if task == "edits" else r["task"]==task)]
            yield stats(task,name,subset)[:-1]


if __name__=="__main__":
    writer = csv.writer(sys.stdout,lineterminator="\n")
    writer.writerow(["task","variant","requests","tokens","decode_s","decode_tps","total_s"])
    writer.writerows(report(Path(sys.argv[1])))
