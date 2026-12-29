#pragma once
#include "gl_w4.h"
#include "q4.hpp"
#include <cstdlib>

namespace mi50 {
// A drop-in call site for g9::gl_w4_mv. Explicit opt-in only.
// Ruby's dispatch and arithmetic are retained on every unsupported path.
inline bool ruby_mv(bool experiment, const g9::DevMat *const *mat, int count, const void *x,
                    float *const *out, const int64_t *stride, int columns, hipStream_t stream,
                    g9::DevBuf &scratch) {
    if (experiment && count == 1 && columns == 1 && !std::getenv("G9_GL_W4_S") &&
        g9::gl_w4_use_dot4() && g9::gl_w4_ok(*mat[0])) {
        const auto &l = mat[0]->L;
        if (!l.row && !l.r11 && l.cut == 1 && l.N > 0 && l.N <= 65536 && l.K > 0 && l.K <= 33280 &&
            l.rg_bytes == size_t(l.K / 256) * 9216 && l.n_rg == (l.N + 63) / 64 && l.n_rg < 1024 &&
            stride[0] >= l.N) {
            Product p{mat[0]->d, static_cast<const uint8_t *>(x), out[0], int(l.N), int(l.K)};
            if (supported(p) && compatible_device()) {
                G9_CK(launch(p, stream));
                return true;
            }
        }
    }
    g9::gl_w4_mv(mat, count, x, out, stride, columns, stream, scratch);
    return false;
}
} // namespace mi50
