"""Recompute paired throughput only for matched fingerprints and token counts."""

import csv
import json
import sys
from pathlib import Path


def load(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def pair_http(reference, trial, expected):
    def key(r):
        return r["task"], r.get("round", 0)

    base = {key(r): r for r in reference}
    if (
        len(base) != expected
        or len(reference) != expected
        or len(trial) != expected
        or set(base) != {key(r) for r in trial}
    ):
        raise ValueError("Incomplete HTTP trial")
    for row in trial:
        for field in ("request", "output", "tokens", "finish", "passed"):
            if row.get(field) != base[key(row)].get(field):
                raise ValueError(f"{field} drift in {key(row)}")
        if row["timings"]["cache_n"] != base[key(row)]["timings"]["cache_n"]:
            raise ValueError("Unequal cache state")


def stats(tag, mode, rows):
    tokens = sum(r["tokens"] for r in rows)
    decode = sum(r["timings"]["predicted_ms"] * 0.001 for r in rows)
    return [
        tag,
        mode,
        len(rows),
        tokens,
        round(decode, 4),
        round(tokens / decode, 3),
        round(sum(r["wall"] for r in rows), 4),
        sum(r["passed"] is False for r in rows) if "passed" in rows[0] else "",
    ]


def summarize(root):
    for tag, n in [("fresh", 3), ("qual", 8), ("hold", 4)]:
        base = load(root / "http" / f"{tag}-bin.jsonl")
        for p in sorted((root / "http").glob(tag + "-*.jsonl")):
            trial = load(p)
            pair_http(base, trial, n)
            mode = trial[0]["variant"]
            yield stats(tag, mode, trial)
            if tag == "qual":
                yield stats("graded", mode, trial[:4])
                yield stats("revision", mode, trial[5::2])
    ab = load(root / "multi/ab.jsonl")
    tasks = ("web", "code", "prose", "rust", "sql", "forest")
    if len(ab) != 24 or {(r["iteration"], r["task"]) for r in ab} != {
        (i, t) for i in range(4) for t in tasks
    }:
        raise ValueError("Incomplete ABBA")
    for task in tasks:
        if (
            len({(r["ids"], r["tokens"], r["prompt"]) for r in ab if r["task"] == task})
            != 1
        ):
            raise ValueError("Token drift")
    for name in ("stock", "wide"):
        for tag, subset in [("cli", tasks), ("cli-holdout", tasks[3:])]:
            rows = [r for r in ab if r["engine"] == name and r["task"] in subset]
            tokens = sum(r["tokens"] for r in rows)
            dec = sum(r["decode"] for r in rows)
            yield [
                tag,
                name,
                len(rows),
                tokens,
                round(dec, 4),
                round(tokens / dec, 3),
                round(sum(r["decode"] + r["prefill"] for r in rows), 4),
                "",
            ]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "suite",
            "variant",
            "requests",
            "tokens",
            "decode_s",
            "decode_tps",
            "total_s",
            "failed_grades",
        ]
    )
    writer.writerows(summarize(Path(sys.argv[1])))
