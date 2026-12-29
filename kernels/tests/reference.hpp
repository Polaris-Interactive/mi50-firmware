#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>

namespace mi50 {
inline float read_half(const uint8_t *p) {
    _Float16 f;
    std::memcpy(&f, p, 2);
    return float(f);
}

// Independent scalar calculation on untouched GGUF rows, no device packing.
inline float cpu_row(const uint8_t *row, const uint8_t *x, int k) {
    float sums[8]{};
    for (int b = 0; b < k / 256; ++b) {
        auto block = row + 144 * b;
        auto scales = block + 4;
        float &acc = sums[b % 8];
        for (int s = 0; s < 8; ++s) {
            auto q = x + (8 * b + s) * 36;
            int sc = s < 4 ? scales[s] % 64 : (scales[4 + s] % 16) + 16 * (scales[s - 4] / 64);
            int mn = s < 4 ? scales[s + 4] % 64 : (scales[4 + s] / 16) + 16 * (scales[s] / 64);
            int sum = 0, dot = 0;
            for (int i = 0; i < 32; ++i) {
                int w = block[16 + (s / 2) * 32 + i];
                int v = int8_t(q[4 + i]);
                sum += v;
                dot += v * ((s % 2) ? w / 16 : w % 16);
            }
            float d = read_half(q);
            acc = std::fma(d * (read_half(block) * sc), float(dot), acc);
            acc = std::fma(-(d * float(sum)), read_half(block + 2) * mn, acc);
        }
    }
    float total = 0;
    for (float partial : sums)
        total += partial;
    return total;
}
} // namespace mi50
