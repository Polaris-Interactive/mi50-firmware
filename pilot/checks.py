"""Probe tool calls and prefix reuse on the local pilot server."""

import json
import os
import sys
import time
import urllib.request as u

port = 18976 + int(os.environ.get("CARD", 0))


def chat(messages, **extra):
    data = dict(model="local", messages=messages, temperature=0, stream=False, **extra)
    start = time.monotonic()
    with u.urlopen(
        u.Request(
            f"http://127.0.0.1:{port}/v1/chat/completions",
            json.dumps(data).encode(),
            {"Content-Type": "application/json"},
        ),
        timeout=400,
    ) as r:
        result = json.load(r)
    return result, round(time.monotonic() - start, 3)


def user(text):
    return dict(role="user", content=text)


def tool():
    t = dict(
        type="function",
        function=dict(
            name="get_weather",
            description="Get weather in a city",
            parameters=dict(
                type="object",
                properties=dict(city=dict(type="string")),
                required=["city"],
            ),
        ),
    )
    r, elapsed = chat(
        [user("Use the get_weather tool for Paris now. Call it once with city Paris.")],
        tools=[t],
        max_tokens=512,
        reasoning_effort="off",
    )
    calls = r["choices"][0]["message"].get("tool_calls") or []
    ok = (
        len(calls) == 1
        and calls[0]["function"]["name"] == "get_weather"
        and json.loads(calls[0]["function"]["arguments"]) == {"city": "Paris"}
    )
    print(json.dumps(dict(tool_valid=ok, calls=calls, elapsed=elapsed)), flush=True)


def cache():
    default = 512 if os.environ.get("BENCH_MODEL", "g") == "g" else 3976
    count = int(os.environ.get("CACHE_LINES", default))
    text = "".join(
        f"item {i % 997}: cache hit for key {i % 97}, duration {i % 61} ms.\n"
        for i in range(count)
    )
    messages = [user("Read this log.\n" + text + "\nReply OK.")]
    for n in range(2):
        r, elapsed = chat(messages, max_tokens=8)
        print(
            json.dumps(
                dict(
                    cache_pass=n,
                    elapsed=elapsed,
                    usage=r.get("usage"),
                    timings=r.get("timings"),
                )
            ),
            flush=True,
        )
        messages.extend([r["choices"][0]["message"], user("Acknowledge once more.")])


def main():
    for check in sys.argv[1:]:
        try:
            {"cache": cache, "tool": tool}[check]()
        except Exception as e:
            print(json.dumps(dict(check=check, error=str(e))), flush=True)


if __name__ == "__main__":
    main()
