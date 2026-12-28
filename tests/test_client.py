import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from lab.client import complete


def event(**chunk):
    return b"data: " + json.dumps(chunk, ensure_ascii=False).encode() + b"\r\n\r\n"


def delta(**fields):
    return event(choices=[{"index": 0, "delta": fields}])


DONE = b"data: [DONE]\n\n"


class ClientTests(unittest.TestCase):
    def setUp(self):
        opener = patch("lab.client.urllib.request.urlopen")
        self.open = opener.start()
        self.addCleanup(opener.stop)
        self.messages = [{"role": "user", "content": "Hello"}]

    def request(self, stream, **options):
        self.open.return_value = io.BytesIO(stream)
        return complete(
            "https://gateway.invalid/v1/", "ruby", self.messages, 42, **options
        )

    def test_request_and_output_timing(self):
        stream = (
            b": queued 2\n\n"
            + delta(role="assistant", content="")
            + delta(reasoning_content="think")
            + delta(reasoning="!")
            + delta(content="café")
            + event(
                choices=[{"delta": {}, "finish_reason": "stop"}],
                timings={"predicted_n": 3},
            )
            + event(choices=[], usage={"completion_tokens": 3})
            + DONE
        )
        with patch("lab.client.time.monotonic", side_effect=range(30)):
            result = self.request(
                stream, api_key="secret", timeout=60, extra={"temperature": 0}
            )
        request = self.open.call_args.args[0]
        self.assertEqual(self.open.call_args.kwargs, {"timeout": 60})
        self.assertEqual(
            request.full_url, "https://gateway.invalid/v1/chat/completions"
        )
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertEqual(
            json.loads(request.data),
            {
                "model": "ruby",
                "messages": self.messages,
                "max_tokens": 42,
                "stream": True,
                "stream_options": {"include_usage": True},
                "temperature": 0,
            },
        )
        self.assertEqual(
            result,
            {
                "ttft_s": 5,
                "elapsed_s": 9,
                "text": "café",
                "reasoning": "think!",
                "usage": {"completion_tokens": 3},
                "timings": {"predicted_n": 3},
                "tool_calls": [],
                "finish_reason": "stop",
            },
        )
        self.assertTrue(self.open.return_value.closed)

    def test_interleaved_tools(self):
        tools = [{"type": "function", "function": {"name": "lookup"}}]
        stream = (
            delta(
                content=None,
                tool_calls=[
                    {"index": 1, "id": "b", "function": {"name": "lookup"}},
                    {
                        "index": 0,
                        "id": "a",
                        "type": "function",
                        "function": {"name": "look", "arguments": '{"x":'},
                    },
                ],
            )
            + delta(
                tool_calls=[{"index": 0, "function": {"name": "up", "arguments": "1}"}}]
            )
            + delta(tool_calls=[{"index": 1, "function": {"arguments": "{}"}}])
            + event(choices=[{"finish_reason": "tool_calls"}])
            + DONE
        )
        result = self.request(stream, extra={"tools": tools})
        request = self.open.call_args.args[0]
        self.assertFalse(request.has_header("Authorization"))
        self.assertEqual(json.loads(request.data)["tools"], tools)
        self.assertEqual(result["finish_reason"], "tool_calls")
        self.assertEqual(result["text"], "")
        self.assertEqual(
            result["tool_calls"],
            [
                {
                    "id": "a",
                    "type": "function",
                    "function": {"name": "lookup", "arguments": '{"x":1}'},
                },
                {
                    "id": "b",
                    "type": "function",
                    "function": {"name": "lookup", "arguments": "{}"},
                },
            ],
        )

    def test_failed_streams(self):
        for stream, message in [
            (
                delta(content="partial") + event(choices=[{"finish_reason": "stop"}]),
                "Incomplete",
            ),
            (event(usage={"completion_tokens": 0}) + DONE, "Empty"),
            (b"data: broken\n", "Invalid"),
            (event(error={"message": "secret"}) + DONE, "streaming error"),
        ]:
            with self.subTest(message=message):
                with self.assertRaisesRegex(RuntimeError, message) as caught:
                    self.request(stream, api_key="secret")
                self.assertNotIn("secret", str(caught.exception))
                self.assertTrue(self.open.return_value.closed)

    def test_http_error_does_not_echo_key(self):
        self.open.side_effect = HTTPError(
            "url", 401, "secret", {}, io.BytesIO(b"secret")
        )
        with self.assertRaisesRegex(RuntimeError, "401") as caught:
            self.request(b"", api_key="secret")
        self.assertNotIn("secret", str(caught.exception))

    def test_timeouts(self):
        with patch("lab.client.time.monotonic", side_effect=[0, 1, 4]):
            with self.assertRaises(TimeoutError):
                self.request(b": queued\n: waiting\n", timeout=3)
        for error in (TimeoutError(), URLError(TimeoutError())):
            self.open.side_effect = error
            with self.assertRaises(TimeoutError):
                self.request(b"")
