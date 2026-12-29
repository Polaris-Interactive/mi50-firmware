"""Authenticated local-only Ruby comparisons, recording fingerprints not output."""

import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from lab import workloads
from lab.client import complete
from lab.run import response_digest

PORT = 18984
URL = f"http://127.0.0.1:{PORT}"
ROOT = Path(__file__).parent


def cases(group):
    if group == "graded":
        for task in ("repo", "code", "edit", "tool"):
            yield task, workloads.messages(task, 0, 42, 1 / 16)[0]["content"], task
    elif group == "patch":
        # Regenerate with a changed requirement at the end of the request.
        for module in ("cache", "queue"):
            for timeout in (30, 60):
                fields = [
                    "hits",
                    "misses",
                    "retries",
                    "errors",
                    "timeouts",
                    "reads",
                    "writes",
                    "capacity",
                    "size",
                    "in_flight",
                    "evictions",
                    "expired",
                    "canceled",
                    "rejected",
                    "pending",
                    "completed",
                    "failed",
                    "bytes_in",
                    "bytes_out",
                    "max_clients",
                    "total_clients",
                    "max_size",
                    "max_workers",
                    "active_workers",
                    "disabled_workers",
                    "start_time",
                    "last_check",
                    "delay",
                    "interval",
                    "timeout",
                ]
                prompt = (
                    f"Generate a Python settings module for our {module} service. Output only assignments, one per line. Each line must use the exact form NAME = VALUE. Names must be uppercase and prefixed by {module.upper()}_. No comments, blank lines, or Markdown fences. In this exact order, create variables for "
                    + ", ".join(fields)
                    + f". Initialize every variable to 0 except timeout which must be {timeout}."
                )
                yield f"{module}-{timeout}", prompt, module
    elif group == "fresh":
        for task in ("web", "code", "prose"):
            yield task, (ROOT / (task + ".txt")).read_text(), task
    elif group == "revision":
        for name, field in [
            ("Account", "email"),
            ("Invoice", "amount"),
            ("Shipment", "tracking_id"),
        ]:
            for i, typ in enumerate(("str", "int")):
                prompt = f"""Write only a Python module using dataclasses, without Markdown. Implement a {name} database record and repository with create, read, update and delete. Use SQLite with parameterized SQL, a context manager and useful type annotations. Include all imports. Fields in order: id: int, name: str, created_at: str, {field}: {typ}. Include tests."""
                yield f"{name}-{i}", prompt, name
    elif group == "holdout":
        for task, prompt in [
            (
                "rust",
                "Write a Rust function for merging sorted iterators and include tests for equal keys.",
            ),
            (
                "sql",
                "Show how to implement idempotent billing in PostgreSQL. Include a schema and transaction.",
            ),
            (
                "science",
                "Describe the water cycle and explain how a forest influences local humidity.",
            ),
            (
                "go",
                "Implement a Go worker pool using channels and context cancellation. Include an example.",
            ),
        ]:
            yield task, prompt, task
    else:
        raise ValueError(group)


def run(output, variant, group, limit):
    device = Path("/sys/class/drm/card0/device")
    for _ in range(20):
        if (
            int((device / "mem_info_vram_used").read_text()) < 100000000
            and int((device / "gpu_busy_percent").read_text()) == 0
        ):
            break
        time.sleep(1)
    else:
        raise RuntimeError("MI50 0 occupied")
    target = next(Path("..").glob("Muse-Glimmer*.gguf"))
    draft = next(Path("..").glob("dflash-Muse*.gguf"))
    engine, _, depth = variant.partition("@")
    # The final adaptive build also supports the earlier revision-only arm.
    binary = "adaptive-wide" if engine == "rev-wide" else engine
    exe = Path("build") / binary / "g9-server"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("G9_", "MI50_"))}
    env.update(
        ROCR_VISIBLE_DEVICES="0",
        ROCBLAS_USE_HIPBLASLT="0",
        MI50_REVISE="1" if "rev" in variant else "0",
    )
    if engine.startswith("adaptive-"):
        env.update(MI50_DRAFT_BUDGET="1", MI50_REVISE="1")
    output = Path(output)
    key = secrets.token_hex(32)
    sessions = {}
    with (
        tempfile.TemporaryFile() as temp,
        output.with_suffix(".log").open("xb") as log,
        output.open("x") as rows,
    ):
        temp.write((key + "\n").encode())
        temp.seek(0)
        cmd = [
            str(exe),
            str(target),
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--ctx",
            "106496",
            "--kv",
            "f16",
            "--slots",
            "1",
            "--batch-max",
            "1",
            "--dflash-file",
            str(draft),
            "--dflash-n-max",
            depth or "15",
            "--api-key-file",
            f"/proc/self/fd/{temp.fileno()}",
        ]
        proc = subprocess.Popen(
            cmd, env=env, stdout=log, stderr=log, pass_fds=(temp.fileno(),)
        )
        try:
            for _ in range(300):
                if proc.poll() is not None:
                    raise RuntimeError("server exited")
                try:
                    with urllib.request.urlopen(URL + "/health", timeout=1) as r:
                        if r.status == 200:
                            break
                except OSError:
                    time.sleep(0.25)
            else:
                raise TimeoutError("startup")
            suite = group.split("+")
            for group, task, prompt, scope in (
                (g, *case) for g in suite for case in cases(g)
            ):
                scope = group + "-" + scope
                sid = sessions.setdefault(scope, secrets.token_hex(32))
                messages = [dict(role="user", content=prompt)]
                extra = {"temperature": 0, "seed": 42}
                if group == "graded":
                    extra.update(workloads.extra(task))
                start = time.monotonic()
                result = complete(
                    URL + "/v1",
                    "glimmer",
                    messages,
                    limit,
                    api_key=key,
                    session_headers={"X-Ruby-Session": sid},
                    extra=extra,
                )
                wall = time.monotonic() - start
                usage = result["usage"]
                rec = dict(
                    group=group,
                    task=task,
                    variant=variant,
                    request=hashlib.sha256(prompt.encode()).hexdigest(),
                    output=response_digest(result),
                    wall=wall,
                    ttft=result["ttft_s"],
                    tokens=usage["completion_tokens"],
                    finish=result["finish_reason"],
                    cache=usage.get("prompt_tokens_details", {}).get("cached_tokens"),
                    timings=result["timings"],
                )
                rec["answer"] = response_digest({**result, "reasoning": ""})
                if group == "graded":
                    rec["passed"] = workloads.check_turn(task, result, "cold")["passed"]
                if group == "patch":
                    fields = (
                        prompt.split("variables for ")[1]
                        .split(". Initialize")[0]
                        .split(", ")
                    )
                    timeout = int(task.split("-")[1])
                    expected = "\n".join(
                        f"{task.split('-')[0].upper()}_{field.upper()} = {timeout if field == 'timeout' else 0}"
                        for field in fields
                    )
                    rec["passed"] = (
                        result["text"].strip() == expected and rec["finish"] == "stop"
                    )
                print(json.dumps(rec), file=rows, flush=True)
                print(
                    task,
                    variant,
                    round(wall, 3),
                    rec["tokens"],
                    rec["output"][:10],
                    flush=True,
                )
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    run(*sys.argv[1:4], int(sys.argv[4]))
