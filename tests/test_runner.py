import csv
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from lab.managed import artifact, build
from lab.run import execute, parse, response_digest


class FakeServer(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if self.headers.get("Authorization") != "Bearer test-secret":
            self.send_error(401)
            return
        follow = len(data["messages"]) > 1
        if follow and data["max_tokens"] != 512:
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b": queued\n\n")
        time.sleep(0.02)
        text = "OK" if follow else "def ceil_div(n, d): return -(-n // d)"
        for event in [
            {"choices": [{"delta": {"content": text}, "finish_reason": "stop"}]},
            {
                "usage": {"prompt_tokens": 128, "completion_tokens": 9},
                "timings": {
                    "cache_n": 120 if follow else 0,
                    "predicted_per_second": 21,
                },
            },
        ]:
            self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")


class Runner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "test"
        self.common = [
            str(self.out),
            "--engine",
            "ruby",
            "--model",
            "glimmer",
            "--quant",
            "UD-Q4_K_XL",
            "--tokens-per-line",
            "16",
            "--clients",
            "3",
            "--tasks",
            "code",
            "--repeat",
            "1",
            "--followup",
        ]

    def server(self):
        s = ThreadingHTTPServer(("127.0.0.1", 0), FakeServer)
        t = threading.Thread(target=s.serve_forever, daemon=True)
        t.start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return ["--base-url", f"http://127.0.0.1:{s.server_port}/v1"]

    def test_output_fidelity(self):
        base = dict(
            text="OK",
            reasoning="x",
            finish_reason="stop",
            tool_calls=[dict(id="random", function=dict(name="a"))],
        )
        digest = response_digest(base)
        base["tool_calls"][0]["id"] = "new"
        self.assertEqual(response_digest(base), digest)
        for key in base:
            self.assertNotEqual(
                response_digest({**base, key: [] if key == "tool_calls" else "new"}),
                digest,
            )

    def test_pipeline(self):
        args = parse(self.common + self.server() + ["--key-env", "KEY"])
        with patch.dict(os.environ, KEY="test-secret"):
            self.assertEqual(execute(args), 0)
            with self.assertRaises(FileExistsError):
                execute(args)
        m = json.loads((self.out / "manifest.json").read_text())
        self.assertEqual(m["completed"], 12)
        self.assertEqual(m["status"], "complete")
        rows = [
            json.loads(line)
            for line in (self.out / "requests.jsonl").read_text().splitlines()
        ]
        self.assertTrue(
            all(r["grade"]["passed"] and len(r["response_sha256"]) == 64 for r in rows)
        )
        self.assertEqual(len({r["batch_id"] for r in rows}), 4)
        self.assertTrue(all(r["overlap_s"] > 0 for r in rows))
        for f in self.out.iterdir():
            self.assertNotIn("test-secret", f.read_text())
            self.assertNotIn("def ceil_div", f.read_text())
        summary = list(
            csv.DictReader((self.out / "summary.csv").read_text().splitlines())
        )
        self.assertEqual(len(summary), 4)
        for group in summary:
            self.assertEqual(group["complete_batches"], "1")
            if group["cache_state"] == "followup":
                self.assertEqual(float(group["median_cached_tokens"]), 120)
            else:
                self.assertEqual(group["passed"], "3")

    def test_failure_retains_manifest(self):
        with self.assertRaisesRegex(RuntimeError, "401"):
            execute(parse(self.common + self.server()))
        self.assertEqual(
            json.loads((self.out / "manifest.json").read_text())["status"], "failed"
        )

    def test_dry(self):
        self.assertIsNone(execute(parse(self.common + ["--plan"])))
        self.assertFalse(self.out.exists())

    def test_build(self):
        for path in Path("lab/profiles").glob("[!.]*.json"):
            profile = json.loads(path.read_text())
            for engine in ("ruby", "llama.cpp"):
                args = parse(
                    self.common
                    + [
                        "--engine",
                        engine,
                        "--card",
                        "1",
                        "--model",
                        profile["model"],
                        "--quant",
                        profile["quant"],
                    ]
                )
                _, cmd, env, files = build(args, profile)
                self.assertEqual(len(files), 2)
                self.assertIn("18977", cmd)
                self.assertEqual(env["ROCR_VISIBLE_DEVICES"], "1")
                self.assertIn(str(files[0]), cmd)
                args.depths = [131072]
                with self.assertRaises(ValueError):
                    build(args, profile)

    def test_artifact(self):
        p = self.out.with_suffix(".gguf")
        p.write_bytes(b"GGUFcontent")
        self.assertEqual(artifact(p)["bytes"], 11)
        Path(str(p) + ".aria2").touch()
        with self.assertRaises(ValueError):
            artifact(p)
