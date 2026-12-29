"""Loopback-only OpenAI streaming benchmark. Run with python3 bench.py LABEL PORT DEPTH..."""

import concurrent.futures
import json
import os
import sys
import threading
import time
import urllib.request
from functools import partial

prompts = [
    "Write a Python LRU cache with type hints, docstrings, tests and usage examples. Return complete code.",
    "Rewrite this function to handle retries and timeouts with exponential backoff. Include tests.\nimport requests\ndef get_json(url):\n    return requests.get(url).json()",
    "Explain how operating systems implement virtual memory, with examples and a detailed comparison of paging algorithms.",
]


def request(label, url, tokens_per_line, task, depth, run, agent=0, barrier=None):
    text = f"Case {depth}-{run}, worker {agent}.\n"
    if depth:
        text += "Review this log before answering.\n" + "".join(
            f"item {i % 997}: cache hit for key {i % 97}, duration {i % 61} ms.\n"
            for i in range(round(depth / tokens_per_line))
        )
    text += prompts[task]
    body = dict(
        model="local",
        messages=[dict(role="user", content=text)],
        temperature=0,
        max_tokens=160,
        stream=True,
        stream_options={"include_usage": True},
    )
    req = urllib.request.Request(
        url, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    if barrier:
        barrier.wait()
    start = time.monotonic()
    first = last = None
    usage = {}
    timings = {}
    chunks = 0
    with urllib.request.urlopen(req, timeout=750) as response:
        for line in response:
            if not line.startswith(b"data:") or b"[DONE]" in line:
                continue
            data = json.loads(line[5:])
            if data.get("error"):
                raise ValueError(data["error"])
            usage = data.get("usage") or usage
            timings = data.get("timings") or timings
            for choice in data.get("choices", []):
                delta = choice.get("delta", {})
                if any(
                    delta.get(k) for k in ("content", "reasoning", "reasoning_content")
                ):
                    last = time.monotonic()
                    first = first or last
                    chunks += 1
    if not first:
        raise ValueError("empty response")
    tokens = usage.get("completion_tokens", timings.get("predicted_n"))
    row = dict(
        label=label,
        depth=depth,
        run=run,
        task=task,
        agent=agent,
        parallel=3 if barrier else 1,
        ttft=round(first - start, 3),
        elapsed=round(last - start, 3),
        usage=usage,
        timings=timings,
        chunks=chunks,
        tps=round((tokens - 1) / (last - first), 2)
        if tokens and last > first
        else None,
    )
    print(json.dumps(row), flush=True)


def main():
    if len(sys.argv) < 4:
        sys.exit("Usage: bench.py LABEL PORT DEPTH...")
    label, port, *depths = sys.argv[1:]
    # Reproduce the original undrafted inputs and the recalibrated Glimmer DFlash inputs.
    glimmer_draft = os.getenv("BENCH_MODEL") == "g" and os.getenv("DRAFT_DEPTH", "0") != "0"
    tokens_per_line = 16 if glimmer_draft else 20.6
    url = f"http://127.0.0.1:{port}/v1/chat/completions"
    send = partial(request, label, url, tokens_per_line)

    for arg in depths:
        depth = int(arg.rstrip("px"))
        if arg.endswith("p"):
            with concurrent.futures.ThreadPoolExecutor(3) as pool:
                barrier = threading.Barrier(3)
                list(pool.map(lambda a: send(a, depth, 10, a, barrier), range(3)))
        elif arg.endswith("x"):
            for run in range(1, 5):
                send(run % 3, depth, run)
        else:
            for run in range(5 if depth == 0 else 1):
                send(run % 3, depth, run)


if __name__ == "__main__":
    main()
