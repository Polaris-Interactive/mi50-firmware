"""Instrument a private generator copy, keeping the prior phase build immutable."""

import hashlib
import pathlib
import shlex
import subprocess
import sys

root = pathlib.Path(sys.argv[1]).resolve()
build = pathlib.Path(sys.argv[2]).resolve()
here = pathlib.Path(__file__).resolve().parent
src = (root / "tools/g9-gen.cpp").read_bytes()
if (
    hashlib.sha256(src).hexdigest()
    != "f324d903ba9377d5b84986fa5dac66fb3425e5f3883a26feb4e95921062118ec"
):
    raise ValueError("Expected the phase 4 instrumented source")
text = src.decode()
start = text.index("        Sampler smp(sp, V);")
end = text.index("    } catch", start)
loop = text[start:end]
loop = loop.replace(
    "dft->draft(dctx, pend, m.n_past(), dd, nullptr, room)",
    "dft->draft(dctx, pend, m.n_past(), dd, confidence, std::min(room, cap))",
)
loop = loop.replace(
    "int32_t dd[dfl2::P];", "int32_t dd[dfl2::P]; float confidence[dfl2::P]{};"
)
loop = loop.replace(
    "std::copy(dd, dd + nd",
    """if (policy == 1) nd = choose(confidence, nd);
                    std::copy(dd, dd + nd""",
)
loop = loop.replace(
    'printf("%s", tx.piece(pend).c_str());', "response.push_back(pend);"
)
loop = loop.replace(
    'printf("%s", tx.piece(in[1 + j]).c_str());', "response.push_back(in[1+j]);"
)
loop = loop.replace('if (!chat && !pfile) printf("%s", prompt.c_str());', "")
prefix = """
        if (!dft || chat || sp.temp != 0) return 4;
        int policy, cap;
        std::string file;
        while (std::cin >> policy >> cap >> file) {
            std::ifstream input(file);
            if (!input || cap < 1 || cap > 15) return 5;
            std::string raw((std::istreambuf_iterator<char>(input)), {});
            auto toks = tx.tokenize(raw, true, true);
            if (toks.empty() || (int)toks.size()+n_gen+Glimmer::NMAX > m.n_ctx()) return 6;
            m.reset(); dctx.reset(); defer_tap=false;
            std::vector<int32_t> response;
"""
suffix = """
        if (response.size() != (size_t)n) return 7;
        std::cout << file << " " << policy << " " << cap << " " << toks.size() << " " << n << " " << tp << " " << tg << " " << cycles << " " << drafted << " " << accepted;
        for (auto id : response) std::cout << " " << id;
        std::cout << std::endl;
        }
"""
text = '#include "policy.hpp"\n' + text[:start] + prefix + loop + suffix + text[end:]
out = build / "impact"
out.mkdir(exist_ok=True)
(out / "main.cpp").write_text(text)
flags = build / "CMakeFiles/g9-gen.dir"
args = []
for line in (flags / "flags.make").read_text().splitlines():
    if line.startswith("CXX_"):
        args += shlex.split(line.split("=", 1)[1])
subprocess.run(
    [
        "c++",
        *args,
        "-I" + str(root / "tools"),
        "-I" + str(here),
        "-c",
        "impact/main.cpp",
        "-o",
        "impact/main.o",
    ],
    cwd=build,
    check=True,
)
link = shlex.split((flags / "link.txt").read_text())
link = [
    a.replace("CMakeFiles/g9-gen.dir/tools/g9-gen.cpp.o", "impact/main.o")
    .replace("bin/g9-gen", "impact/run")
    .replace("CMakeFiles/g9-gen.dir/link.d", "impact/link.d")
    for a in link
]
subprocess.run(link, cwd=build, check=True)

for mode in sys.argv[3:]:
    if mode not in ("wide", "both"):
        raise ValueError(mode)
    args = [
        a.replace("impact/run", mode + "/impact").replace(
            "impact/link.d", mode + "/impact.d"
        )
        for a in link
    ]
    args.insert(args.index("libg9core.a"), mode + "/kernel.o")
    subprocess.run(args, cwd=build, check=True)
