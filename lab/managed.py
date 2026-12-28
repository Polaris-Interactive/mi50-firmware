"""Start an isolated server on one idle MI50. Never attach to a live deployment."""

import hashlib
import json
import os
import signal
import socket
import subprocess
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit


def build(args, profile):
    files = [Path(p) for p in profile["weights"]]
    if not files or args.quant != profile["quant"] or args.model != profile["model"]:
        raise ValueError("Check profile model ID, quantization and weights")
    slots = profile["slots"]
    ctx = profile["context"]
    spec = profile["draft_depth"]
    if (
        min(ctx, slots) < 1
        or spec < 0
        or max(args.depths) + args.max_tokens + 512 > ctx
    ):
        raise ValueError("Insufficient per-slot context or invalid slot/draft settings")
    port = 18976 + args.card
    common = ["--host", "127.0.0.1", "--port", str(port)]
    env = {"ROCR_VISIBLE_DEVICES": str(args.card), "ROCBLAS_USE_HIPBLASLT": "0"}
    method = profile.get("draft_method")
    draft = profile.get("draft_file")
    if spec and method == "dflash2":
        files.append(Path(draft))
    elif spec and method != "mtp":
        raise ValueError("Unknown draft method")
    if args.engine == "ruby":
        root = Path("ruby")
        cmd = [
            "ruby/usr/local/bin/g9-server",
            str(files[0]),
            *common,
            "--ctx",
            str(ctx),
            "--slots",
            str(slots),
        ]
        if method == "dflash2":
            if spec:
                cmd += ["--dflash-file", draft, "--dflash-n-max", str(spec)]
            else:
                env["G9_GL_SPEC"] = "0"
        else:
            cmd += ["--mtp", str(spec)]
    elif args.engine == "llama.cpp":
        root = Path("mix")
        cmd = [
            "mix/app/llama-server",
            "-m",
            str(files[0]),
            *common,
            "-dev",
            "ROCm0",
            "-ngl",
            "99",
            "-fa",
            "on",
            "-lm",
            "none",
            "--jinja",
            "-np",
            str(slots),
            "-c",
            str(ctx * slots),
            "--alias",
            args.model,
        ]
        if profile.get("cpu_embedding"):
            cmd += ["-ot", "per_layer_token_embd=CPU"]
        if spec:
            if method == "dflash2":
                cmd += ["-md", draft]
            cmd += ["--spec-type", "draft-" + method, "--spec-draft-n-max", str(spec)]
    else:
        raise ValueError("Unknown local engine")
    return root, cmd, env, files


def artifact(path):
    if (
        not path.is_file()
        or path.stat().st_size == 0
        or any(
            Path(str(path) + suffix).exists() for suffix in (".aria2", ".lodestar-part")
        )
    ):
        raise ValueError(f"Missing or incomplete artifact: {path}")
    with path.open("rb") as f:
        if path.suffix == ".gguf" and f.read(4) != b"GGUF":
            raise ValueError(f"Invalid GGUF header: {path}")
        f.seek(0)
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    return dict(path=str(path), bytes=path.stat().st_size, sha256=sha)


def validate_card(gpu):
    if gpu["power_cap_w"] != 150 or "MI50" not in (gpu["product_name"] or ""):
        raise RuntimeError("Expected an MI50 at 150 W")
    device = Path(f"/sys/class/drm/card{gpu['card']}/device")
    if (
        int((device / "mem_info_vram_used").read_text()) >= 2**30
        or int((device / "gpu_busy_percent").read_text()) > 0
    ):
        raise RuntimeError("GPU occupied, refusing to start a second server")
    sensor = Path(gpu["hwmon"]) / "temp2_input"
    if int(sensor.read_text()) >= 95000:
        raise RuntimeError("GPU already hot")
    return sensor


@contextmanager
def launch(args, manifest):
    profile = json.loads(args.profile.read_text())
    root, cmd, env, files = build(args, profile)
    gpu = manifest["gpu"]
    validate_card(gpu)
    (rocm,) = list(root.resolve().glob("opt/rocm/core-*"))
    env["ROCM_PATH"] = str(rocm)
    env["LD_LIBRARY_PATH"] = ":".join(
        str(p)
        for p in (
            root.resolve() / "app",
            rocm / "lib",
            rocm / "lib/llvm/lib",
            rocm / "lib/rocm_sysdeps/lib",
            root.resolve() / "usr/local/lib",
        )
    )
    for f in files:
        if not f.exists():
            raise FileNotFoundError(f)
    manifest.update(
        profile=profile,
        artifacts=[artifact(p) for p in [Path(cmd[0]), *files]],
        command=cmd,
        env_overrides=env,
        queued_clients=max(args.clients) > profile["slots"],
    )
    if args.trace:
        (tracer,) = list(Path("mix").glob("opt/rocm/core-*/bin/rocprofv3"))
        cmd = [
            str(tracer),
            "--kernel-trace",
            "--output-format",
            "csv",
            "-d",
            str(args.out.resolve() / "trace"),
            "--",
            *cmd,
        ]
        manifest["trace_command"] = cmd
    sensor = validate_card(gpu)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", urlsplit(args.base_url).port))
    stop = threading.Event()
    with (args.out / "server.log").open("x") as log:
        proc = subprocess.Popen(
            cmd,
            env={**os.environ, **env},
            stdout=log,
            stderr=log,
            start_new_session=True,
        )

        def terminate(sig):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                pass

        def watch():
            while not stop.wait(0.5):
                if proc.poll() is not None:
                    return
                try:
                    if int(sensor.read_text()) < 95000:
                        continue
                except (ValueError, OSError):
                    pass
                manifest["safety_stop"] = "junction limit or sensor lost"
                terminate(signal.SIGTERM)
                if not stop.wait(5):
                    terminate(signal.SIGKILL)
                return

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            deadline = time.monotonic() + 300
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError("Server startup timed out")
                try:
                    with urllib.request.urlopen(
                        args.base_url + "/models", timeout=2
                    ) as r:
                        if r.status == 200:
                            break
                except OSError:
                    pass
                time.sleep(0.5)
            else:
                raise RuntimeError("Server exited, see server.log")
            yield
            if proc.poll() is not None or manifest.get("safety_stop"):
                raise RuntimeError("Server stopped during trial")
        finally:
            stop.set()
            watcher.join()
            terminate(signal.SIGTERM)
            try:
                proc.wait(12)
            except subprocess.TimeoutExpired:
                terminate(signal.SIGKILL)
                proc.wait()
