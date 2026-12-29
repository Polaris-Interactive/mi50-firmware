"""Link the scoped revision change and a selected multi-column kernel."""

import shlex
import subprocess
import sys
from pathlib import Path

build = Path(sys.argv[1]).resolve()
mode = sys.argv[2]
if mode not in ("wide", "pair", "both"):
    raise ValueError(mode)
source = sys.argv[3] if len(sys.argv) > 3 else "adaptive"
if source not in ("revision", "adaptive"):
    raise ValueError(source)
out = build / (("rev-" if source == "revision" else "adaptive-") + mode)
out.mkdir(exist_ok=True)
args = shlex.split((build / "CMakeFiles/g9-server.dir/link.txt").read_text())
args = [
    a.replace("CMakeFiles/g9-server.dir/tools/g9-server.cpp.o", source + "/main.o")
    .replace("bin/g9-server", str(out / "g9-server"))
    .replace("CMakeFiles/g9-server.dir/link.d", str(out / "link.d"))
    for a in args
]
args.insert(args.index("libg9core.a"), mode + "/kernel.o")
subprocess.run(args, cwd=build, check=True)
