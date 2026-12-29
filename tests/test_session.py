import io
import json
import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import call, patch

from lab import session, session_report, workloads


class SessionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "results"
        self.calls = []
        self.external = [
            str(self.out),
            "--base-url",
            "http://localhost:9000/v1",
            "--model",
            "test",
        ]
        mock = patch("urllib.request.urlopen", side_effect=self.respond)
        mock.start()
        self.addCleanup(mock.stop)

    def respond(self, request, timeout):
        messages = json.loads(request.data)["messages"]
        self.calls.append((messages, dict(request.header_items())))
        repo = "EADDRINUSE" in messages[0]["content"]
        if len(messages) == 3:
            answer = "ABORT" if repo else "OK"
        elif repo:
            answer = workloads._SOCKET
        elif "ceil_div" in messages[0]["content"]:
            answer = "def ceil_div(n, d): return -(-n // d)"
        else:
            answer = workloads._FIXED
        delta = {"content": answer, "reasoning_content": f"private {len(self.calls)}"}
        event = {
            "choices": [{"delta": delta, "finish_reason": "stop"}],
            "timings": {
                "cache_n": 11,
                "prompt_n": 19,
                "predicted_n": 4,
                "secret": "private",
            },
        }
        return io.BytesIO(
            b"data: " + json.dumps(event).encode() + b"\n\ndata: [DONE]\n"
        )

    def read_rows(self, name):
        return [json.loads(line) for line in (self.out / name).read_text().splitlines()]

    def check_headers(self, name):
        rows = self.read_rows("requests.jsonl")
        ids = {}
        for row, (_, headers) in zip(rows, self.calls):
            index = row["run"], row["order"], row["agent"]
            value = headers[name.capitalize()]
            self.assertRegex(value, "^[0-9a-f]{64}$")
            self.assertEqual(value, ids.setdefault(index, value))
        self.assertEqual(len(set(ids.values())), len(self.calls) // 2)
        artifacts = "".join(p.read_text() for p in self.out.rglob("*") if p.is_file())
        for secret in [
            *ids.values(),
            name,
            "private",
            "EADDRINUSE",
            "sock.bind",
            "api-secret",
            "ruby_api_key",
        ]:
            self.assertNotIn(secret, artifacts)

    def test_external_replays_identical_full_histories(self):
        args = session.parse(
            self.external + ["--repeat", "2", "--key-env", "TEST_API_KEY"]
        )
        with (
            patch.dict(os.environ, TEST_API_KEY="api-secret"),
            patch("lab.session.time.sleep") as sleep,
        ):
            self.assertEqual(session.execute(args), 2)
            self.assertEqual(
                json.loads((self.out / "manifest.json").read_text())[
                    "response_changes"
                ],
                8,
            )
            sleep.assert_not_called()
        self.assertEqual(len(self.calls), 16)
        self.check_headers("X-Session-Id")
        rows = self.read_rows("requests.jsonl")
        self.assertEqual(
            [r["agent"] for r in rows], [0, 0, 1, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 1, 1]
        )
        for i, (messages, headers) in enumerate(self.calls):
            self.assertEqual(headers["Authorization"], "Bearer api-secret")
            row = rows[i]
            self.assertEqual((row["prompt_tokens"], row["cached_tokens"]), (30, 11))
            self.assertGreaterEqual(row["wall_s"], row["ttft_s"])
            self.assertEqual(len(messages), 2 * row["turn"] - 1)
            if row["turn"] == 2:
                first = [0, 2, 8, 9][2 * row["run"] + row["agent"]]
                self.assertEqual(messages[:1], self.calls[first][0])
                self.assertEqual(
                    messages[1],
                    {
                        "role": "assistant",
                        "content": workloads._SOCKET
                        if row["agent"] == 0
                        else workloads._FIXED,
                        "reasoning_content": f"private {first + 1}",
                    },
                )
                self.assertEqual(
                    messages[2],
                    {"role": "user", "content": workloads.followup(row["task"])},
                )
        comparisons = self.read_rows("comparison.jsonl")
        self.assertEqual(len(comparisons), 8)
        self.assertTrue(
            all(r["same_answer"] and not r["same_response"] for r in comparisons)
        )

    def managed_run(self, enabled):
        profile = self.out.parent / "profile.json"
        profile.write_text(
            json.dumps(
                {
                    "model": "test",
                    "quant": "q4",
                    "weights": ["test.gguf"],
                    "slots": 1,
                    "context": 8192,
                    "draft_depth": 0,
                    "ruby_sessions": enabled,
                }
            )
        )
        args = session.parse(
            [
                str(self.out),
                "--profile",
                str(profile),
                "--card",
                "1",
                "--second",
                "code",
                "--repeat",
                "2",
            ]
        )
        keys = []

        @contextmanager
        def launch(config, info):
            self.assertEqual(config.base_url, "http://127.0.0.1:18977/v1")
            keys.append(config.ruby_api_key)
            (config.out / "server.log").write_text("private")
            yield

        with (
            patch.object(session.managed, "launch", launch),
            patch.object(session.telemetry, "device_info", return_value={}),
            patch("lab.session.time.sleep") as sleep,
        ):
            self.assertEqual(session.execute(args), 2)
            self.assertEqual(
                json.loads((self.out / "manifest.json").read_text())[
                    "response_changes"
                ],
                8,
            )
            self.assertEqual(sleep.call_args_list, [call(4)] * 3)
        self.assertEqual(len(keys), 4)
        self.assertNotIn("ruby_api_key", vars(args))
        return keys

    def test_scoped_ruby(self):
        keys = self.managed_run(True)
        self.check_headers("X-Ruby-Session")
        self.assertEqual(len(set(keys)), 4)
        for i, (_, headers) in enumerate(self.calls):
            key = keys[i // 4]
            self.assertRegex(key, "^[0-9a-f]{64}$")
            self.assertEqual(headers["Authorization"], "Bearer " + key)
            for path in self.out.iterdir():
                self.assertNotIn(key, path.read_text())

    def test_plain_ruby(self):
        self.assertEqual(self.managed_run(False), [None] * 4)
        for _, headers in self.calls:
            self.assertNotIn("Authorization", headers)
            self.assertFalse(any("session" in name.lower() for name in headers))

    def test_failed_checks(self):
        with patch.object(
            session.workloads, "check_turn", return_value={"passed": False}
        ):
            self.assertEqual(session.execute(session.parse(self.external)), 2)
        self.assertEqual(
            json.loads((self.out / "manifest.json").read_text())["failed_checks"], 8
        )

    def test_exact_replay_success(self):
        with patch("lab.session.response_digest", return_value="stable"):
            self.assertEqual(session.execute(session.parse(self.external)), 0)

    def test_summary_rejects_mismatched_prompts(self):
        session.execute(session.parse(self.external))
        other = self.out.parent / "other"
        other.mkdir()
        other_rows = self.read_rows("requests.jsonl")
        for row in other_rows:
            row["response_sha256"] = "changed"
        (other / "requests.jsonl").write_text("\n".join(map(json.dumps, other_rows)))
        pair = session_report.compare_trials(self.out, other)
        self.assertEqual(
            pair, {"pairs": 8, "changed_answers": 0, "changed_responses": 8}
        )
        reports = list(session_report.summarize(self.out))
        self.assertEqual([x["changed_responses"] for x in reports], [0, 4])
        self.assertEqual(reports[1]["changed_answers"], 0)
        rows = self.read_rows("requests.jsonl")
        rows[-1]["request_sha256"] = "changed"
        (self.out / "requests.jsonl").write_text("\n".join(map(json.dumps, rows)))
        with self.assertRaises(ValueError):
            list(session_report.summarize(self.out))
        with self.assertRaises(ValueError):
            session_report.compare_trials(self.out, other)
