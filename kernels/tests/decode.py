"""Private g9-gen ABBA replay. Fail on output or draft acceptance drift."""

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

PROMPT = "Write a Python web server with graceful shutdown and explain each step.\n\n"


def main(card, exe, model, draft=None):
    if card not in ("0", "1"):
        raise ValueError("Select one MI50")
    device = Path("/sys/class/drm") / ("card" + card) / "device"
    if int((device / "mem_info_vram_used").read_text()) >= 100000000 or int(
        (device / "gpu_busy_percent").read_text()
    ):
        raise RuntimeError("Card is occupied")
    args = [exe, model, "--ctx", "2048", "-p", PROMPT, "-n", "256", "--temp", "0"]
    if draft:
        args += ["--dflash-file", draft, "--dflash-n-max", "15"]
    reference = None
    print(
        "custom,tokens,decode_s,tokens_s,passes,drafts,accepted,stdout_sha256",
        flush=True,
    )
    for mode in ("0", "1", "1", "0"):
        env = dict(
            os.environ,
            ROCR_VISIBLE_DEVICES=card,
            MI50_EXPERIMENT=mode,
            ROCBLAS_USE_HIPBLASLT="0",
        )
        proc = subprocess.run(
            args, env=env, capture_output=True, timeout=300, check=False
        )
        log = proc.stderr.decode(errors="replace")
        result = re.search(r"decode (\d+) tokens ([.\d]+) s \(([.\d]+) tok/s\)", log)
        spec = re.search(r"spec: (\d+) passes, (\d+) drafts, (\d+) accepted", log)
        active = "MI50 experimental Q4_K path active" in log
        if (
            proc.returncode
            or not result
            or active != (mode == "1")
            or (draft and not spec)
        ):
            raise RuntimeError(log[-1200:])
        tokens, seconds, rate = result.groups()
        stats = spec.groups() if spec else ("", "", "")
        digest = hashlib.sha256(proc.stdout).hexdigest()
        print(",".join([mode, tokens, seconds, rate, *stats, digest]), flush=True)
        signature = tokens, stats, digest
        if reference is None:
            reference = signature
        if int(tokens) < 2 or signature != reference:
            raise RuntimeError("Generation or speculative acceptance changed")


if __name__ == "__main__":
    main(*sys.argv[1:])
