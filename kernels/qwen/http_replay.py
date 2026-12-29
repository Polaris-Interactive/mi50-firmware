"""One resident Qwen4 HTTP server per arm. Scope every request separately."""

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

from lab.client import complete
from lab.run import response_digest

URL = "http://127.0.0.1:18985"
ROOT = Path(__file__).parent
MODEL = "/srv/models/Qwen4-35B-A3B-GGUF/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf"


def run(mode, path):
    if mode not in ("bin", "qcopy"):
        raise ValueError(mode)
    device = Path("/sys/class/drm/card1/device")
    for _ in range(25):
        if (
            int((device / "mem_info_vram_used").read_text()) < 100000000
            and int((device / "gpu_busy_percent").read_text()) == 0
        ):
            break
        time.sleep(1)
    else:
        raise RuntimeError("MI50 1 occupied")
    env = dict(
        os.environ,
        ROCR_VISIBLE_DEVICES="1",
        ROCBLAS_USE_HIPBLASLT="0",
        MI50_COPY="1" if mode == "qcopy" else "0",
    )
    key = secrets.token_hex(32)
    with (
        tempfile.TemporaryFile() as temp,
        path.with_suffix(".log").open("xb") as log,
        path.open("x") as rows,
    ):
        temp.write((key + "\n").encode())
        temp.seek(0)
        cmd = [
            f"build/{mode}/g9-server",
            MODEL,
            "--host",
            "127.0.0.1",
            "--port",
            "18985",
            "--ctx",
            "114688",
            "--kv",
            "f16",
            "--slots",
            "1",
            "--batch-max",
            "1",
            "--mtp",
            "2",
            "--mtp-file",
            "none",
            "--api-key-file",
            f"/proc/self/fd/{temp.fileno()}",
        ]
        proc = subprocess.Popen(
            cmd, env=env, stdout=log, stderr=log, pass_fds=(temp.fileno(),)
        )
        try:
            for _ in range(400):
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
            order = ["rank", "sensor", "load", "new"]
            for i in range(3):
                for task in order:
                    prompt = (ROOT / (task + ".prompt")).read_text()
                    start = time.monotonic()
                    result = complete(
                        URL + "/v1",
                        "qwen4",
                        [dict(role="user", content=prompt)],
                        1024,
                        api_key=key,
                        session_headers={"X-Ruby-Session": secrets.token_hex(32)},
                        extra={
                            "temperature": 0,
                            "seed": 42,
                            "chat_template_kwargs": {"enable_thinking": False},
                        },
                    )
                    rec = dict(
                        task=task,
                        round=i,
                        variant=mode,
                        wall=time.monotonic() - start,
                        request=hashlib.sha256(prompt.encode()).hexdigest(),
                        output=response_digest(result),
                        tokens=result["usage"]["completion_tokens"],
                        finish=result["finish_reason"],
                        timings=result["timings"],
                    )
                    print(json.dumps(rec), file=rows, flush=True)
                    print(
                        task,
                        mode,
                        round(rec["wall"], 3),
                        rec["tokens"],
                        rec["finish"],
                        rec["output"][:10],
                        flush=True,
                    )
                order.reverse()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
