import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from lab.compare import compare


class Pairing(unittest.TestCase):
    def test_exact_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / "old"
            new = Path(d) / "new"
            config = dict(
                model="q",
                quant="q4",
                max_tokens=512,
                no_warmup=False,
                trace=False,
                followup=False,
            )
            for path, speed in [(old, 10), (new, 20)]:
                path.mkdir()
                (path / "manifest.json").write_text(
                    json.dumps(
                        dict(
                            config=config,
                            status="complete",
                            completed=2,
                            expected_requests=2,
                        )
                    )
                )
                rows = [
                    dict(
                        task="edit",
                        depth=8192,
                        parallel=1,
                        run=i,
                        agent=0,
                        request_sha256=str(i),
                        cache_state="cold",
                        grade={"passed": path == old},
                        ttft_s=100 / speed,
                        timings=dict(predicted_per_second=speed, cache_n=i * 5000),
                    )
                    for i in range(2)
                ]
                (path / "requests.jsonl").write_text("\n".join(map(json.dumps, rows)))
            out = io.StringIO()
            compare(old, new, out)
            entry = next(csv.DictReader(out.getvalue().splitlines()))
            self.assertEqual(float(entry["median_decode_ratio"]), 2)
            self.assertEqual(entry["lost_passes"], "2")
            self.assertEqual(entry["decode_pairs"], "1")
            rows[0]["request_sha256"] = "other"
            (new / "requests.jsonl").write_text("\n".join(map(json.dumps, rows)))
            with self.assertRaises(ValueError):
                compare(old, new, out)
