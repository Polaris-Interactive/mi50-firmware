"""Private Qwen4 single-slot adapter. Keep Ruby's normal verifier."""

import hashlib
import shlex
import subprocess
import sys
from pathlib import Path

root, build = [Path(x).resolve() for x in sys.argv[1:]]
src = root / "tools/g9-server.cpp"
if (
    hashlib.sha256(src.read_bytes()).hexdigest()
    != "a77fe2bf15062d47c04936fe9cef65b29c66167ec54fe5cfe057376982ff91e2"
):
    raise ValueError("Unexpected server source")
text = src.read_text()


def edit(a, b):
    global text
    if text.count(a) != 1:
        raise ValueError(a)
    text = text.replace(a, b)


edit('#include "spec_ctl.h"', '#include "prompt_copy.hpp"')
edit("struct Job {", "struct Job {\n    std::unique_ptr<PromptCopy> prompt_copy;")
edit(
    "        j->T = T; j->r = r;\n        static const bool lk_on",
    """        j->T = T; j->r = r;
        if (getenv("MI50_COPY") && std::string(getenv("MI50_COPY")) == "1" &&
            mc_.qwen.qwen4 && S_.size() == 1 && mtp_d_ > 0 && r.imgs.empty() &&
            !r.grammar && r.sp.temp <= 0.f && !r.sp.penalties() && T.size() <= 8192) {
            j->prompt_copy = std::make_unique<PromptCopy>();
            j->prompt_copy->source.extend(T);
            j->prompt_copy->bridge = true;
        }
        static const bool lk_on""",
)
edit(
    "        if (can_skip && ((lk_run_on && S.lk_run) || skip_mtp_on)) {",
    """        auto *copy = lk_on && S.mode == 1 ? j.prompt_copy.get() : nullptr;
        if (copy && S.pt.size() + NM + 1 <= (size_t) HBC && m.rows_to_flush() > NM + 1) {
            auto h = S.cur;
            h.push_back(S.y);
            int offered = copy->offer(h, std::min(NM-1, n_ctx_-m.n_past()-2), nd.data());
            if (offered > 0) {
                if (!copy->cycles) fprintf(stderr, "MI50 verified copy active\\n");
                own(S);
                std::copy_n(nd.begin(), offered, d.begin());
                in[0] = S.y;
                std::copy_n(d.begin(), offered, in.begin()+1);
                const long accepted_before = out.accepted;
                m.forward_n(in.data(), offered + 1);
                S.keep_pairs = true;
                struct Release { bool &flag; ~Release() { flag=false; } } release{S.keep_pairs};
                settle(s, d, offered, -1, offered, -1);
                copy->observe(offered, int(out.accepted-accepted_before), S.y);
                return;
            }
        }
        if (can_skip && ((lk_run_on && S.lk_run) || skip_mtp_on)) {""",
)
out = build / "qcopy"
out.mkdir(exist_ok=True)
(out / "main.cpp").write_text(text)
flags = build / "CMakeFiles/g9-server.dir"
args = []
for line in (flags / "flags.make").read_text().splitlines():
    if line.startswith("CXX_"):
        args += shlex.split(line.split("=", 1)[1])
subprocess.run(
    [
        "c++",
        *args,
        "-I" + str(root / "tools"),
        "-I" + str(Path(__file__).resolve().parent),
        "-c",
        "qcopy/main.cpp",
        "-o",
        "qcopy/main.o",
    ],
    cwd=build,
    check=True,
)
link = shlex.split((flags / "link.txt").read_text())
link = [
    a.replace("CMakeFiles/g9-server.dir/tools/g9-server.cpp.o", "qcopy/main.o")
    .replace("bin/g9-server", "qcopy/g9-server")
    .replace("CMakeFiles/g9-server.dir/link.d", "qcopy/link.d")
    for a in link
]
subprocess.run(link, cwd=build, check=True)
