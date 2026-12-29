#include "q4.hpp"
#include <cstring>
#include <hip/hip_fp16.h>

namespace mi50 {
namespace {
using Quad = uint32_t __attribute__((ext_vector_type(4)));

struct Q8 {
    uint32_t ds, data[8];
};
static_assert(sizeof(Q8) == 36);

__device__ inline float half_value(uint32_t bits) {
    return __half2float(__ushort_as_half(static_cast<unsigned short>(bits)));
}

__device__ inline int dot(uint32_t x, uint32_t y, int a) {
#ifdef __HIP_DEVICE_COMPILE__
    return __builtin_amdgcn_sdot4(int(x), int(y), a, false);
#else
    return 0;
#endif
}

// One block per row group. Keep eight independent accumulators per row in
// exactly Ruby's order. Compute Q8 sums directly to avoid a scratch launch.
template <int Blocks>
__global__ __launch_bounds__(512) void product(const Quad *__restrict__ w, const Q8 *__restrict__ x,
                                               float *__restrict__ out) {
    __shared__ float partial[8][64];
    int lane = threadIdx.x % 64;
    int wave = __builtin_amdgcn_readfirstlane(threadIdx.x / 64);
    float acc = 0;
    const Quad *base = w + blockIdx.x * (Blocks * 576) + lane;
    using Uniform = const Q8 __attribute__((address_space(4))) *;
    Uniform input = (Uniform)x;
#pragma clang loop unroll(disable)
    for (int b = wave; b < Blocks; b += 8) {
        Quad data[9];
#pragma unroll
        for (int i = 0; i < 9; ++i)
            data[i] = __builtin_nontemporal_load(base + b * 576 + i * 64);
        const float d = half_value(data[0][0]), m = half_value(data[0][0] >> 16);
#pragma unroll
        for (int s = 0; s < 8; ++s) {
            const int shift = 8 * (s % 4);
            unsigned a = data[0][1] >> shift, h = data[0][2] >> shift;
            unsigned c = data[0][3] >> shift;
            unsigned scale = s < 4 ? a & 63 : (c & 15) | ((a & 192) >> 2);
            unsigned bias = s < 4 ? h & 63 : ((c >> 4) & 15) | ((h & 192) >> 2);
            const auto &q = input[b * 8 + s];
            float dx = half_value(q.ds);
            int sum = 0, value = 0;
#pragma unroll
            for (int i = 0; i < 8; ++i) {
                unsigned packed = data[1 + (s / 2) * 2 + i / 4][i % 4];
                unsigned nib = (packed >> (4 * (s % 2))) & 0x0f0f0f0fu;
                value = dot(nib, q.data[i], value);
                sum = dot(0x01010101u, q.data[i], sum);
            }
            acc = fmaf(dx * (d * scale), float(value), acc);
            acc = fmaf(-(dx * float(sum)), m * bias, acc);
        }
    }
    partial[wave][lane] = acc;
    __syncthreads();
    if (wave == 0) {
        float total = 0;
#pragma unroll
        for (int i = 0; i < 8; ++i)
            total += partial[i][lane];
        out[blockIdx.x * 64 + lane] = total;
    }
}
} // namespace

bool compatible_device() {
    hipDeviceProp_t prop{};
    int id;
    if (hipGetDevice(&id) != hipSuccess || hipGetDeviceProperties(&prop, id) != hipSuccess)
        return false;
    return prop.warpSize == 64 && std::strncmp(prop.gcnArchName, "gfx906", 6) == 0 &&
           (prop.gcnArchName[6] == ':' || prop.gcnArchName[6] == 0);
}

bool supported(Product p) {
    return p.weights && p.q8 && p.output && !(uintptr_t(p.weights) % 16) &&
           !(uintptr_t(p.q8) % 4) && !(uintptr_t(p.output) % 4) && p.rows > 0 && p.rows <= 65536 &&
           p.rows % 64 == 0 && (p.k == 4096 || p.k == 6656 || p.k == 19968 || p.k == 33280);
}

hipError_t launch(Product p, hipStream_t stream) {
    if (!supported(p) || !compatible_device())
        return hipErrorInvalidValue;
#define RUN(K)                                                                                     \
    case K:                                                                                        \
        product<K / 256>                                                                           \
            <<<p.rows / 64, 512, 0, stream>>>(reinterpret_cast<const Quad *>(p.weights),           \
                                              reinterpret_cast<const Q8 *>(p.q8), p.output);       \
        break
    switch (p.k) {
        RUN(4096);
        RUN(6656);
        RUN(19968);
        RUN(33280);
    default:
        return hipErrorInvalidValue;
    }
#undef RUN
    return hipGetLastError();
}
} // namespace mi50
