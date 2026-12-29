import io
import json
import unittest
from unittest.mock import patch

from lab import checkpoints, session


class CheckpointTest(unittest.TestCase):
    def test_rewind_and_reset(self):
        args = session.parse(
            ["example", "--base-url", "http://localhost:9000/v1", "--model", "test"]
        )
        calls = []

        def ask(url, model, messages, limit, **params):
            calls.append((messages, params))
            return dict(
                text="",
                reasoning="private",
                tool_calls=[
                    dict(
                        id=str(len(calls)),
                        type="function",
                        function=dict(name="get_weather", arguments='{"city":"Paris"}'),
                    )
                ],
                usage=dict(prompt_tokens=250, completion_tokens=20),
                timings=dict(cache_n=0),
                ttft_s=0.1,
                finish_reason="tool_calls",
            )

        stream = io.StringIO()
        with patch("lab.checkpoints.client.complete", side_effect=ask):
            rows = checkpoints.probe(args, "ephemeral", stream)
        self.assertEqual(
            [r["stage"] for r in rows], ["cold", "extend", "rewind", "reset"]
        )
        self.assertEqual(
            [p["extra"]["prompt_cache_reset"] for _, p in calls], [False] * 3 + [True]
        )
        self.assertEqual(
            len({p["session_headers"]["X-Ruby-Session"] for _, p in calls}), 1
        )
        self.assertEqual(calls[0][0], calls[2][0])
        self.assertEqual(calls[0][0], calls[3][0])
        self.assertEqual(calls[1][0][2]["tool_call_id"], "call_weather")
        self.assertEqual(len({r["response_sha256"] for r in rows}), 1)
        self.assertTrue(
            all(
                json.loads(line)["grade"]["passed"]
                for line in stream.getvalue().splitlines()
            )
        )
        self.assertNotIn("private", stream.getvalue())
        self.assertNotIn("ephemeral", stream.getvalue())
