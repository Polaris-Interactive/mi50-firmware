import csv
import unittest
from decimal import Decimal
from itertools import groupby

from lab.kernel_rank import RESULTS, family, markdown, rank, rankings


class KernelRankTests(unittest.TestCase):
    def test_family(self):
        self.assertEqual(
            family("void g9::share::k_mmqk_share<(ggml_type)13, 16>()"), "k_mmqk_share"
        )
        self.assertEqual(family("g9::k_mmq_sg(g9::SplitOut)"), "k_mmq_sg")
        self.assertEqual(family("Cijk_Ailk_Bjlk_HB_MT64"), "Cijk")

    def test_subset_and_latency(self):
        rows = [
            {
                "kernel": "void g9::(anonymous namespace)::" + symbol,
                "calls": str(count),
                "total_ms": str(ms),
            }
            for symbol, count, ms in [
                ("k_gl_w4<1, 8, true>()", 5, 2),
                ("k_gl_w4<1,4,true>()", 2, 1),
                ("k_gl_w4<10,8,true>()", 3, 4),
                ("k_gl_w4<16,8,true>()", 1, 1),
                ("k_gl_w4y<1>()", 10, 2),
            ]
        ]
        w4, other = rank(rows, Decimal(20))
        self.assertEqual(
            (w4["family"], w4["calls"], w4["nt1_calls"]), ("k_gl_w4", 11, 7)
        )
        self.assertEqual(float(w4["dispatch_time_pct"]), 80)
        self.assertEqual(float(w4["estimated_saved_ms_2x"]), 4)
        self.assertEqual(float(w4["estimated_request_saved_pct_2x"]), 20)
        self.assertEqual(float(w4["nt1_dispatch_pct"]), 30)
        self.assertEqual(float(w4["nt1_saved_ms_2x"]), 1.5)
        self.assertEqual(float(w4["nt1_request_saved_pct_2x"]), 7.5)
        self.assertEqual(other["nt1_calls"], "")

    def test_invalid_metrics(self):
        for ms in ("-1", "NaN", "0"):
            with self.subTest(ms=ms), self.assertRaises(ValueError):
                list(rank([{"kernel": "k", "calls": "1", "total_ms": ms}], 10))

    def test_all_windows(self):
        groups = groupby(rankings(), key=lambda r: (r["trace"], r["phase"]))
        windows = {key: list(group) for key, group in groups}
        sources = list((RESULTS / "dec29").glob("*trace/*-first.csv"))
        self.assertEqual(len(sources), 8)
        self.assertEqual(len(windows), 8)
        for path in sources:
            with self.subTest(path=path), path.open(newline="") as stream:
                raw = list(csv.DictReader(stream))
                rows = windows[path.parent.name, path.stem]
                self.assertEqual(
                    sum(r["calls"] for r in rows), sum(int(r["calls"]) for r in raw)
                )
                times = [Decimal(r["total_ms"]) for r in rows]
                self.assertEqual(sum(times), sum(Decimal(r["total_ms"]) for r in raw))
                self.assertEqual(times, sorted(times, reverse=True))
                self.assertAlmostEqual(
                    sum(float(r["dispatch_time_pct"]) for r in rows), 100, places=4
                )
        target = windows["g96trace", "after-first"][0]
        self.assertEqual(target["family"], "k_gl_w4")
        self.assertEqual(target["nt1_calls"], 32874)
        self.assertEqual(target["nt1_ms"], "3315.495766")

    def test_reports_match_inputs(self):
        rows = list(rankings())
        output = RESULTS / "phase4"
        with (output / "rank.csv").open(newline="") as stream:
            self.assertEqual(
                list(csv.DictReader(stream)),
                [{k: str(v) for k, v in r.items()} for r in rows],
            )
        report = markdown(rows)
        self.assertIn("Memory traffic is unmeasured", report)
        self.assertEqual((output / "rank.md").read_text(), report)
