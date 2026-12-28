import os
import subprocess as sp
import sys
import threading
import time
import urllib.request as u
from pathlib import Path

if len(sys.argv) < 8:
    sys.exit("Usage: trial.py LABEL ENGINE MODEL DRAFT_DEPTH CTX SLOTS TEST...")
name, *params = sys.argv[1:7]
if params[0] not in ("ruby", "mix") or params[1] not in ("q", "g"):
    sys.exit("Choose ruby or mix and q or g")
if any(
    Path(name + suffix).exists() for suffix in (".log", ".jsonl", ".tsv", ".checks")
):
    sys.exit("Choose a fresh trial label to preserve previous results")
depths = sys.argv[7:]
os.environ["BENCH_MODEL"] = params[1]
os.environ["DRAFT_DEPTH"] = params[2]
card = int(os.environ.get("CARD", 0))
if card not in (0, 1):
    sys.exit("Choose MI50 card 0 or 1")
port = str(18976 + card)
gpu = Path(f"/sys/class/drm/card{card}/device")
hw = next((gpu / "hwmon").glob("hwmon*"))


def temp():
    return int((hw / "temp2_input").read_text()) / 1000


for _ in range(20):
    if int((gpu / "mem_info_vram_used").read_text()) < 2**30:
        break
    time.sleep(1)
else:
    sys.exit("GPU still occupied")
deadline = time.monotonic() + 1200
with open(name + ".log", "w") as log, open(name + ".jsonl", "w") as results:
    server = sp.Popen(["bash", "launch.sh", *params], stdout=log, stderr=log)

    def watch():
        with open(name + ".tsv", "w") as f:
            while server.poll() is None:
                t = temp()
                print(
                    time.time(),
                    t,
                    (gpu / "mem_info_vram_used").read_text().strip(),
                    file=f,
                    flush=True,
                )
                if t >= 95 or time.monotonic() > deadline:
                    print("stopping", name, t, flush=True)
                    server.terminate()
                    return
                time.sleep(1)

    threading.Thread(target=watch, daemon=True).start()
    try:
        for i in range(180):
            if server.poll() is not None:
                sys.exit("launch failed")
            try:
                with u.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=2) as r:
                    print(name, r.read()[:180], flush=True)
                break
            except OSError:
                time.sleep(1)
        else:
            sys.exit("startup timeout")
        checks = [a for a in depths if a in ("cache", "tool")]
        sp.run(
            [
                "python3",
                "bench.py",
                name,
                port,
                *[a for a in depths if a not in checks],
            ],
            stdout=results,
            check=True,
        )
        if checks:
            with open(name + ".checks", "w") as f:
                sp.run(["python3", "checks.py", *checks], stdout=f, check=True)
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(15)
            except sp.TimeoutExpired:
                server.kill()
                server.wait()
