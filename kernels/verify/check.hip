// Link with Ruby's candidate gl_w4 object. Run with G9_GL_W4_S unset for
// both wave counts, or set it to 4 or 8 to isolate one. Use -ffp-contract=off.
#include "gl_w4.h"
#include "tests/reference.hpp"
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <random>
#include <spawn.h>
#include <stdexcept>
#include <sys/wait.h>
#include <unistd.h>
#include <vector>

namespace g9 {
[[noreturn]] void out_of_vram(size_t) { throw std::bad_alloc(); }
}

namespace {
using Bytes = std::vector<uint8_t>;
constexpr int columns = 16;

void half_at(uint8_t *p, float value) {
    _Float16 h = value;
    std::memcpy(p, &h, sizeof h);
}

uint32_t bits(float f) {
    uint32_t u;
    std::memcpy(&u, &f, sizeof u);
    return u;
}

// Same scalar arithmetic as tests/reference.hpp, with four independent
// accumulators. Folding eight already rounded partials would change the bits.
float cpu4(const uint8_t *row, const uint8_t *x, int k) {
    float sums[4]{};
    for (int b = 0; b < k / 256; ++b) {
        const auto block = row + 144 * b;
        const auto scales = block + 4;
        float &acc = sums[b % 4];
        for (int s = 0; s < 8; ++s) {
            const auto q = x + (8 * b + s) * 36;
            int sc = s < 4 ? scales[s] % 64 : scales[4+s] % 16 + 16 * (scales[s-4] / 64);
            int mn = s < 4 ? scales[s+4] % 64 : scales[4+s] / 16 + 16 * (scales[s] / 64);
            int sum = 0, dot = 0;
            for (int i = 0; i < 32; ++i) {
                int w = block[16 + (s / 2) * 32 + i];
                int v = int8_t(q[4 + i]);
                sum += v;
                dot += v * ((s % 2) ? w / 16 : w % 16);
            }
            float d = mi50::read_half(q);
            acc = std::fma(d * (mi50::read_half(block) * sc), float(dot), acc);
            acc = std::fma(-(d * float(sum)), mi50::read_half(block + 2) * mn, acc);
        }
    }
    float total = 0;
    for (float partial : sums)
        total += partial;
    return total;
}

void verify(int k, int n, int waves, hipStream_t stream) {
    const int blocks = k / 256, groups = (n + 63) / 64;
    const int row_bytes = blocks * 144, col_bytes = k / 32 * 36;
    Bytes rows(n * row_bytes), packed(groups * 64 * row_bytes), input(columns * col_bytes);
    std::mt19937 gen(37 + k + n);
    for (int r = 0; r < n; ++r) {
        auto row = rows.data() + r * row_bytes;
        for (int b = 0; b < blocks; ++b) {
            auto p = row + b * 144;
            half_at(p, (1 + gen() % 1000) / 262144.f);
            half_at(p + 2, (1 + gen() % 1000) / 32768.f);
            for (int i = 4; i < 144; ++i)
                p[i] = uint8_t(gen());
        }
        for (int j = 0; j < blocks * 9; ++j)
            std::memcpy(&packed[((r / 64 * blocks * 9 + j) * 64 + r % 64) * 16],
                        row + j * 16, 16);
    }

    std::vector<uint32_t> expected(columns * n);
    for (int t = 0; t < columns; ++t) {
        auto col = input.data() + t * col_bytes;
        for (int b = 0; b < k / 32; ++b) {
            auto q = col + b * 36;
            half_at(q, t == 3 ? 0.f : (1 + gen() % 1000) / 8192.f);
            int sum = 0;
            for (int i = 0; i < 32; ++i) {
                int v = t == 1 ? 127 : t == 2 ? -127 : t == 3 ? 0 : int(gen() % 255) - 127;
                q[4 + i] = uint8_t(v);
                sum += v;
            }
            half_at(q + 2, mi50::read_half(q) * sum);
        }
        for (int r = 0; r < n; ++r) {
            auto row = rows.data() + r * row_bytes;
            float f = waves == 8 ? mi50::cpu_row(row, col, k) : cpu4(row, col, k);
            if ((bits(f) & 0x7f800000u) == 0x7f800000u)
                throw std::runtime_error("nonfinite CPU reference");
            expected[t * n + r] = bits(f);
        }
    }

    // Leave room for a full tail wave and an extra column, all poisoned.
    int64_t stride = groups * 64 + 7;
    constexpr int prefix = 16;
    std::vector<uint32_t> got(prefix + (columns + 1) * stride);
    g9::DevBuf x, output, scratch;
    x.alloc(input.size());
    output.alloc(got.size() * sizeof(uint32_t));
    G9_CK(hipMemcpy(x.p, input.data(), input.size(), hipMemcpyHostToDevice));
    float *out = output.as<float>() + prefix;
    for (bool row : {false, true}) {
        const Bytes &data = row ? rows : packed;
        g9::DevBuf weights;
        weights.alloc(data.size());
        G9_CK(hipMemcpy(weights.p, data.data(), data.size(), hipMemcpyHostToDevice));
        g9::DevMat w{};
        auto &l = w.L;
        l.K = k;
        l.N = n;
        l.type = GGML_TYPE_Q4_K;
        l.row = row;
        l.row_bytes = row_bytes;
        l.g = 1;
        l.W = 36;
        l.nsb_full = blocks;
        l.n_rg = groups;
        l.rg_bytes = 64 * row_bytes;
        l.mat_bytes = l.bytes = data.size();
        l.blck = 256;
        l.bs = 144;
        w.d = weights.as<uint8_t>();
        const g9::DevMat *ptr = &w;
        if (!g9::gl_w4_ok(w))
            throw std::runtime_error("Ruby rejected generated layout");

        for (int nt = 1; nt <= columns; ++nt) {
            G9_CK(hipMemsetAsync(output.p, 0xff, output.n, stream));
            g9::gl_w4_mv(&ptr, 1, x.p, &out, &stride, nt, stream, scratch);
            G9_CK(hipGetLastError());
            G9_CK(hipStreamSynchronize(stream));
            G9_CK(hipMemcpy(got.data(), output.p, got.size() * sizeof(uint32_t),
                            hipMemcpyDeviceToHost));
            for (int i = -prefix; i < (columns + 1) * stride; ++i) {
                int t = i < 0 ? -1 : int(i / stride), r = int(i % stride);
                bool live = t >= 0 && t < nt && r < n;
                uint32_t want = live ? expected[t * n + r] : 0xffffffffu;
                if (got[prefix + i] != want) {
                    std::fprintf(stderr, "%s S=%d layout=%s K=%d N=%d nt=%d col=%d row=%d "
                                 "expected=%08x gpu=%08x\n", live ? "mismatch" : "guard",
                                 waves, row ? "row" : "v4", k, n, nt, t, r, want, got[prefix + i]);
                    throw std::runtime_error("gl_w4 verification failed");
                }
            }
        }
    }
}
} // namespace

