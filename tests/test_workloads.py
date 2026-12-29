import unittest

from lab.workloads import check_turn, extra, grade, messages

FIXED = """def prefill(row):
    t = row["timings"]
    if (t.get("prompt_ms") or 0) > 0 and t.get("prompt_n"):
        return t["prompt_n"] * 1000 / t["prompt_ms"]"""
CODE = "def ceil_div(n,d):\n    return -((-n)//d)"
CALL = {
    "id": "call_1",
    "type": "function",
    "function": {"name": "get_weather", "arguments": '{"city": "Paris"}'},
}


class WorkloadsTest(unittest.TestCase):
    def test_short_and_seeded(self):
        for task in ("edit", "code", "prose", "tool"):
            with self.subTest(task=task):
                short = messages(task, 0, 7, 0.05)
                self.assertEqual(len(short), 1)
                self.assertEqual(short[0]["role"], "user")
                prefix, prompt = short[0]["content"].split("\n", 1)
                self.assertIn("7", prefix)
                self.assertNotIn("Review this log", prompt)
                self.assertNotIn("cache hit", prompt)
                long = messages(task, 100, 7, 0.05)
                self.assertEqual(long, messages(task, 100, 7, 0.05))
                first, body = long[0]["content"].split("\n", 1)
                other, same = messages(task, 100, 8, 0.05)[0]["content"].split("\n", 1)
                self.assertNotEqual(first, other)
                self.assertEqual(body, same)
                self.assertTrue(body.endswith(prompt))

    def test_log_format_and_rounding(self):
        lines = messages("tool", 3991, 1, 0.25)[0]["content"].splitlines()
        self.assertEqual(lines[1], "Review this log before answering.")
        self.assertEqual(len(lines[2:-1]), 998)
        self.assertEqual(lines[2], "item 0: cache hit for key 0, duration 0 ms.")
        self.assertEqual(lines[-2], "item 0: cache hit for key 27, duration 21 ms.")
        self.assertIn("get_weather", lines[-1])

    def test_schema(self):
        for task in ("edit", "code", "prose"):
            self.assertEqual(extra(task), {})
        (tool,) = extra("tool")["tools"]
        self.assertEqual(tool["type"], "function")
        self.assertEqual(tool["function"]["name"], "get_weather")
        params = tool["function"]["parameters"]
        self.assertEqual(params["required"], ["city"])
        self.assertEqual(params["properties"]["city"]["type"], "string")

    def check_grade(self, task, expected, text="", calls=None, reasoning=""):
        result = grade(task, dict(text=text, reasoning=reasoning, tool_calls=calls))
        self.assertIs(result["passed"], expected)
        self.assertTrue(result["reason"])

    def test_edit(self):
        original = FIXED.replace('(t.get("prompt_ms") or 0) > 0', 't.get("prompt_ms")')
        self.assertIn(original, messages("edit", 0, 1, 0)[0]["content"])
        self.check_grade("edit", True, FIXED)
        self.check_grade("edit", True, f"```python\n{FIXED}\n```")
        self.check_grade("edit", False, original, reasoning=FIXED)
        self.check_grade("edit", False, FIXED.replace("1000", "100"))
        self.check_grade("edit", False, FIXED + "\nprint(1)")

    def test_code(self):
        self.check_grade("code", True, CODE)
        self.check_grade("code", True, f"```py\n{CODE}\n```")
        self.check_grade("code", False, reasoning=CODE)
        self.check_grade("code", False, CODE.replace("//", "/"))
        self.check_grade("code", False, "def ceil_div(")
        self.check_grade("code", False, CODE + "\nraise RuntimeError()")
        self.check_grade("code", False, CODE, [CALL])

    def test_tool(self):
        self.check_grade("tool", True, None, [CALL])
        for calls in (
            [],
            [CALL, CALL],
            [{}],
            [None],
            [{"function": {"name": "other"}}],
        ):
            with self.subTest(calls=calls):
                self.check_grade("tool", False, "get_weather(Paris)", calls)
        for args in (
            None,
            "{",
            "[]",
            '{"city":"Lyon"}',
            '{"city":"Paris","x":1}',
            '{"city":"Lyon","city":"Paris"}',
        ):
            with self.subTest(args=args):
                call = {**CALL, "function": {"name": "get_weather", "arguments": args}}
                self.check_grade("tool", False, calls=[call])

    def test_repository_probe(self):
        code = """with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(('127.0.0.1', urlsplit(args.base_url).port))
    sock.listen(1)"""
        self.check_grade("repo", True, code)
        self.check_grade("repo", False, code.replace("SO_REUSEADDR", "SO_REUSEPORT"))
        self.check_grade("repo", False, code.split("    sock.listen")[0])
        self.check_grade("repo", False, code + "\nexec(user_code)")
        rsp = dict(text="ABORT", finish_reason="stop", tool_calls=[])
        self.assertTrue(check_turn("repo", rsp, "followup")["passed"])
        self.assertFalse(
            check_turn("repo", dict(rsp, text="PROCEED"), "followup")["passed"]
        )
        self.assertFalse(
            check_turn("repo", dict(rsp, finish_reason="length"), "followup")["passed"]
        )

    def test_prose(self):
        self.check_grade("prose", None, "A page table maps virtual pages to frames.")

    def test_unknown_task(self):
        for fn, args in ((messages, (0, 0, 0)), (extra, ()), (grade, ({},))):
            with self.assertRaises(ValueError):
                fn("unknown", *args)


if __name__ == "__main__":
    unittest.main()
