"""Build a second server alongside the unmodified Ruby reference."""

import hashlib
import pathlib
import shlex
import subprocess
import sys


def patch(text):
    anchor = "            if (arch_[0] && !S.scope && L < S.cur.size())"
    if text.count(anchor) != 1:
        raise ValueError("Missing Glimmer rewind site")
    # Budget the DFlash computation before running the head. Leave Ruby's
    # adaptive verification, sampling and commit logic unchanged.
    text = text.replace(
        "            long n_lk = 0, n_dfl = 0, n_plain = 0, acc_lk",
        """
            static const bool budget = getenv("MI50_DRAFT_BUDGET") &&
                                       std::string(getenv("MI50_DRAFT_BUDGET")) == "1";
            int horizon = 7, short_run = 0;
            long n_lk = 0, n_dfl = 0, n_plain = 0, acc_lk""",
        1,
    )
    site = "dft_->draft(S.dctx, pend, m.n_past(), d, conf, room)"
    learn = "if (nd_all > 0) {"
    if text.count(site) != 1 or "int horizon = 7" not in text or learn not in text:
        raise ValueError("Missing Glimmer draft site")
    text = text.replace(
        site,
        "dft_->draft(S.dctx, pend, m.n_past(), d, conf, budget && adapt && greedy ? std::min(room, horizon) : room)",
    )
    text = text.replace(
        learn,
        learn
        + """
                        if (budget && greedy) {
                            if (a >= horizon - 1) {
                                horizon = 15;
                                short_run = 0;
                            } else if (a <= 4) {
                                if (++short_run >= 2) horizon = 7;
                            } else short_run = 0;
                        }""",
        1,
    )
    return text.replace(
        anchor,
        """
            // Revisions can match the suffix that a prompt edit is about to evict.
            // Use this only as a source of speculative tokens. Ruby still verifies
            // each token. Reuse an existing lookup vector scoped to this request.
            static const bool revise = getenv("MI50_REVISE") &&
                                       std::string(getenv("MI50_REVISE")) == "1";
            if (revise && lk_on && spec_mode >= 1 && r.scope && S.scope == r.scope &&
                req.empty() && S.cur_imgs.empty() && L > 0 && L < S.cur.size() &&
                m.n_past() == (int) S.cur.size()) {
                const size_t last = S.cur.size();
                const size_t start = std::max(L, last - std::min(last, size_t(8192)));
                if (last - start >= 8) {
                    if (!alt.empty()) alt.push_back(-1);
                    alt.insert(alt.end(), S.cur.begin() + start, S.cur.end());
                    fprintf(stderr, "MI50 revision draft available\\n");
                }
            }
"""
        + anchor,
    )


def main(root, build):
    source = root / "tools/g9-server-glimmer.inc"
    if (
        hashlib.sha256(source.read_bytes()).hexdigest()
        != "1b6aa6b74e8ba72308afb7517f5810759d848d8e0d273946c2bf0f0c0ca274eb"
    ):
        raise ValueError("Expected Ruby 26383db2")
    out = build / "adaptive"
    out.mkdir(exist_ok=True)
    (out / source.name).write_text(patch(source.read_text()))
    (out / "main.cpp").write_bytes((root / "tools/g9-server.cpp").read_bytes())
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
            "-c",
            "adaptive/main.cpp",
            "-o",
            "adaptive/main.o",
        ],
        cwd=build,
        check=True,
    )
    link = shlex.split((flags / "link.txt").read_text())
    link = [
        a.replace("CMakeFiles/g9-server.dir/tools/g9-server.cpp.o", "adaptive/main.o")
        .replace("bin/g9-server", "adaptive/g9-server")
        .replace("CMakeFiles/g9-server.dir/link.d", "adaptive/link.d")
        for a in link
    ]
    subprocess.run(link, cwd=build, check=True)


if __name__ == "__main__":
    main(*(pathlib.Path(x).resolve() for x in sys.argv[1:]))