int main(int, char **argv) try {
    // Ruby caches G9_GL_W4_S on first dispatch. Start S4 in a fresh process
    // before creating any HIP resources in the S8 parent.
    if (!std::getenv("G9_GL_W4_S")) {
        if (setenv("G9_GL_W4_S", "4", 1))
            throw std::runtime_error("cannot set S4");
        pid_t child;
        int err = posix_spawn(&child, "/proc/self/exe", nullptr, nullptr, argv, environ);
        if (err)
            throw std::runtime_error(std::strerror(err));
        int status;
        while (waitpid(child, &status, 0) < 0)
            if (errno != EINTR)
                throw std::runtime_error("waitpid failed");
        if (!WIFEXITED(status) || WEXITSTATUS(status))
            return 1;
        if (setenv("G9_GL_W4_S", "8", 1))
            throw std::runtime_error("cannot set S8");
    }
    int waves = std::atoi(std::getenv("G9_GL_W4_S"));
    if ((waves != 4 && waves != 8) || !g9::gl_w4_use_dot4())
        throw std::runtime_error("expected S=4 or 8 and dot4 enabled");
    hipStream_t stream;
    G9_CK(hipStreamCreateWithFlags(&stream, hipStreamNonBlocking));
    for (int k : {4096, 6656, 19968})
        for (int n : {64, 65, 127}) {
            verify(k, n, waves, stream);
            std::printf("PASS S=%d K=%d N=%d v4+row nt=1..16\n", waves, k, n);
        }
    G9_CK(hipStreamDestroy(stream));
    return 0;
} catch (const std::exception &e) {
    std::fprintf(stderr, "check: %s\n", e.what());
    return 1;
}
