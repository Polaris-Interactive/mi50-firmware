"""Reproducible chat workloads and offline checks for final responses."""

import ast
import json
import re

# From the original pilot summarize.py, dedented from the reporting loop.
_PREFILL = """def prefill(row):
    t = row["timings"]
    if t.get("prompt_ms") and t.get("prompt_n"):
        return t["prompt_n"] * 1000 / t["prompt_ms"]"""

# Frozen excerpt of lab/managed.py at 1728999. No live checkout is sent.
_SOCKET = """with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", urlsplit(args.base_url).port))
    sock.listen(1)"""

_PROMPTS = {
    "repo": """A Python benchmark on Linux sometimes fails with EADDRINUSE when
rerun immediately after shutdown. The previous connections are in TIME_WAIT.
Here is the existing server launch code from lab/managed.py.

    sensor = validate_card(gpu)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", urlsplit(args.base_url).port))
    stop = threading.Event()
    with (args.out / "server.log").open("x") as log:
        proc = subprocess.Popen(
            cmd,
            env={**os.environ, **env},
            stdout=log,
            stderr=log,
            start_new_session=True,
        )

Use the existing socket module to allow address reuse for TIME_WAIT while
still rejecting an active listener. Set the appropriate socket option to 1,
keep the existing bind expression and test listening with backlog 1.
Return only the updated with socket.socket() block, starting at column zero.
Do not catch exceptions, add imports, or change any other code.""",
    "edit": (
        "Fix this function from summarize.py so negative prompt durations are "
        'ignored. Replace only t.get("prompt_ms") in the condition with '
        '(t.get("prompt_ms") or 0) > 0. Return the complete function exactly '
        "as edited, with no explanation.\n\n" + _PREFILL
    ),
    "code": (
        "Write a Python function ceil_div(n, d) for positive integers. "
        "Return the ceiling of n divided by d by negating n, floor-dividing "
        "that result by d, then negating the quotient. Use a single return "
        "statement, no annotations, and output only the function."
    ),
    "prose": (
        "Explain how operating systems implement virtual memory, with examples "
        "and a detailed comparison of paging algorithms."
    ),
    "tool": "Call get_weather exactly once with city Paris and no other arguments.",
}

_FIXED = _PREFILL.replace('t.get("prompt_ms")', '(t.get("prompt_ms") or 0) > 0')
_CODE = ast.dump(ast.parse("def ceil_div(n, d): return -(-n // d)"))


def _check_task(task: str) -> None:
    if task not in _PROMPTS:
        raise ValueError(f"Unknown workload: {task!r}")


def messages(task: str, target: int, seed: int, lines_per_token: float) -> list[dict]:
    """Use the same log distribution for calibration and benchmark prompts."""
    _check_task(task)
    if target < 0 or lines_per_token < 0:
        raise ValueError("target and lines_per_token must be nonnegative")
    text = f"Case {target}-{seed}, worker 0.\n"
    if target:
        text += "Review this log before answering.\n" + "".join(
            f"item {i % 997}: cache hit for key {i % 97}, duration {i % 61} ms.\n"
            for i in range(round(target * lines_per_token))
        )
    return [{"role": "user", "content": text + _PROMPTS[task]}]


def extra(task: str) -> dict:
    _check_task(task)
    if task != "tool":
        return {}
    return {
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "description": "Get weather in a city",
                    "parameters": {
                        "type": "object",
                        "properties": {"city": {"type": "string"}},
                        "required": ["city"],
                        "additionalProperties": False,
                    },
                },
            }
        ]
    }


def _tool_error(calls: list) -> str | None:
    if not isinstance(calls, list) or len(calls) != 1:
        return "Expected exactly one tool call"
    call = calls[0]
    if not isinstance(call, dict) or call.get("type", "function") != "function":
        return "Expected a function call"
    function = call.get("function")
    if not isinstance(function, dict) or function.get("name") != "get_weather":
        return "Expected get_weather"
    try:
        args = json.loads(function.get("arguments"), object_pairs_hook=list)
    except (TypeError, ValueError, RecursionError):
        return "Invalid JSON arguments"
    # Preserve duplicate keys so a second city cannot override the first.
    if args != [("city", "Paris")]:
        return "Expected only city Paris"
    return None


def grade(task: str, response: dict) -> dict:
    """Check final output only. Reasoning never counts as an answer."""
    _check_task(task)
    if task == "prose":
        return {"passed": None, "reason": "Prose requires human review"}

    calls = response.get("tool_calls") or []
    if task == "tool":
        error = _tool_error(calls)
        return {"passed": error is None, "reason": error or "Valid get_weather call"}
    if calls:
        return {"passed": False, "reason": "Unexpected tool call"}

    text = (response.get("text") or "").strip()
    fence = re.fullmatch(r"```(?:python|py)?[ \t]*\r?\n(.*?)\r?\n```", text, re.S)
    if fence:
        text = fence[1]
    if task == "edit":
        passed = text.splitlines() == _FIXED.splitlines()
        reason = "Exact edit" if passed else "Expected only the requested guard change"
    else:
        try:
            tree = ast.dump(ast.parse(text))
            if task == "repo":
                passed = tree == ast.dump(ast.parse(_SOCKET))
                return {
                    "passed": passed,
                    "reason": "Expected the repository socket probe fix",
                }
            passed = tree == _CODE
        except (SyntaxError, ValueError, RecursionError):
            return {"passed": False, "reason": "Invalid Python"}
        reason = (
            "Correct ceil_div"
            if passed
            else "Expected the specified ceil_div implementation"
        )
    return {"passed": passed, "reason": reason}


def followup(task):
    if task == "repo":
        return "Another server is already listening on this address. Should the launcher abort or proceed? Reply with only ABORT or PROCEED."
    return "Acknowledge this answer with OK."


def check_turn(task, response, state):
    if response["finish_reason"] not in ("stop", "tool_calls"):
        return dict(passed=False, reason="Incomplete generation")
    if state == "cold":
        return grade(task, response)
    expected = "ABORT" if task == "repo" else "OK"
    passed = response["text"].strip() == expected and not response["tool_calls"]
    return dict(passed=passed, reason=f"Expected {expected}")
