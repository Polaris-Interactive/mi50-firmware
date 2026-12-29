import unittest

from kernels.impact.generator import parse
from kernels.impact.report import pair_http


class Impact(unittest.TestCase):
    def test_tokens(self):
        row = "web.txt 1 7 12 2 .12 .21 1 1 1 25 34"
        self.assertNotEqual(parse(row)["ids"], parse(row.replace("34", "35"))["ids"])
        with self.assertRaises(ValueError):
            parse(row.rsplit(" ", 1)[0])

    def test_fingerprints_and_cache(self):
        row = dict(
            task="edit",
            request="prompt",
            output="answer",
            tokens=1,
            finish="stop",
            timings={"cache_n": 0},
        )
        pair_http([row], [row], 1)
        for delta in [
            {"output": "changed"},
            {"tokens": 2},
            {"timings": {"cache_n": 1}},
        ]:
            with self.assertRaises(ValueError):
                pair_http([row], [dict(row, **delta)], 1)
        with self.assertRaises(ValueError):
            pair_http([row], [row, row], 1)
