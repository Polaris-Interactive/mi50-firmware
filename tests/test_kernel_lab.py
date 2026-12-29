import io
import struct
import tempfile
import unittest
from pathlib import Path

from kernels.adapters.integrate import integrate
from kernels.tests.report import summarize
from kernels.tests.tensors import tensors


def text(s):
    return struct.pack("<Q", len(s)) + s.encode()


class KernelLab(unittest.TestCase):
    def test_gguf_custom_alignment_and_types(self):
        data = b"GGUF" + struct.pack("<IQQ", 3, 2, 2)
        data += text("tokens") + struct.pack("<IIQ", 9, 8, 2) + text("a") + text("bc")
        data += text("general.alignment") + struct.pack("<II", 4, 128)
        for name, kind in [("float", 0), ("q4", 12)]:
            data += text(name) + struct.pack("<IQQIQ", 2, 4096, 6656, kind, 512)
        start = (len(data) + 127) // 128 * 128
        self.assertEqual(
            list(tensors(io.BytesIO(data))), [("q4", 4096, 6656, start + 512)]
        )

    def test_bad_archive(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "unknown.tar.gz"
            src.write_bytes(b"unexpected archive")
            with self.assertRaises(ValueError):
                integrate(src, Path(d) / "untouched")
            self.assertFalse((Path(d) / "untouched").exists())

    def test_benchmark_pairs(self):
        with tempfile.TemporaryDirectory() as d:
            csv = Path(d) / "case.csv"
            header = "tensor,k,rows,weight_bytes,round,ruby_us,candidate_us\n"
            entries = [f"test,256,64,9216,{i},12,8\n" for i in range(10)]
            csv.write_text(header + "".join(entries))
            self.assertEqual(next(summarize(csv))[8:10], [1.5, 10])
            for bad in [entries[:-1], entries + entries[:1], []]:
                csv.write_text(header + "".join(bad))
                with self.assertRaises(ValueError):
                    list(summarize(csv))
