"""Generate pinned Ruby session replay profiles from the Phase 2 reference."""

import argparse
from pathlib import Path

from ..run import encode
from .campaign import candidates


def reference(spec, slots, context, budget):
    profiles, _ = candidates(spec, ["reference"], context)
    profile = profiles["reference"]
    if slots not in (1, 2) or not 0 <= budget <= 4096:
        raise ValueError("Check slot and RAM limits")
    original, _ = candidates(spec, ["reference"])
    if not 0 < profile["context"] <= original["reference"]["context"]:
        raise ValueError("Do not exceed the validated single-slot context")
    profile.update(slots=slots, ruby_sessions=True, checkpoint_mb=budget)
    return profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--slots", type=int, required=True)
    parser.add_argument("--context", type=int)
    parser.add_argument("--checkpoint-mb", type=int, default=4096)
    parser.add_argument("--gl-slot-keep", type=int)
    args = parser.parse_args()
    profile = reference(args.spec, args.slots, args.context, args.checkpoint_mb)
    if args.gl_slot_keep is not None:
        if profile["model"] != "glimmer" or not 0 <= args.gl_slot_keep <= 100:
            parser.error(
                "--gl-slot-keep requires Glimmer and a percentage from 0 to 100"
            )
        profile["gl_slot_keep"] = args.gl_slot_keep
    with args.out.open("x") as stream:
        print(encode(profile), file=stream)


if __name__ == "__main__":
    main()
