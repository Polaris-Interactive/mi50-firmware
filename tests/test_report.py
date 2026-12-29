import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lab.report import write_csv

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "pilot"


def report(paths):
    output = io.StringIO()
    write_csv(paths, output)
    return list(csv.DictReader(io.StringIO(output.getvalue())))


def request(**changes):
    row = dict(
        engine="server",
        model="model, large",
        quant="Q4",
        task="code",
        depth=4096,
        parallel=2,
        run=0,
        agent=0,
        cache_state="cold",
        batch_id="a",
        batch_s=5,
        ttft_s=1,
        elapsed_s=3,
        usage={"prompt_tokens": 4120, "completion_tokens": 21},
        timings={"cache_n": 0, "prompt_n": 4120, "prompt_ms": 2000},
        grade={"passed": True},
    )
    return row | changes


def summarize(*rows):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "samples.jsonl"
        path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        return report([path])


class ReportTests(unittest.TestCase):
    def test_legacy_cli(self):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "lab.report",
                *sorted(RESULTS.glob("[!.]*.jsonl")),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        self.assertEqual(
            sum(int(r["n"]) for r in rows),
            sum(len(p.read_text().splitlines()) for p in RESULTS.glob("[!.]*.jsonl")),
        )
        groups = {(r["label"], r["depth"], r["parallel"]): r for r in rows}
        gl = groups["gl15", "0", "1"]
        self.assertEqual(gl["median_ttft_s"], "0.607")
        self.assertEqual(gl["median_cached_tokens"], "145")
        self.assertAlmostEqual(float(gl["draft_acceptance"]), 631 / 2302)
        qr = groups["qr2", "98304", "1"]
        self.assertEqual(qr["n"], "5")
        self.assertEqual(qr["median_actual_prompt_tokens"], "98438")
        self.assertAlmostEqual(float(qr["draft_acceptance"]), 416 / 571)
        self.assertAlmostEqual(float(qr["median_prompt_tps"]), 1730.40, places=2)
        self.assertEqual(groups["qr3", "0", "3"]["aggregate_tps"], "")
        gr = groups["gr15", "0", "1"]
        self.assertTrue(gr["median_draft_accepted_per_cycle"])
        for key in ("draft_acceptance", "passed", "cache_state", "engine"):
            self.assertEqual(gr[key], "")

    def test_metrics_and_quality(self):
        (row,) = summarize(
            request(),
            request(
                agent=1,
                ttft_s=2,
                grade={"passed": False},
                usage={
                    "completion_tokens": 39,
                    "prompt_tokens": 4200,
                    "prompt_tokens_details": {"cached_tokens": 4000},
                },
                timings={"predicted_per_second": 30, "prompt_per_second": 100},
            ),
        )
        self.assertEqual(row["model"], "model, large")
        self.assertEqual((row["graded"], row["passed"], row["failed"]), ("2", "1", "1"))
        for metric, middle, high in [
            ("ttft_s", 1.5, 2),
            ("decode_tps", 20, 30),
            ("prompt_tps", 1080, 2060),
            ("cached_tokens", 2000, 4000),
            ("actual_prompt_tokens", 4160, 4200),
            ("completion_tokens", 30, 39),
        ]:
            self.assertEqual(float(row["median_" + metric]), middle)
            self.assertEqual(float(row["p95_" + metric]), high)
        self.assertEqual(float(row["aggregate_tps"]), 12)

    def test_nearest_rank_and_unknowns(self):
        (row,) = summarize(
            *(
                request(
                    ttft_s=i,
                    usage=None,
                    timings=None,
                    grade=None,
                    batch_id=None,
                )
                for i in range(20)
            )
        )
        self.assertEqual(row["p95_ttft_s"], "18")
        self.assertEqual(row["graded"], "0")
        for key in (
            "passed",
            "median_cached_tokens",
            "median_completion_tokens",
            "median_decode_tps",
            "aggregate_tps",
            "draft_acceptance",
        ):
            self.assertEqual(row[key], "")

    def test_batch_boundaries(self):
        (row,) = summarize(
            request(),
            request(agent=1),
            request(batch_id="b", batch_s=7),
            request(batch_id="b", batch_s=7, agent=1),
            request(batch_id="c"),
            request(batch_id="d", agent=1),
            request(batch_id="e"),
            request(batch_id="e"),
            request(batch_id="f"),
            request(batch_id="f", agent=1, batch_s=6),
            request(batch_id="g"),
            request(batch_id="g", agent=1, usage={}),
            request(batch_id=None),
            request(batch_id=None, agent=1),
        )
        self.assertEqual(row["complete_batches"], "2")
        self.assertEqual(float(row["aggregate_tps"]), 84 / 12)

    def test_group_dimensions(self):
        variants = dict(
            engine="other",
            model="small",
            quant="Q8",
            task="edit",
            depth=0,
            parallel=3,
            cache_state="followup",
        )
        rows = summarize(
            request(), *(request(agent=1, **{k: v}) for k, v in variants.items())
        )
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(r["aggregate_tps"] == "" for r in rows))


if __name__ == "__main__":
    unittest.main()
