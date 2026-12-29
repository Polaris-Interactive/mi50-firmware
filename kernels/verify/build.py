"""Build separate NT8/16 binaries from existing g9-gen CMake artifacts."""

import hashlib
import pathlib
import shlex
import subprocess
import sys

from patch_gl_w4 import patch

root, build = (pathlib.Path(x).resolve() for x in sys.argv[1:3])
original = root / "src/models/muse-glimmer/gl_w4.hip"
if (
    hashlib.sha256(original.read_bytes()).hexdigest()
    != "d56d11501dfb444ce200944b7a4ae4537c7a39543ee4c890141b82dcd15fa57f"
):
    raise ValueError("Unexpected upstream HIP kernel")
flags = build / "CMakeFiles/g9core.dir/flags.make"
args = []
for line in flags.read_text().splitlines():
    if line.startswith("HIP_"):
        args += shlex.split(line.split("=", 1)[1])
for mode in sys.argv[3:]:
    if mode not in ("pair", "reduce", "both", "wide"):
        raise ValueError("Invalid variant")
    out = build / mode
    out.mkdir(exist_ok=True)
    (out / "kernel.hip").write_text(patch(original.read_text(), mode))
    subprocess.run(
        [
            "clang++",
            *args,
            "-I" + str(original.parent),
            "-ffp-contract=off",
            "-c",
            "kernel.hip",
            "-o",
            "kernel.o",
        ],
        cwd=out,
        check=True,
    )
    for target in ("g9-gen", "g9-server"):
        flags = build / f"CMakeFiles/{target}.dir"
        link = shlex.split((flags / "link.txt").read_text())
        link = [
            a.replace("bin/" + target, mode + "/" + target).replace(
                f"CMakeFiles/{target}.dir/link.d", mode + "/" + target + ".d"
            )
            for a in link
        ]
        link.insert(link.index("libg9core.a"), mode + "/kernel.o")
        subprocess.run(link, cwd=build, check=True)
