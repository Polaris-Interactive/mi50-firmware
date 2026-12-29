"""Aggregate FETCH_SIZE for each measured path including Ruby preparation."""

import csv
import gzip
import sys
from pathlib import Path
from statistics import median


def collect(path):
    pack = None
    samples = {"ruby": [], "candidate": []}
    registers = {}
    with gzip.open(path, "rt") as source:
        for r in csv.DictReader(source):
            symbol = r["Kernel_Name"]
            if r["Counter_Name"] != "FETCH_SIZE":
                raise ValueError("Expected FETCH_SIZE only")
            size = float(r["Counter_Value"])
            if "k_gl_w4y<true>" in symbol:
                pack = size
                continue
            if "k_gl_w4<1, 8, true>" in symbol:
                if pack is None:
                    raise ValueError("Missing activation preparation")
                size += pack
                pack = None
                group = "ruby"
            elif "mi50::" in symbol and "::product<" in symbol:
                group = "candidate"
            else:
                continue
            samples[group].append(size)
            registers[group] = int(r["VGPR_Count"])
    for group, values in samples.items():
        # Final 10 batches of 80 per path exclude checks and warm-up.
        if len(values) < 880:
            raise ValueError("Incomplete counter collection")
        yield [
            path.name.split(".csv")[0],
            group,
            800,
            median(values[-800:]),
            registers[group],
        ]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["shape", "path", "calls", "median_fetch_KiB", "product_vgpr"])
    for name in sorted(sys.argv[1:], key=lambda f: -next(collect(Path(f)))[3]):
        writer.writerows(collect(Path(name)))
