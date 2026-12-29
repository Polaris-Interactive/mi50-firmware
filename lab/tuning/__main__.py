"""Audit a campaign. Save qualified lab profiles only, never deploy them."""

import argparse
import hashlib
import json
from pathlib import Path

from .rank import rank


def record(root, name):
    manifest = json.loads((root / name / "manifest.json").read_text())
    profile = manifest["profile"]
    hashes = [a["sha256"] for a in manifest["artifacts"]]
    if hashes != profile.get("sha256"):
        raise ValueError("Unpinned artifacts")
    # Full shard hashes cover tensor shapes, types and data, including mixed quants.
    config = manifest["config"]
    scope = dict(
        gpu=manifest["gpu"],
        kernel=manifest["kernel"],
        sources=manifest["sources"],
        revision=profile["revision"],
        engine_tables=profile["engine_tables"],
        artifacts=hashes,
        context=profile["context"],
        workload={
            k: config[k]
            for k in (
                "engine",
                "model",
                "quant",
                "tasks",
                "depths",
                "clients",
                "max_tokens",
                "tokens_per_line",
                "seed",
                "repeat",
                "followup",
                "no_warmup",
            )
        },
    )
    key = hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    return dict(key=key, scope=scope, profile=profile)


def audit(root, baseline="reference", registry=None):
    report = rank(root, baseline)
    winner = report["winner"]
    if winner:
        entry = record(root, winner)
        record(root, baseline)
        report["key"] = entry["key"]
        if registry:
            registry.mkdir(parents=True, exist_ok=True)
            with (registry / (entry["key"] + ".json")).open("x") as out:
                json.dump(dict(**entry, evidence=report), out, indent=2, sort_keys=True)
                out.write("\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--baseline", default="reference")
    parser.add_argument("--registry", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            audit(args.root, args.baseline, args.registry), allow_nan=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
