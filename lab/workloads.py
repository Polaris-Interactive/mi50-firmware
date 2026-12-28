"""Reproducible chat workloads and offline checks for final responses."""

import ast
import json
import re

# From summarize.py, dedented from the reporting loop.
_PREFILL = """def prefill(row):
    t = row["timings"]
    if t.get("prompt_ms") and t.get("prompt_n"):
        return t["prompt_n"] * 1000 / t["prompt_ms"]"""

_PROMPTS = {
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
            passed = ast.dump(ast.parse(text)) == _CODE
        except (SyntaxError, ValueError, RecursionError):
            return {"passed": False, "reason": "Invalid Python"}
        reason = (
            "Correct ceil_div"
            if passed
            else "Expected the specified ceil_div implementation"
        )
    return {"passed": passed, "reason": reason}
