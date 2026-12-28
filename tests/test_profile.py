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
