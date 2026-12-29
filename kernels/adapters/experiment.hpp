#pragma once
#include "adapters/ruby.hpp"
#include <cstring>

namespace mi50 {
// Only used in a private g9-gen build. No opt-in means direct Ruby dispatch.
inline void experiment_mv(const g9::DevMat *const *mat, int count, const void *x, float *const *out,
                          const int64_t *stride, int columns, hipStream_t stream,
                          g9::DevBuf &scratch) {
    static const bool enabled = [] {
        const char *flag = std::getenv("MI50_EXPERIMENT");
        return flag && std::strcmp(flag, "1") == 0;
    }();
    const auto &l = mat[0]->L;
    // Only the three shapes winning all paired rounds on both cards.
    const bool eligible = enabled && l.N == 6656 && (l.K == 4096 || l.K == 19968 || l.K == 33280);
    if (ruby_mv(eligible, mat, count, x, out, stride, columns, stream, scratch)) {
        static const bool reported = [] {
            fprintf(stderr, "MI50 experimental Q4_K path active\n");
            return true;
        }();
        (void)reported;
    }
}
} // namespace mi50
