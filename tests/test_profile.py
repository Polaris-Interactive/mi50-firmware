import csv
import io
import tempfile
import unittest
from pathlib import Path

from lab.profile import rank


class Profiling(unittest.TestCase):
    def test_summary(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "kernel_trace.csv"
            f.write_text(
                'Kernel_Name,Start_Timestamp,End_Timestamp\n"dot<int,4>",0,4000\nadd,2000,3000\n"dot<int,4>",4000,5000\n'
            )
            stream = io.StringIO()
            rank([f], stream)
            top, other = csv.DictReader(io.StringIO(stream.getvalue()))
            self.assertEqual(top["kernel"], "dot<int,4>")
            self.assertEqual(top["calls"], "2")
            self.assertAlmostEqual(float(top["mean_us"]), 2.5)
            self.assertAlmostEqual(float(other["dispatch_time_pct"]), 100 / 6)
            f.write_text("invalid,csv\n")
            with self.assertRaises(ValueError):
                rank([f], io.StringIO())

    def test_request_window(self):
        import gzip

        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "trace.csv.gz"
            with gzip.open(f, "wt") as trace:
                trace.write(
                    "Kernel_Name,Start_Timestamp,End_Timestamp\nload,0,500\ncompute,900,3000\n"
                )
            request = Path(d) / "requests.jsonl"
            request.write_text(
                '{"start_s":0.000001,"end_s":0.000002,"ttft_s":0.00000075}\n'
            )
            stream = io.StringIO()
            rank([f], stream, request)
            (row,) = csv.DictReader(io.StringIO(stream.getvalue()))
            self.assertEqual(row["kernel"], "compute")
            self.assertEqual(float(row["mean_us"]), 1.0)

            for phase, expected in (("before-first", 0.75), ("after-first", 0.25)):
                stream = io.StringIO()
                rank([f], stream, request, phase)
                (row,) = csv.DictReader(io.StringIO(stream.getvalue()))
                self.assertEqual(float(row["mean_us"]), expected)
