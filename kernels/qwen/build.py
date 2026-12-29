"""Rebuild only the g9-gen translation unit against the pinned Phase 4 archives."""

import shlex
import subprocess
from pathlib import Path

build = Path("../phase4/build").resolve()
src = build.parent / "ruby-gfx906-26383db2e10ad52fbdb732b16a3baf499e434023"
target = build / "CMakeFiles/g9-gen.dir"
code = (src / "tools/g9-gen.cpp").read_text()


def inject(old, new):
    global code
    assert code.count(old) == 1, old
    code = code.replace(old, new)


start = code.index("    if (mtp_d > 0) {   // greedy MTP:")
before, code = code[:start], code[start:]
inject(
    "        const hipStream_t st = m.stream();",
    Path("batch.inc").read_text() + "        const hipStream_t st = m.stream();",
)
inject(
    "        return 0;\n    }\n    auto t0 = clk::now();",
    """            if (!batch_test) break;
        }
        return 0;
    }
    auto t0 = clk::now();""",
)
inject(
    "        auto emit = [&](int32_t t) {",
    """
        std::vector<int32_t> emitted;
        long byte_start = ftell(stdout);
        auto emit = [&](int32_t t) {
            if (!tx.is_eog(t) && n_out < n_gen) emitted.push_back(t);""",
)
inject("nd.data(), NL);", 'nd.data(), mode == "wide" ? NM - 1 : NL);')
inject(
    "        SuffixIndex sfx;",
    """
        const char *policy = getenv("IMPACT_COPY");
        const bool fast = mc.qwen.qwen4 && policy && atoi(policy) > 0 && !sfx_on;
        PromptCopy copy;
        if (fast) {
            copy.source.extend(toks);
            copy.bridge = atoi(policy) == 2;
        }
        SuffixIndex sfx;""",
)
inject(
    "if (ctl.ngk > 0 || sfx_on) { hs.assign",
    "if (fast || ctl.ngk > 0 || sfx_on) { hs.assign",
)
inject("if (ctl.ngk > 0 || sfx_on) { for", "if (fast || ctl.ngk > 0 || sfx_on) { for")
inject(
    "            int ng = ctl.lookup(",
    """
            const int copied = fast ? copy.offer(hs, std::min(NM-1, n_ctx-m.n_past()-1), nd.data()) : 0;
            int ng = copied ? copied : ctl.lookup(""",
)
inject(
    "const bool d0 = ng == 0 || ctl.mtp_first();",
    "const bool d0 = !copied && (ng == 0 || ctl.mtp_first());",
)
inject(
    "            ng = ctl.take(ng, nd.data(), md0);",
    "            if (!copied) ng = ctl.take(ng, nd.data(), md0);",
)
inject(
    "            ctl.seen(md0, md0 >= 0 && md0 == ys[0], took_sfx ? 0 : ng, a);",
    """
            if (fast) copy.observe(copied, a, ys[a]);
            ctl.seen(md0, md0 >= 0 && md0 == ys[0], took_sfx || copied ? 0 : ng, a);""",
)
inject(
    '        fprintf(stderr, "mtp depth %d:',
    r"""
        fprintf(stderr, "bytes %ld\n", ftell(stdout) - byte_start);
        fprintf(stderr, "impact copies=%d proposed=%d kept=%d prefill=%.6f decode=%.6f\nids:", copy.cycles, copy.proposed, copy.kept, tp, tg);
        for (auto id : emitted) fprintf(stderr, " %d", id);
        fprintf(stderr, "\n");
        fprintf(stderr, "mtp depth %d:""",
)
Path("impact.cpp").write_text(
    "#include <iostream>\n"
    + before.replace('#include "spec_ctl.h"', '#include "prompt_copy.hpp"')
    + code
)
flags = ["-iquote", str(src / "tools")]
for line in (target / "flags.make").read_text().splitlines():
    if line.startswith("CXX_"):
        flags.extend(shlex.split(line.split(" = ", 1)[1]))
subprocess.run(["c++", *flags, "-c", "impact.cpp", "-o", "impact.o"], check=True)
link = shlex.split((target / "link.txt").read_text())
for i, arg in enumerate(link):
    if arg.endswith(".cpp.o"):
        link[i] = "impact.o"
    elif arg == "bin/g9-gen":
        link[i] = "impact"
    elif arg.endswith(".a"):
        link[i] = str(build / arg)
    elif arg.startswith("--dependency-file="):
        link[i] = "--dependency-file=link.d"
subprocess.run(link, check=True)
