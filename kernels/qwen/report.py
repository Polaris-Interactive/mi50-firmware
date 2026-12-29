"""Verify every emission against Ruby MTP2 before computing timings."""

import ast
import csv
import hashlib
import re
import sys
from pathlib import Path
from statistics import median

MODES = ("base", "wide", "suffix", "copy", "bridge")
TASKS = ("rank", "sensor", "load", "new")


def check_edits(references):
    """Compare to the requested edits independently of speculative agreement."""
    for task, (_, output) in references.items():
        ast.parse(output)
        if task == "new":
            continue
        prompt = Path(__file__).with_name(task + ".prompt").read_text()
        original = prompt.split("\n", 1)[1].rstrip()
        if task == "rank":
            expected = original.replace("request_ms", "elapsed_ms").replace(
                '"elapsed_ms":', '"request_ms":'
            )
        elif task == "sensor":
            expected = original.replace("_read(", "_text(").replace("0.25", "0.5")
        else:
            expected = original.replace("read_text()", 'read_text(encoding="utf-8")')
        if output.decode().rstrip() != expected:
            raise ValueError(f"Unexpected edit to {task}")


def read(root):
    data = (root / "run.out").read_bytes()
    log = (root / "run.log").read_text()
    cases = re.split(r"^case ", log, flags=re.M)[1:]
    plan = Path(__file__).with_name("run.plan").read_text().splitlines()
    if [case.splitlines()[0] for case in cases] != plan:
        raise ValueError("Missing or reordered cases")
    references = {}
    rows = []
    pos = 0
    for i, case in enumerate(cases):
        mode, task = case.splitlines()[0].split()
        prompt, count = map(
            int,
            re.search(r"prefill (\d+) tokens .*?decode (\d+) tokens", case).groups(),
        )
        cycles = int(re.search(r"mtp depth 2: (\d+) cycles", case)[1])
        size = int(re.search(r"^bytes (\d+)$", case, re.M)[1])
        output = data[pos : pos + size]
        pos += size
        ids = tuple(map(int, re.search(r"^ids: (.*)$", case, re.M)[1].split()))
        if len(ids) != count or len(output) != size or not size or count >= 1024:
            raise ValueError(f"Truncated case {i}")
        if mode == "base":
            references.setdefault(task, (ids, output))
        if (ids, output) != references[task]:
            raise ValueError(f"Emission mismatch in case {i}, {mode} {task}")
        stock = "stock.out" if task == "rank" else f"stock-{task}.out"
        if output != (root / stock).read_bytes():
            raise ValueError(f"{task} differs from unmodified g9-gen")
        metrics = dict(
            re.findall(r"(\w+)=([\d.]+)", re.search(r"^impact (.*)$", case, re.M)[1])
        )
        rows.append(
            dict(
                index=i,
                task=task,
                mode=mode,
                prompt=prompt,
                tokens=count,
                cycles=cycles,
                **metrics,
                output_sha256=hashlib.sha256(output).hexdigest(),
            )
        )
    if pos != len(data):
        raise ValueError("Unaccounted stdout")
    return rows, references


def summarize(rows):
    for task in (*TASKS, "edits"):
        for mode in MODES:
            tasks = TASKS[:3] if task == "edits" else [task]
            selected = [
                [r for r in rows if r["mode"] == mode and r["task"] == name]
                for name in tasks
            ]
            if any(len(group) != 3 for group in selected):
                raise ValueError("Expected three timed repetitions")
            tokens = sum(group[0]["tokens"] for group in selected)
            decode = sum(
                median(float(r["decode"]) for r in group) for group in selected
            )
            total = sum(
                median(float(r["decode"]) + float(r["prefill"]) for r in group)
                for group in selected
            )
            if mode == "base":
                base_decode, base_total = decode, total
            yield dict(
                task=task,
                mode=mode,
                tokens=tokens,
                decode_tps=round(tokens / decode, 2),
                decode_gain_pct=round(100 * (base_decode / decode - 1), 2),
                prefill_plus_decode_s=round(total, 5),
                throughput_gain_pct=round(100 * (base_total / total - 1), 2),
            )


def save(path, records):
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    rows, references = read(root)
    check_edits(references)
    save(root / "timings.csv", rows)
    save(root / "summary.csv", list(summarize(rows[1:])))  # first rank warms up
    for task, (_, output) in references.items():
        (root / (task + ".txt")).write_bytes(output)
    print(
        f"{len(rows)} cases including warm-up verified against MTP2 IDs and stock bytes"
    )
    print((root / "summary.csv").read_text())
