"""Reproducible, model-independent OpenAI-compatible inference trials."""

import argparse
import concurrent.futures
import hashlib
import itertools
import json
import math
import os
import platform
import random
import sys
import threading
import time
import uuid
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import urlsplit

from . import client, report, telemetry, workloads


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--model", required=True, help="OpenAI model ID")
    p.add_argument("--engine", required=True)
    p.add_argument("--quant", required=True)
    p.add_argument("--base-url", default="http://127.0.0.1:18976/v1")
    p.add_argument(
        "--key-env", help="Opt in to authentication using this environment variable"
    )
    p.add_argument("--depths", type=int, nargs="+", default=[0, 8192])
    p.add_argument("--clients", type=int, nargs="+", default=[1])
    p.add_argument(
        "--tasks",
        nargs="+",
        choices=["edit", "code", "prose", "tool", "repo"],
        default=["edit", "code", "prose", "tool"],
    )
    p.add_argument("--repeat", type=int, default=5)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--max-tokens", type=int, default=512)
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument(
        "--tokens-per-line",
        type=float,
        required=True,
        help="Calibrated filler token count",
    )
    p.add_argument(
        "--followup",
        action="store_true",
        help="Append one user turn after each non-tool batch",
    )
    p.add_argument(
        "--card", type=int, help="Sample this local AMD card during measured requests"
    )
    p.add_argument("--no-warmup", action="store_true")
    p.add_argument("--plan", action="store_true", help="Print trial dimensions only")
    p.add_argument(
        "--trace",
        action="store_true",
        help="Collect rocprofv3 kernel CSV for a managed run",
    )
    p.add_argument("--profile", type=Path, help="Managed local engine profile JSON")
    args = p.parse_args(argv)
    url = urlsplit(args.base_url)
    if (
        (
            url.scheme != "https"
            and not (
                url.scheme == "http"
                and url.hostname in ("localhost", "127.0.0.1", "::1")
            )
        )
        or not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
    ):
        p.error(
            "Expected HTTPS or local HTTP base URL without credentials, query or fragment"
        )
    if (
        min(*args.clients, args.timeout, args.max_tokens, args.repeat) < 1
        or max(args.clients) > 64
        or min(args.depths) < 0
        or not math.isfinite(args.tokens_per_line)
        or args.tokens_per_line <= 0
    ):
        p.error("Check positive parameters, nonnegative depth and at most 64 clients")
    if args.trace and not args.profile:
        p.error("--trace requires --profile")
    if args.profile and (args.card not in (0, 1) or args.key_env):
        p.error("Managed profiles require --card 0 or 1 and no credentials")
    if args.profile:
        args.base_url = f"http://127.0.0.1:{18976 + args.card}/v1"
    return args


def encode(obj):
    return json.dumps(obj, default=str, allow_nan=False, sort_keys=True)


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(encode(obj) + "\n")
    tmp.replace(path)


def response_digest(rsp):
    """Fingerprint model output without retaining text or server-generated IDs."""
    payload = {k: rsp[k] for k in ("text", "reasoning", "finish_reason")}
    payload["tool_calls"] = [
        {k: v for k, v in call.items() if k != "id"} for call in rsp["tool_calls"]
    ]
    return hashlib.sha256(encode(payload).encode()).hexdigest()


def batch(args, call, requests, task, depth, run, state):
    n = len(requests)
    sync = threading.Barrier(n, timeout=30)

    def one(agent):
        msg = requests[agent]
        sync.wait()
        start = time.monotonic()
        rsp = call(msg, task if state == "cold" else None)
        end = time.monotonic()
        grade = workloads.check_turn(task, rsp, state)
        assistant = {"role": "assistant", "content": rsp["text"]}
        if rsp["reasoning"]:
            assistant["reasoning_content"] = rsp["reasoning"]
        row = {
            k: rsp[k]
            for k in ("ttft_s", "elapsed_s", "usage", "timings", "finish_reason")
        }
        row.update(
            agent=agent,
            response_sha256=response_digest(rsp),
            answer_sha256=response_digest({**rsp, "reasoning": ""}),
            grade=grade,
            start_s=start,
            end_s=end,
            request_sha256=hashlib.sha256(encode(msg).encode()).hexdigest(),
        )
        return row, msg + [
            assistant,
            {"role": "user", "content": workloads.followup(task)},
        ]

    with concurrent.futures.ThreadPoolExecutor(n) as pool:
        rows, continuations = zip(*pool.map(one, range(n)))
    wall = max(r["end_s"] for r in rows) - min(r["start_s"] for r in rows)
    overlap = max(0, min(r["end_s"] for r in rows) - max(r["start_s"] for r in rows))
    uid = uuid.uuid4().hex
    for row in rows:
        row.update(
            label=args.out.name,
            model=args.model,
            engine=args.engine,
            quant=args.quant,
            task=task,
            depth=depth,
            parallel=n,
            run=run,
            batch_id=uid,
            batch_s=wall,
            overlap_s=overlap,
            cache_state=state,
        )
    return rows, continuations


