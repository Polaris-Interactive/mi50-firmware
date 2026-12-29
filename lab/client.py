"""Streaming OpenAI chat completions for local servers and Lodestar."""

import json
import time
import urllib.error
import urllib.request
from http.client import HTTPException


def _merge_tools(calls, fragments):
    for fragment in fragments:
        index = fragment.get("index", 0)
        call = calls.setdefault(
            index,
            {
                "id": "",
                "type": "function",
                "function": {"name": "", "arguments": ""},
            },
        )
        call["id"] += fragment.get("id") or ""
        if fragment.get("type"):
            call["type"] = fragment["type"]
        function = fragment.get("function") or {}
        for field in ("name", "arguments"):
            call["function"][field] += function.get(field) or ""


def _consume(response, start, timeout):
    text, reasoning = [], []
    calls, usage, timings = {}, {}, {}
    first = last = finish = None
    for line in response:
        elapsed = time.monotonic() - start
        if elapsed > timeout:
            raise TimeoutError("Chat completion timed out")
        if not line.startswith(b"data:"):
            continue  # Includes queue comments and heartbeat lines.
        payload = line[5:].strip()
        if not payload:
            continue
        if payload == b"[DONE]":
            break
        chunk = json.loads(payload)
        if chunk.get("error") or chunk.get("object") == "error":
            raise RuntimeError("Server reported a streaming error")
        usage.update(chunk.get("usage") or {})
        timings.update(chunk.get("timings") or {})
        for choice in chunk.get("choices") or ():
            if choice.get("index", 0) != 0:
                continue
            finish = choice.get("finish_reason") or finish
            if finish == "error":
                raise RuntimeError("Generation failed")
            delta = choice.get("delta") or {}
            content = delta.get("content")
            thought = delta.get("reasoning_content") or delta.get("reasoning")
            tools = delta.get("tool_calls")
            if content or thought or tools:
                if first is None:
                    first = elapsed
                last = elapsed
            if content:
                text.append(content)
            if thought:
                reasoning.append(thought)
            if tools:
                _merge_tools(calls, tools)
    else:
        raise RuntimeError("Incomplete stream: missing [DONE]")
    if first is None:
        raise RuntimeError("Empty completion stream")
    return dict(
        ttft_s=first,
        elapsed_s=last,
        usage=usage,
        timings=timings,
        text="".join(text),
        reasoning="".join(reasoning),
        tool_calls=[calls[i] for i in sorted(calls)],
        finish_reason=finish,
    )


def complete(
    base_url,
    model,
    messages,
    max_tokens,
    *,
    api_key=None,
    timeout=900,
    extra=None,
    session_headers=None,
) -> dict:
    """Measure first and last output from request start, including queue time."""
    body = dict(model=model, messages=messages, max_tokens=max_tokens)
    body.update(extra or {})
    body["stream"] = True
    body["stream_options"] = {**body.get("stream_options", {}), "include_usage": True}
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        json.dumps(body).encode(),
        {"Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    for name, value in (session_headers or {}).items():
        if name.lower() not in ("x-session-id", "x-ruby-session"):
            raise ValueError("Unsupported session header")
        request.add_unredirected_header(name, value)
    if api_key:
        request.add_unredirected_header("Authorization", f"Bearer {api_key}")
    start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return _consume(response, start, timeout)
    except urllib.error.HTTPError as error:
        error.close()
        raise RuntimeError(f"Chat completion HTTP {error.code}") from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise TimeoutError("Chat completion timed out") from None
        raise RuntimeError("Chat completion connection failed") from None
    except TimeoutError:
        raise TimeoutError("Chat completion timed out") from None
    except (HTTPException, OSError):
        raise RuntimeError("Chat completion connection interrupted") from None
    except (ValueError, TypeError, AttributeError):
        raise RuntimeError("Invalid chat completion stream") from None
