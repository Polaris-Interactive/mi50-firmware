"""Generate a gfx906 Glimmer NT=8/16 experiment from an unmodified gl_w4.hip.
Read a path or stdin (-). Write stdout or a NEW file with -o.
"""

import argparse
import sys
from pathlib import Path
from textwrap import indent


def once(src, old, new):
    if src.count(old) != 1:
        raise ValueError(f"expected one occurrence of {old[:60]!r}")
    return src.replace(old, new)


def dot_pair():
    # Keep both results early-clobber. Each instruction uses one scalar y word.
    ops = []
    for k in range(8):
        for c in range(2):
            add = f"%{c}" if k else "0"
            ops.append(f"v_dot4_i32_i8 %{c}, %{2 + k}, %{10 + 8 * c + k}, {add}")
    ops.extend(f"v_cvt_f32_i32_e32 %{c}, %{c}" for c in range(2))
    asm = '\\n\\t"\n        "'.join(ops)
    args = ",\n          ".join(
        ", ".join(f'"{constraint}"({var}[{i}])' for i in range(base, base + 8))
        for constraint, var, base in [("v", "w", 0), ("s", "y", 0), ("s", "y", 8)]
    )
    return f'''// GLW4_PAIR: independent integer chains, same per-column order as gl_dot8.
static __device__ __forceinline__ void gl_dot_pair(const uint32_t (&w)[8],
        const gl_u32x16 & y, float & f0, float & f1) {{
    uint32_t a = 0, b = 0;
#ifdef __HIP_DEVICE_COMPILE__
    asm volatile("{asm}"
        : "=&v"(a), "=&v"(b)
        : {args});
#endif
    f0 = __uint_as_float(a);
    f1 = __uint_as_float(b);
}}

'''


PACK = """        // For each b, store all ntl payloads then all ntl scale pairs.
        // Each pair starts at a 64-byte payload / 16-byte scale boundary.
        const bool pair = ntl == 8 || ntl == 16;
        uint32_t * base = yl + (size_t) b * ntl * GW_REC_D4;
        uint32_t * dst = base + t * (pair ? 8 : GW_REC_D4);
        uint32_t * meta = pair ? base + ntl * 8 + t * 2 : dst + 8;"""

PAIR = """                    if constexpr (PAIR) {
#pragma unroll
                        for (int t = 0; t < NT; t += 2) {
                            gl_sync_s(q, n[15]); gl_sync_s(q, nd[3]);
                            const auto y = n;
                            const auto yd = nd;
                            const bool last = t + 2 == NT;
                            const int64_t base = last && sb == 7 ? S * SBR :
                                (int64_t) (sb + last) * NT * Sub::REC;
                            const int col = last ? 0 : t + 2;
                            n = *(const GL_CAS YV *) (q + base + 8 * col);
                            nd = *(const GL_CAS DV *) (q + base + 8 * NT + 2 * col);
                            float f0, f1;
                            gl_dot_pair(wq.w, y, f0, f1);
                            acc[t] = fmaf(__uint_as_float(yd[0]) * dsc, f0, acc[t]);
                            acc[t] = fmaf(__uint_as_float(yd[1]), dm, acc[t]);
                            acc[t+1] = fmaf(__uint_as_float(yd[2]) * dsc, f1, acc[t+1]);
                            acc[t+1] = fmaf(__uint_as_float(yd[3]), dm, acc[t+1]);
                        }
                    } else {
"""

REDUCE = """    } else if constexpr (NT == 8 || NT == 16) {
        // Four independent reducers. Keep the serial v order for each row.
#pragma unroll
        for (int t0 = 0; t0 < NT; t0 += 4) {
#pragma unroll
            for (int c = 0; c < 4; ++c) red[c][wv * 64 + lane] = acc[t0 + c];
            __syncthreads();
            if (wv < 4 && row < N && t0 + wv < A.nt) {
                float sum = 0.0f;
#pragma unroll
                for (int v = 0; v < S; ++v) sum += red[wv][v * 64 + lane];
                out[(t0 + wv) * os + row] = sum;
            }
            if (t0 + 4 < NT) __syncthreads();
        }
"""


