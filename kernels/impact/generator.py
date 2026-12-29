"""Run both generator paths with GPU-resident models and exact token comparison."""

import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent
TASKS = ("web", "code", "prose", "rust", "sql", "forest")


def parse(line):
    (
        file,
        policy,
        cap,
        prompt,
        count,
        prefill,
        decode,
        cycles,
        drafts,
        accepted,
        *tokens,
    ) = line.split()
    if not tokens or len(tokens) != int(count):
        raise ValueError("Missing or incomplete token IDs")
    ids = struct.pack("<" + "i" * len(tokens), *map(int, tokens))
    return dict(
        task=Path(file).stem,
        policy=int(policy),
        cap=int(cap),
        prompt=int(prompt),
        tokens=int(count),
        prefill=float(prefill),
        decode=float(decode),
        cycles=int(cycles),
        drafts=int(drafts),
        accepted=int(accepted),
        ids=hashlib.sha256(ids).hexdigest(),
    )


def run(card, output, mode):
    if mode not in ("wide", "both") or card not in ("0", "1"):
        raise ValueError("unsupported experiment")
    device = Path("/sys/class/drm") / ("card" + card) / "device"
    env = dict(os.environ, ROCR_VISIBLE_DEVICES=card, ROCBLAS_USE_HIPBLASLT="0")
    target = next(Path("..").glob("Muse-Glimmer*.gguf"))
    draft = next(Path("..").glob("dflash-Muse*.gguf"))
    reference = {}
    with Path(output).open("x") as f:
        for iteration, custom in enumerate([False, True, True, False]):
            for _ in range(20):
                if (
                    int((device / "mem_info_vram_used").read_text()) < 100000000
                    and int((device / "gpu_busy_percent").read_text()) == 0
                ):
                    break
                time.sleep(1)
            else:
                raise RuntimeError("MI50 occupied")
            exe = f"build/{mode}/impact" if custom else "build/impact/run"
            args = [
                exe,
                str(target),
                "--ctx",
                "8192",
                "-n",
                "256",
                "--temp",
                "0",
                "-p",
                "Impact lab",
                "--dflash-file",
                str(draft),
                "--dflash-n-max",
                "15",
            ]
            policy = "1 7" if custom else "0 15"
            tasks = TASKS if iteration < 2 else TASKS[::-1]
            batch = "".join(f"{policy} {ROOT / (task + '.txt')}\n" for task in tasks)
            result = subprocess.run(
                args,
                input=batch,
                capture_output=True,
                env=env,
                text=True,
                timeout=160,
                check=False,
            )
            lines = result.stdout.splitlines()
            if result.returncode or len(lines) != len(tasks):
                raise RuntimeError(result.stderr[-800:])
            for name, line in zip(tasks, lines, strict=True):
                rec = parse(line)
                if rec["task"] != name or rec["ids"] != reference.setdefault(
                    name, rec["ids"]
                ):
                    raise ValueError(f"Exact output mismatch in {name}")
                rec.update(iteration=iteration, engine=mode if custom else "stock")
                print(json.dumps(rec), file=f, flush=True)
                print(
                    iteration, name, round(rec["tokens"] / rec["decode"], 2), flush=True
                )


if __name__ == "__main__":
    run(*sys.argv[1:])
