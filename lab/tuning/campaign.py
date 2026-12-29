"""Plan or execute a sequence of pinned, isolated Ruby measurements."""

import argparse
import json
import re
import time
from pathlib import Path

from .. import run
from ..managed import build


def candidates(path, names, context=None):
    spec = json.loads(path.read_text())
    base = json.loads((path.parent / spec["profile"]).read_text())
    if not names or names[0] != "reference" or len(set(names)) != len(names):
        raise ValueError("Start with reference and use distinct candidate names")
    profiles = {}
    for name in names:
        if not re.fullmatch(r"[a-z0-9_-]+", name):
            raise ValueError("Invalid candidate name")
        if name not in spec["candidates"]:
            raise ValueError(f"No candidate {name!r} in {path}")
        change = spec["candidates"][name]
        if change.keys() - {
            "draft_file",
            "draft_depth",
            "slots",
            "batch_max",
            "kv",
        } or (name == "reference" and change):
            raise ValueError("Unexpected override")
        profile = dict(base, kv="f16", revision=spec["revision"])
        profile["engine_tables"] = spec.get("engine_tables", {})
        profile.update(change)
        if context is not None:
            profile["context"] = context
        if profile["slots"] > 1 and profile["context"] > 16384:
            raise ValueError("Use a smaller per-slot context for the multi-slot sweep")
        files = ["g9-server", *profile["weights"]]
        if profile["draft_depth"] and profile.get("draft_file"):
            files.append(profile["draft_file"])
        profile["sha256"] = [spec["sha256"][Path(p).name] for p in files]
        profiles[name] = profile
    return profiles, spec["tokens_per_line"]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("names", nargs="+")
    p.add_argument("--card", type=int, required=True)
    p.add_argument("--context", type=int)
    p.add_argument("--clients", type=int, default=1)
    p.add_argument("--repeat", type=int, default=5)
    p.add_argument("--depths", type=int, nargs="+", default=[0, 8192])
    p.add_argument("--tasks", nargs="+", default=["edit", "code", "tool", "repo"])
    p.add_argument("--execute", action="store_true")
    args = p.parse_args(argv)
    profiles, tpl = candidates(args.spec, args.names, args.context)
    queue = []
    for name, profile in profiles.items():
        trial = run.parse(
            [
                str(args.out / name),
                "--profile",
                str(args.out / (name + ".json")),
                "--card",
                str(args.card),
                "--engine",
                "ruby",
                "--model",
                profile["model"],
                "--quant",
                profile["quant"],
                "--tokens-per-line",
                str(tpl),
                "--clients",
                str(args.clients),
                "--tasks",
                *args.tasks,
                "--depths",
                *map(str, args.depths),
                "--max-tokens",
                "2048",
                "--repeat",
                str(args.repeat),
                "--followup",
            ]
        )
        _, cmd, env, _ = build(trial, profile)
        print(
            run.encode(
                dict(
                    name=name, command=cmd, env=env, config=vars(trial), profile=profile
                )
            ),
            flush=True,
        )
        queue.append((trial, profile))
    if args.execute:
        args.out.mkdir(parents=True, exist_ok=False)
        failed = False
        for index, (trial, profile) in enumerate(queue):
            if index:
                time.sleep(5)
            run.save(trial.profile, profile)
            failed |= bool(run.execute(trial))
        return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