def execute(args):
    matrix = list(
        itertools.product(args.depths, args.clients, args.tasks, range(args.repeat))
    )
    random.Random(args.seed).shuffle(matrix)
    count = sum(
        n * (1 + int(args.followup and task != "tool")) for _, n, task, _ in matrix
    )
    if args.profile:
        from .managed import build

        build(args, json.loads(args.profile.read_text()))
    if args.plan:
        print(encode(dict(config=vars(args), batches=len(matrix), requests=count)))
        return
    key = os.environ[args.key_env] if args.key_env else None
    if args.key_env and not key:
        raise ValueError("Empty API key")

    def call(msg, task):
        extra = {"temperature": 0}
        if task:
            extra.update(workloads.extra(task))
        return client.complete(
            args.base_url,
            args.model,
            msg,
            args.max_tokens if task or len(msg) > 1 else min(args.max_tokens, 16),
            timeout=args.timeout,
            api_key=key,
            extra=extra,
        )

    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    manifest = dict(
        schema=1,
        config=vars(args),
        expected_requests=count,
        status="starting",
        start_unix=time.time(),
        python=platform.python_version(),
        kernel=platform.release(),
        completed=0,
        failed_checks=0,
        sources={
            f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in Path(__file__).parent.glob("[!.]*.py")
        },
    )
    if args.card is not None:
        manifest["gpu"] = telemetry.device_info(args.card)
    save(out / "manifest.json", manifest)
    tokens = 0
    known = True
    rows_file = out / "requests.jsonl"
    try:
        manager = nullcontext()
        if args.profile:
            from .managed import launch

            manager = launch(args, manifest)
        with manager, rows_file.open("x") as stream:
            if not args.no_warmup:
                call([{"role": "user", "content": "Reply OK."}], None)
            monitor = (
                telemetry.Monitor(args.card, out / "samples.jsonl")
                if args.card is not None
                else None
            )
            if monitor:
                monitor.start()
            manifest.update(status="running", measurement_start_s=time.monotonic())
            try:
                for index, (depth, n, task, run) in enumerate(matrix):
                    print(
                        f"{index + 1}/{len(matrix)} {task} depth={depth} clients={n} repeat={run + 1}",
                        flush=True,
                    )
                    manifest["current"] = [depth, n, task, run]
                    save(out / "manifest.json", manifest)
                    requests = [
                        workloads.messages(
                            task,
                            depth,
                            args.seed + index * 100 + i,
                            1 / args.tokens_per_line,
                        )
                        for i in range(n)
                    ]
                    states = (
                        ["cold", "followup"]
                        if args.followup and task != "tool"
                        else ["cold"]
                    )
                    for state in states:
                        rows, requests = batch(
                            args, call, requests, task, depth, run, state
                        )
                        for row in rows:
                            stream.write(encode(row) + "\n")
                            manifest["completed"] += 1
                            manifest["failed_checks"] += int(
                                row["grade"]["passed"] is False
                            )
                            completion = row["usage"].get(
                                "completion_tokens", row["timings"].get("predicted_n")
                            )
                            if completion is None:
                                known = False
                            else:
                                tokens += completion
                        stream.flush()
            finally:
                if monitor:
                    monitor.stop()
                    stats = monitor.summary()
                    total = time.monotonic() - manifest["measurement_start_s"]
                    if (
                        known
                        and tokens
                        and stats.get("energy_j") is not None
                        and stats["energy_coverage_s"] >= total * 0.95
                        and manifest["completed"] == count
                    ):
                        stats["joules_per_output_token"] = stats["energy_j"] / tokens
                    manifest["telemetry"] = stats
        manifest.pop("current", None)
        manifest["status"] = "complete"
    except BaseException as e:
        manifest.update(status="failed", error=type(e).__name__)
        raise
    finally:
        manifest["finish_unix"] = time.time()
        save(out / "manifest.json", manifest)
        if rows_file.exists():
            with (out / "summary.csv").open("w") as f:
                report.write_csv([rows_file], f)
    return int(manifest["failed_checks"] > 0) * 2


if __name__ == "__main__":
    sys.exit(execute(parse()))