def patch(src, mode):
    if "GLW4_PAIR" in src or "Four independent reducers" in src:
        raise ValueError("already patched")
    if mode in ("pair", "both", "wide"):
        src = once(src, "        uint32_t * dst = yl + (size_t) r * GW_REC_D4;", PACK)
        for k in (0, 1):
            src = once(src, f"dst[{8 + k}] =", f"meta[{k}] =")
        src = once(
            src,
            "        } else if (w < GW_REC_D4) dst[w] = 0;",
            """        } else {
            if (w < 8) dst[w] = 0;
            else if (w < 10) meta[w - 8] = 0;
        }""",
        )
        anchor = "// a 32-weight sub-block"
        src = once(src, anchor, dot_pair() + anchor)
        src = once(
            src,
            "    typedef typename Sub::Y YV;",
            """    constexpr bool PAIR = D4 && (NT == 8 || NT == 16);
    using YV = typename std::conditional<PAIR, gl_u32x16, typename Sub::Y>::type;
    using DV = typename std::conditional<PAIR, gl_u32x4, gl_u32x2>::type;""",
        )
        src = once(
            src,
            "gl_u32x2 nd = *(const GL_CAS gl_u32x2 *) (q + Sub::YW);",
            "DV nd = *(const GL_CAS DV *) (q + (PAIR ? 8 * NT : Sub::YW));",
        )
        start = src.index(
            "#pragma unroll\n                    for (int t = 0; t < NT; ++t)"
        )
        end = src.index(
            "                    if constexpr (!TOP_PREF) __builtin_amdgcn_sched_barrier",
            start,
        )
        original = src[start:end]
        src = once(
            src, original, PAIR + indent(original, "    ") + "                    }\n"
        )
    if mode in ("reduce", "both", "wide"):
        src = once(
            src,
            "red[NT == 1 ? 1 : 2]",
            "red[NT == 1 ? 1 : (NT == 8 || NT == 16 ? 4 : 2)]",
        )
        anchor = '    } else {\n        static_assert(NT % 2 == 0, "NT even");'
        src = once(src, anchor, REDUCE + anchor)
    if mode == "wide":
        # NT is padded to even when several columns are requested. Round each
        # record group up to 16 dwords to align its vector loads. This fits
        # Ruby's allocation of 20 dwords per column even when NT is only 2.
        src = once(
            src,
            "const bool pair = ntl == 8 || ntl == 16;",
            "const bool pair = ntl > 1;",
        )
        src = once(
            src,
            "b * ntl * GW_REC_D4;",
            "b * (pair ? (ntl * GW_REC_D4 + 15) / 16 * 16 : GW_REC_D4);",
        )
        src = once(
            src,
            "constexpr bool PAIR = D4 && (NT == 8 || NT == 16);",
            "constexpr bool PAIR = D4 && NT > 1;",
        )
        src = once(
            src,
            "constexpr int64_t SBR = 8 * NT * Sub::REC;",
            "constexpr int64_t pitch = PAIR ? (NT * Sub::REC + 15) / 16 * 16 : NT * Sub::REC;\n        constexpr int64_t SBR = 8 * pitch;",
        )
        src = once(src, "(sb + last) * NT * Sub::REC;", "(sb + last) * pitch;")
        src = src.replace("NT == 8 || NT == 16", "NT % 4 == 0")
    return src


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument(
        "--mode", choices=["pair", "reduce", "both", "wide"], default="pair"
    )
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    try:
        src = sys.stdin.read() if args.source == "-" else Path(args.source).read_text()
        result = patch(src, args.mode)
        if args.output:
            with args.output.open("x") as out:
                out.write(result)
        else:
            sys.stdout.write(result)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
