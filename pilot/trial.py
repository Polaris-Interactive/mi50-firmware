"""Run one guarded pilot trial and write fresh files in the caller's directory."""

import os
import subprocess as sp
import sys
import threading
import time
import urllib.request as u
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    if len(sys.argv) < 8:
        sys.exit("Usage: trial.py LABEL ENGINE MODEL DRAFT_DEPTH CTX SLOTS TEST...")
    name, *params = sys.argv[1:7]
    if params[0] not in ("ruby", "mix") or params[1] not in ("q", "g"):
        sys.exit("Choose ruby or mix and q or g")
    suffixes = (".log", ".jsonl", ".tsv", ".checks")
    if any(Path(name + suffix).exists() for suffix in suffixes):
        sys.exit("Choose a fresh trial label to preserve previous results")
    depths = sys.argv[7:]
    os.environ["BENCH_MODEL"] = params[1]
    os.environ["DRAFT_DEPTH"] = params[2]
    card = int(os.environ.get("CARD", 0))
    if card not in (0, 1):
        sys.exit("Choose MI50 card 0 or 1")
    port = str(18976 + card)
    gpu = Path(f"/sys/class/drm/card{card}/device")
    sensors = list((gpu / "hwmon").glob("hwmon*"))
    if len(sensors) != 1:
        sys.exit(f"Expected one hwmon directory for card {card}")
    hw = sensors[0]

    def temp():
        return int((hw / "temp2_input").read_text()) / 1000

    for _ in range(20):
        if int((gpu / "mem_info_vram_used").read_text()) < 2**30:
            break
        time.sleep(1)
    else:
        sys.exit("GPU still occupied")
    deadline = time.monotonic() + 1200
    with (
        open(name + ".log", "x") as log,
        open(name + ".jsonl", "x") as results,
        open(name + ".tsv", "x") as telemetry,
    ):
        server = sp.Popen(
            ["bash", HERE / "launch.sh", *params], stdout=log, stderr=log
        )

        def watch():
            try:
                while server.poll() is None:
                    t = temp()
                    print(
                        time.time(),
                        t,
                        (gpu / "mem_info_vram_used").read_text().strip(),
                        file=telemetry,
                        flush=True,
                    )
                    if t >= 95 or time.monotonic() > deadline:
                        print("stopping", name, t, flush=True)
                        server.terminate()
                        return
                    time.sleep(1)
            except (OSError, ValueError) as error:
                print(f"Telemetry failed: {error}", file=sys.stderr)
                server.terminate()

        monitor = threading.Thread(target=watch)
        try:
            monitor.start()
            for _ in range(180):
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
                    sys.executable,
                    HERE / "bench.py",
                    name,
                    port,
                    *[a for a in depths if a not in checks],
                ],
                stdout=results,
                check=True,
            )
            if checks:
                with open(name + ".checks", "x") as f:
                    sp.run(
                        [sys.executable, HERE / "checks.py", *checks], stdout=f, check=True
                    )
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(15)
                except sp.TimeoutExpired:
                    server.kill()
                    server.wait()
            if monitor.ident is not None:
                monitor.join()


if __name__ == "__main__":
    main()
