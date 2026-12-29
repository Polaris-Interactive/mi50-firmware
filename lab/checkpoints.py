"""Measure replay after a long branch and an explicit namespace reset."""

import hashlib
import json
import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from . import client, report, session, telemetry, workloads
from .run import encode, response_digest, save


def probe(args, key, stream):
    base = workloads.messages("tool", 1024, args.seed, 1 / args.tokens_per_line)
    headers = {"X-Ruby-Session": secrets.token_hex(32)}
    extra = dict(temperature=0, prompt_cache_key="branch", **workloads.extra("tool"))
    rows = []
    branch = []
    for stage in ("cold", "extend", "rewind", "reset"):
        prompt = branch if stage == "extend" else base
        start = time.monotonic()
        response = client.complete(
            args.base_url,
            args.model,
            prompt,
            args.max_tokens,
            timeout=args.timeout,
            api_key=key,
            session_headers=headers,
            extra=dict(extra, prompt_cache_reset=stage == "reset"),
        )
        metrics = report._metrics(response)
        row = dict(
            stage=stage,
            wall_s=time.monotonic() - start,
            ttft_s=response["ttft_s"],
            prompt_tokens=metrics["actual_prompt_tokens"],
            cached_tokens=metrics["cached_tokens"],
            request_sha256=hashlib.sha256(encode(prompt).encode()).hexdigest(),
            response_sha256=response_digest(response),
            answer_sha256=response_digest({**response, "reasoning": ""}),
            grade=workloads.check_turn("tool", response, "cold"),
        )
        rows.append(row)
        print(encode(row), file=stream, flush=True)
        if stage == "cold":
            if not row["grade"]["passed"]:
                return rows
            # Normalize only the server-generated transport ID.
            call = {**response["tool_calls"][0], "id": "call_weather"}
            branch = base + [
                dict(
                    role="assistant",
                    content=response["text"],
                    tool_calls=[call],
                    reasoning_content=response["reasoning"],
                ),
                dict(role="tool", tool_call_id=call["id"], content='{"temp_c":14}'),
                *workloads.messages(
                    "tool", 3072, args.seed + 1, 1 / args.tokens_per_line
                ),
            ]
    return rows


def execute(args):
    if not args.profile or not args.ruby_sessions or args.repeat != 1 or args.depth:
        raise ValueError(
            "Use one managed, authenticated session with the built-in branch depths"
        )
    profile = json.loads(args.profile.read_text())
    if profile["context"] < 6144 + 2 * args.max_tokens:
        raise ValueError("Reserve context for the branch and both generations")
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    info = dict(
        config=vars(args).copy(),
        gpu=telemetry.device_info(args.card),
        launches=[],
        status="failed",
    )
    try:
        pairs = []
        with TemporaryDirectory() as temp:
            for index, budget in enumerate((0, 4096)):
                trial = type(args)(**vars(args))
                trial.profile = Path(temp) / "branch.json"
                save(trial.profile, dict(profile, checkpoint_mb=budget))
                with (
                    session.server(trial, info, index, str(budget)) as key,
                    (out / f"{budget}.jsonl").open("x") as stream,
                ):
                    rows = probe(trial, key, stream)
                pairs.append(
                    [(r["request_sha256"], r["response_sha256"]) for r in rows]
                )
                valid = len(rows) == 4 and all(r["grade"]["passed"] for r in rows)
                info["launches"][-1].update(
                    grades_passed=valid,
                    reset_cold=valid and rows[-1]["cached_tokens"] == 0,
                    exact_replay=valid
                    and rows[0]["response_sha256"]
                    == rows[2]["response_sha256"]
                    == rows[3]["response_sha256"],
                )
                save(out / "manifest.json", info)
        info["matched_budgets"] = pairs[0] == pairs[1]
        info["status"] = "complete"
    finally:
        save(out / "manifest.json", info)
    return (
        0
        if info["matched_budgets"]
        and all(
            r["grades_passed"] and r["reset_cold"] and r["exact_replay"]
            for r in info["launches"]
        )
        else 2
    )


if __name__ == "__main__":
    raise SystemExit(execute(session.parse()))
