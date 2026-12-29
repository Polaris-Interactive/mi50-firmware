#pragma once
#include <cstdint>
#include <hip/hip_runtime.h>

namespace mi50 {
// v4 weights [rows/64][K/256][9][64][16 bytes], Q8_1 [K/32][36 bytes].
// All buffers must be disjoint, device accessible, and live through stream completion.
struct Product {
    const uint8_t *weights;
    const uint8_t *q8;
    float *output;
    int rows, k;
};
bool compatible_device();
bool supported(Product p);
// Requires supported(p) on a compatible device. No allocation or synchronization.
hipError_t launch(Product p, hipStream_t stream);
} // namespace mi50
