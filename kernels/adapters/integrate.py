"""Generate an isolated instrumented Ruby source tree from the pinned archive."""

import argparse
import hashlib
import tarfile
from pathlib import Path

SHA256 = "823da77fb9f83bd72dbcfa84c208815c2a8787687697de2819ee99d1f00a6e4b"
COMMIT = "26383db2e10ad52fbdb732b16a3baf499e434023"


def integrate(archive, dest):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Unexpected Ruby source archive")
    dest.mkdir(parents=True, exist_ok=False)
    with tarfile.open(archive) as source:
        source.extractall(dest, filter="data")
    root = dest / ("ruby-gfx906-" + COMMIT)
    for model in ("glimmer", "dflash2"):
        path = root / "src/models/muse-glimmer" / (model + ".hip")
        text = path.read_text().replace("gl_w4_mv(", "mi50::experiment_mv(")
        path.write_text('#include "adapters/experiment.hpp"\n' + text)
    # Capture raw logits on an inherited descriptor only for the test fixture.
    tool = root / "tools/g9-gen.cpp"
    text = tool.read_text()
    anchor = "dl.push_back(row);"
    if text.count(anchor) != 1:
        raise ValueError("Unexpected check-n implementation")
    tool.write_text(
        text.replace(
            anchor,
            anchor
            + """
                if (std::getenv("MI50_TEST_DUMP")) {
                    static FILE *audit = fdopen(3, "wb");
                    if (!audit || fwrite(row.data(), sizeof(float), row.size(), audit) != row.size()
                        || fflush(audit)) return 3;
                }""",
        )
    )
    with (root / "CMakeLists.txt").open("a") as f:
        f.write("""
target_sources(g9core PRIVATE "${MI50_SOURCE}/q4.hip")
set_property(SOURCE src/models/muse-glimmer/glimmer.hip
             src/models/muse-glimmer/dflash2.hip APPEND PROPERTY INCLUDE_DIRECTORIES "${MI50_SOURCE}")
set_source_files_properties("${MI50_SOURCE}/q4.hip" PROPERTIES COMPILE_OPTIONS -ffp-contract=off)
""")
    print(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    integrate(args.archive, args.dest)
