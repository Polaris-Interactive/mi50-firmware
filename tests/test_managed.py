"""Exercise the actual subprocess boundary without needing GPU access."""

import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from lab.managed import build
from lab.run import execute, parse

STUB = """
from http.server import BaseHTTPRequestHandler,HTTPServer
import sys
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data":[]}')
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}],"usage":{"completion_tokens":1}}\\n\\ndata: [DONE]\\n\\n')
HTTPServer(("127.0.0.1",int(sys.argv[1])),Handler).serve_forever()
"""


class Managed(unittest.TestCase):
    def test_glimmer_retention(self):
        profile = json.loads(Path("lab/profiles/glimmer-q4.json").read_text())
        args = SimpleNamespace(
            model="glimmer",
            quant=profile["quant"],
            depths=[0],
            max_tokens=128,
            card=0,
            engine="ruby",
        )
        self.assertNotIn("G9_GL_SLOT_KEEP", build(args, profile)[2])
        for keep in (0, 100):
            env = build(args, dict(profile, gl_slot_keep=keep))[2]
            self.assertEqual(env["G9_GL_SLOT_KEEP"], str(keep))
        for keep in (-1, 101, False, "0"):
            with self.assertRaises(ValueError):
                build(args, dict(profile, gl_slot_keep=keep))
        args.engine = "llama"
        with self.assertRaises(ValueError):
            build(args, dict(profile, gl_slot_keep=0))

    def test_server_lifecycle(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            script = root / "stub.py"
            script.write_text(STUB)
            sensor = root / "temp2_input"
            sensor.write_text("42000")
            engine = root / "ruby"
            (engine / "opt/rocm/core-test").mkdir(parents=True)
            out = root / "output"
            args = parse(
                [
                    str(out),
                    "--profile",
                    "lab/profiles/glimmer-q4.json",
                    "--model",
                    "glimmer",
                    "--engine",
                    "ruby",
                    "--quant",
                    "UD-Q4_K_XL",
                    "--tokens-per-line",
                    "16",
                    "--card",
                    "0",
                    "--tasks",
                    "prose",
                    "--depths",
                    "0",
                    "--repeat",
                    "1",
                ]
            )
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            args.base_url = f"http://127.0.0.1:{port}/v1"
            with (
                patch("lab.managed.validate_card", return_value=sensor),
                patch(
                    "lab.managed.build",
                    return_value=(
                        engine,
                        [sys.executable, str(script), str(port)],
                        {},
                        [script],
                    ),
                ),
                patch("lab.telemetry._DRM", root),
            ):
                self.assertEqual(execute(args), 0)
                # Same port immediately after shutdown should work, even in TIME_WAIT.
                args.out = root / "second"
                self.assertEqual(execute(args), 0)
                with socket.socket() as live:
                    live.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    live.bind(("127.0.0.1", port))
                    live.listen(1)
                    args.out = root / "occupied"
                    with self.assertRaises(OSError):
                        execute(args)
                    self.assertFalse((args.out / "server.log").exists())
            manifest = json.loads((out / "manifest.json").read_text())
            self.assertEqual(manifest["completed"], 1)
            self.assertEqual(len(manifest["artifacts"]), 2)
            with socket.socket() as sock:
                self.assertNotEqual(sock.connect_ex(("127.0.0.1", port)), 0)
