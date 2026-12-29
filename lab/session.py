"""Replay two coding conversations serially, grouped and interleaved.

Each repeat records real histories in memory in the first order and replays
them verbatim in the other. Managed orders start on separate Ruby processes.
External server caches cannot be reset by this client.
"""

import argparse
import hashlib
import json
import math
import os
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from . import client, managed, report, telemetry, workloads
from .run import encode, response_digest, save

ORDERS = {
    "grouped": ((0, 1), (0, 2), (1, 1), (1, 2)),
    "interleaved": ((0, 1), (1, 1), (0, 2), (1, 2)),
}


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument("--profile", type=Path)
    target.add_argument("--base-url", help="External OpenAI base URL including /v1")
    p.add_argument("--card", type=int, choices=(0, 1))
    p.add_argument("--model")
    p.add_argument("--key-env", help="Environment variable holding the API key")
    p.add_argument("--second", choices=("edit", "code"), default="edit")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--max-tokens", type=int, default=2048)
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument(
        "--depth", type=int, default=0, help="Approximate log tokens per first prompt"
    )
    p.add_argument("--tokens-per-line", type=float, default=16)
    args = p.parse_args(argv)
    if (
        not 0 <= args.depth <= 131072
        or not math.isfinite(args.tokens_per_line)
        or args.tokens_per_line < 1
    ):
        p.error("Invalid depth or calibration")
    if min(args.repeat, args.max_tokens, args.timeout) < 1:
        p.error("repeat, max-tokens and timeout must be positive")
    if args.profile:
        if args.card is None or args.key_env:
            p.error("Ruby requires --card and does not accept credentials")
        profile = json.loads(args.profile.read_text())
        args.model = args.model or profile["model"]
        args.quant = profile["quant"]
        args.engine = "ruby"
        args.ruby_sessions = bool(profile.get("ruby_sessions"))
        args.clients, args.depths, args.trace = [1], [args.depth], False
        args.base_url = f"http://127.0.0.1:{18976 + args.card}/v1"
        if args.depth + 2 * args.max_tokens + 1024 > profile["context"]:
            p.error("Reserve context for both turns")
        managed.build(args, profile)
    else:
        if not args.model or args.card is not None:
            p.error("External replay requires --model and no --card")
        url = urlsplit(args.base_url)
        local = url.scheme == "http" and url.hostname in (
            "localhost",
            "127.0.0.1",
            "::1",
        )
        if (
            (not local and url.scheme != "https")
            or not url.hostname
            or (url.username is not None or url.query or url.fragment)
        ):
            p.error("Use HTTPS or loopback HTTP without credentials, query or fragment")
    return args


@contextmanager
def server(args, manifest, run, order):
    if not args.profile:
        yield os.environ[args.key_env] if args.key_env else None
        return
    if manifest["launches"]:
        time.sleep(4)
    info = {"gpu": manifest["gpu"], "run": run, "order": order}
    manifest["launches"].append(info)
    # Keep server logs and credentials out of the replay artifacts.
    with TemporaryDirectory() as directory:
        launch_args = argparse.Namespace(**vars(args))
        launch_args.out = Path(directory)
        launch_args.ruby_api_key = secrets.token_hex(32) if args.ruby_sessions else None
        with managed.launch(launch_args, info):
            monitor = telemetry.Monitor(args.card, Path(directory) / "sensors.jsonl")
            monitor.start()
            try:
                yield launch_args.ruby_api_key
            finally:
                monitor.stop()
                info["telemetry"] = monitor.summary()


