"""Run Lodestar's opt-in Go isolation test against a private managed Ruby process."""

import argparse
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from . import session, telemetry
from .run import save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--card", required=True, type=int)
    args = parser.parse_args()
    managed = session.parse(
        [str(args.out), "--profile", str(args.profile), "--card", str(args.card)]
    )
    if not managed.ruby_sessions:
        parser.error("Use a scoped Ruby session profile")
    binary = args.binary.resolve(strict=True)
    args.out.mkdir(parents=True, exist_ok=False)
    info = dict(gpu=telemetry.device_info(args.card), launches=[], status="failed")
    try:
        with (
            session.server(managed, info, 0, "isolation") as key,
            TemporaryDirectory() as directory,
        ):
            keyfile = Path(directory) / "coder.key"
            keyfile.touch(mode=0o600, exist_ok=False)
            keyfile.write_text(key)
            with (args.out / "isolation.log").open("x") as log:
                subprocess.run(
                    [
                        str(binary),
                        "-test.run=^TestRubyLiveIsolation$",
                        "-test.v",
                        "-test.timeout=3m",
                    ],
                    env={
                        **os.environ,
                        "LODESTAR_TEST_RUBY_DIR": directory,
                        "LODESTAR_TEST_RUBY_PORT": str(18976 + args.card),
                    },
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=True,
                    timeout=200,
                )
            if (
                "--- PASS: TestRubyLiveIsolation"
                not in (args.out / "isolation.log").read_text()
            ):
                raise RuntimeError(
                    "The test binary skipped or lacked the isolation test"
                )
        info["status"] = "complete"
    finally:
        save(args.out / "manifest.json", info)


if __name__ == "__main__":
    main()
