"""Regenerate the December 29 family rankings with python3 -m lab.kernel_rank."""

import csv
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results"
TRACES = ("g96trace", "gtrace", "q96trace", "qtrace")
PHASES = ("after-first", "before-first")


def family(symbol):
    name = re.split(r"[<(]", symbol.replace("(anonymous namespace)::", ""), 1)[0]
    name = name.split()[-1].split("::")[-1]
    return "Cijk" if name.startswith("Cijk_") else name


def rank(rows, request_ms):
    """Rank one phase. NT=1 counters are a subset of the W4 family."""
    calls, times = Counter(), Counter()
    nt_calls, nt_ms = 0, Decimal(0)
    for row in rows:
        symbol = row["kernel"]
        name = family(symbol)
        count, ms = int(row["calls"]), Decimal(row["total_ms"])
        if count <= 0 or not ms.is_finite() or ms < 0:
            raise ValueError(f"Invalid dispatch metrics for {symbol}")
        calls[name] += count
        times[name] += ms
        if name == "k_gl_w4" and re.search(r"\bk_gl_w4\s*<\s*1\s*[,>]", symbol):
            nt_calls += count
            nt_ms += ms

    total = sum(times.values())
    if not total or request_ms <= 0:
        raise ValueError("Expected positive phase and request durations")
    order = sorted(times, key=lambda name: (-times[name], name))
    for position, name in enumerate(order, 1):
        ms = times[name]
        target = name == "k_gl_w4"
        yield {
            "rank": position,
            "family": name,
            "calls": calls[name],
            "total_ms": f"{ms:.6f}",
            "dispatch_time_pct": f"{100 * ms / total:.6f}",
            "request_ms": f"{request_ms:.6f}",
            "estimated_saved_ms_2x": f"{ms / 2:.7f}",
            "estimated_request_saved_pct_2x": f"{50 * ms / request_ms:.6f}",
            "nt1_calls": nt_calls if target else "",
            "nt1_ms": f"{nt_ms:.6f}" if target else "",
            "nt1_dispatch_pct": f"{100 * nt_ms / total:.6f}" if target else "",
            "nt1_saved_ms_2x": f"{nt_ms / 2:.7f}" if target else "",
            "nt1_request_saved_pct_2x": f"{50 * nt_ms / request_ms:.6f}"
            if target
            else "",
            "memory_traffic": "unmeasured",
        }


def rankings(root=RESULTS / "dec29"):
    for trace in TRACES:
        directory = root / trace
        request = json.loads(
            (directory / "requests.jsonl").read_text(), parse_float=Decimal
        )
        for phase in PHASES:
            with (directory / f"{phase}.csv").open(newline="") as stream:
                for row in rank(csv.DictReader(stream), request["elapsed_s"] * 1000):
                    yield {"trace": trace, "phase": phase, **row}


def markdown(rows):
    lines = [
        "# MI50 kernel rankings",
        "",
        "## Primary target — Glimmer `k_gl_w4` NT=1",
        "",
        (
            "Start with the 96k edit after first output. The short prose trace spends "
            "most of its W4 time in other variants. Neither Qwen4 trace contains this family."
        ),
        (
            "NT=1 selects first template argument 1 across all second arguments. "
            "These calls are included in the family totals below."
        ),
        "",
        "| Trace | Phase | NT=1 calls | Sum ms | Phase dispatch % | Est. ms saved at 2× | Request % saved |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        if r["family"] == "k_gl_w4":
            lines.append(
                f"| {r['trace']} | {r['phase']} | {r['nt1_calls']:,} | {float(r['nt1_ms']):,.3f} "
                f"| {float(r['nt1_dispatch_pct']):.3f} | {float(r['nt1_saved_ms_2x']):,.3f} "
                f"| {float(r['nt1_request_saved_pct_2x']):.3f} |"
            )
    lines.extend(
        [
            "",
            "## Reading the estimates",
            "",
            (
                "- Each trace covers one profiled request. Client time to first streamed output "
                "approximates the prefill/decode split. A dispatch crossing it counts in both "
                "windows with its duration clipped to each window."
            ),
            (
                "- A hypothetical 2× speedup saves half the selected dispatch time if all of it "
                "lies on the critical path and other work stays fixed. Divide by the full "
                "request elapsed time from `requests.jsonl` for the estimated latency reduction. "
                "Dispatches can overlap, so these optimistic estimates can overstate real savings. "
                "No end-to-end speedup was measured."
            ),
            (
                "- Memory traffic is unmeasured. The CSVs lack byte counters and cache hit rates. "
                "Calls and durations alone cannot establish HBM bandwidth or a memory bottleneck. "
                "These individual requests also give no production traffic weights."
            ),
            "",
            "## Top five families per trace and phase",
            "",
            (
                "Ranked by summed dispatch duration within each window. Percentages use all "
                "dispatch time in that window. Template variants share a base name and generated "
                "`Cijk_*` symbols form one group. [Full ranking](rank.csv)."
            ),
            "",
            "| Trace | Phase | Rank | Family | Calls | Sum ms | Dispatch % | Est. ms saved at 2× | Request % saved |",
            "|---|---|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    for r in rows:
        if r["rank"] <= 5:
            lines.append(
                f"| {r['trace']} | {r['phase']} | {r['rank']} | `{r['family']}` | {r['calls']:,} "
                f"| {float(r['total_ms']):,.3f} | {float(r['dispatch_time_pct']):.2f} "
                f"| {float(r['estimated_saved_ms_2x']):,.3f} "
                f"| {float(r['estimated_request_saved_pct_2x']):.3f} |"
            )
    lines.extend(
        [
            "",
            (
                "Regenerate from `results/dec29/*trace/{after,before}-first.csv` "
                "and adjacent request records with `python3 -B -m lab.kernel_rank`."
            ),
            "",
        ]
    )
    return "\n".join(lines)


def main():
    rows = list(rankings())
    output = RESULTS / "phase4"
    output.mkdir(exist_ok=True)
    with (output / "rank.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (output / "rank.md").write_text(markdown(rows))


if __name__ == "__main__":
    main()