def replay(args, run, order, histories, key, stream, manifest):
    tasks = ("repo", args.second)
    headers = [None, None]
    if not args.profile or args.ruby_sessions:
        name = "X-Ruby-Session" if args.profile else "X-Session-Id"
        headers = [
            {name: hashlib.sha256(secrets.token_bytes(32)).hexdigest()} for _ in tasks
        ]
    rows = {}
    for agent, turn in ORDERS[order]:
        task = tasks[agent]
        messages = histories[agent, turn]
        start = time.monotonic()
        rsp = client.complete(
            args.base_url,
            args.model,
            messages,
            args.max_tokens,
            timeout=args.timeout,
            extra={"temperature": 0},
            api_key=key,
            session_headers=headers[agent],
        )
        wall = time.monotonic() - start
        if turn == 1 and (agent, 2) not in histories:
            assistant = {"role": "assistant", "content": rsp["text"]}
            if rsp["reasoning"]:
                assistant["reasoning_content"] = rsp["reasoning"]
            histories[agent, 2] = messages + [
                assistant,
                {"role": "user", "content": workloads.followup(task)},
            ]
        metrics = report._metrics(rsp)
        grade = workloads.check_turn(task, rsp, "cold" if turn == 1 else "followup")
        row = {
            "run": run,
            "order": order,
            "task": task,
            "turn": turn,
            "agent": agent,
            "prompt_tokens": metrics["actual_prompt_tokens"],
            "cached_tokens": metrics["cached_tokens"],
            "completion_tokens": metrics["completion_tokens"],
            "ttft_s": rsp["ttft_s"],
            "wall_s": wall,
            "grade": grade,
            "request_sha256": hashlib.sha256(encode(messages).encode()).hexdigest(),
            "answer_sha256": response_digest({**rsp, "reasoning": ""}),
            "response_sha256": response_digest(rsp),
        }
        rows[agent, turn] = row
        print(encode(row), file=stream, flush=True)
        manifest["completed"] += 1
        manifest["failed_checks"] += int(not grade["passed"])
    return rows


def compare(pair):
    comparisons = []
    for index, grouped in pair["grouped"].items():
        other = pair["interleaved"][index]
        if grouped["request_sha256"] != other["request_sha256"]:
            raise ValueError("Mismatched replay requests")
        row = {
            "run": grouped["run"],
            "agent": grouped["agent"],
            "task": grouped["task"],
            "turn": grouped["turn"],
            "same_answer": grouped["answer_sha256"] == other["answer_sha256"],
            "same_response": grouped["response_sha256"] == other["response_sha256"],
        }
        for metric in ("prompt_tokens", "cached_tokens", "ttft_s", "wall_s"):
            a, b = grouped[metric], other[metric]
            row[metric + "_delta"] = None if None in (a, b) else b - a
        comparisons.append(row)
    return comparisons


def execute(args):
    if args.key_env and not os.environ.get(args.key_env):
        raise ValueError("Empty API key")
    args.out.mkdir(parents=True, exist_ok=False)
    manifest = {
        "config": vars(args).copy(),
        "status": "running",
        "completed": 0,
        "failed_checks": 0,
        "response_changes": 0,
        "delta": "interleaved minus grouped",
        "launches": [],
    }
    if args.profile:
        manifest["gpu"] = telemetry.device_info(args.card)
    path = args.out / "manifest.json"
    save(path, manifest)
    try:
        with (
            (args.out / "requests.jsonl").open("x") as stream,
            (args.out / "comparison.jsonl").open("x") as comparison,
        ):
            for run in range(args.repeat):
                histories = {
                    (i, 1): workloads.messages(
                        task,
                        args.depth,
                        args.seed + 2 * run + i,
                        1 / args.tokens_per_line,
                    )
                    for i, task in enumerate(("repo", args.second))
                }
                pair = {}
                orders = reversed(ORDERS) if run % 2 else ORDERS
                for order in orders:
                    with server(args, manifest, run, order) as key:
                        pair[order] = replay(
                            args, run, order, histories, key, stream, manifest
                        )
                for row in compare(pair):
                    manifest["response_changes"] += int(
                        not row["same_response"] or not row["same_answer"]
                    )
                    print(encode(row), file=comparison, flush=True)
                save(path, manifest)
        manifest["status"] = "complete"
    except BaseException as error:
        manifest.update(status="failed", error=type(error).__name__)
        raise
    finally:
        save(path, manifest)
    return 2 if manifest["failed_checks"] or manifest["response_changes"] else 0


if __name__ == "__main__":
    raise SystemExit(execute(parse()))
