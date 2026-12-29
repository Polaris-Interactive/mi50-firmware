"""Summarize paired batches. Weight payload per second is a proxy for traffic."""

import csv
import sys
from pathlib import Path
from statistics import median


def summarize(path):
    groups = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            key = r["tensor"], int(r["k"]), int(r["rows"]), int(r["weight_bytes"])
            rounds = groups.setdefault(key, {})
            index = int(r["round"])
            if index in rounds:
                raise ValueError(f"Duplicate batch in {path}")
            rounds[index] = float(r["ruby_us"]), float(r["candidate_us"])
    if not groups:
        raise ValueError(f"No data in {path}")
    for (tensor, k, n, size), pairs in groups.items():
        if set(pairs) != set(range(10)) or size != k * n // 256 * 144:
            raise ValueError(f"Incomplete or invalid batch in {path}")
        a, b = map(median, zip(*pairs.values()))
        wins = sum(x > y for x, y in pairs.values())
        yield [
            path.parent.name,
            path.stem.split("-")[0],
            tensor,
            k,
            n,
            size,
            round(a, 3),
            round(b, 3),
            round(a / b, 4),
            wins,
            round(size / b / 1000, 2),
        ]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "card",
            "model",
            "tensor",
            "k",
            "rows",
            "bytes",
            "ruby_us",
            "candidate_us",
            "speedup",
            "wins",
            "payload_GBs",
        ]
    )
    for name in sys.argv[1:]:
        writer.writerows(summarize(Path(name)))
