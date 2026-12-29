#include "adapters/ruby.hpp"
#include "reference.hpp"
#include <fstream>
#include <iostream>
#include <random>
#include <vector>

namespace g9 {
[[noreturn]] void out_of_vram(size_t) { throw std::bad_alloc(); }
} // namespace g9

using namespace std;
void check(bool ok, const char *why) {
    if (!ok)
        throw runtime_error(why);
}

void measure(ifstream &model, string name, int k, int n, size_t offset, hipStream_t stream) {
    const size_t blocks = k / 256, bytes = blocks * n * 144;
    check(n > 0 && n < 65536 && n % 64 == 0 && k > 0 && k <= 33280 && k % 256 == 0, "shape");
    vector<uint8_t> row(bytes), packed(bytes), input(k / 32 * 36);
    model.seekg(offset);
    check(bool(model.read((char *)row.data(), bytes)), "tensor read");
    for (int r = 0; r < n; ++r)
        for (size_t j = 0; j < blocks * 9; ++j)
            memcpy(&packed[((r / 64 * blocks * 9 + j) * 64 + r % 64) * 16],
                   &row[(r * blocks * 9 + j) * 16], 16);

    g9::DevBuf weights, x, output, scratch;
    weights.alloc(bytes);
    x.alloc(input.size());
    output.alloc((n + 2) * 4);
    G9_CK(hipMemcpy(weights.p, packed.data(), bytes, hipMemcpyHostToDevice));
    g9::DevMat w;
    auto &l = w.L;
    l.K = k;
    l.N = n;
    l.type = GGML_TYPE_Q4_K;
    l.g = 1;
    l.W = 36;
    l.nsb_full = blocks;
    l.n_rg = n / 64;
    l.rg_bytes = 9216 * blocks;
    l.mat_bytes = l.bytes = bytes;
    l.blck = 256;
    l.bs = 144;
    w.d = weights.as<uint8_t>();
    const g9::DevMat *ptr = &w;
    int64_t os = n;
    float *out = output.as<float>() + 1;
    auto run = [&](bool custom) {
        bool hit = mi50::ruby_mv(custom, &ptr, 1, x.p, &out, &os, 1, stream, scratch);
        check(hit == custom, "unexpected dispatch");
    };
    mt19937 gen(37);
    vector<float> got(n + 2), expected(n);
    for (int trial = 0; trial < 4; ++trial) {
        for (int b = 0; b < k / 32; ++b) {
            auto q = &input[b * 36];
            _Float16 d = trial == 0 ? 0 : (1 + gen() % 1000) / 8192.f;
            memcpy(q, &d, 2);
            int sum = 0;
            for (int j = 0; j < 32; ++j) {
                q[j + 4] = trial == 0   ? 0
                           : trial == 1 ? 127
                           : trial == 2 ? -127
                                        : int(gen() % 255) - 127;
                sum += int8_t(q[j + 4]);
            }
            _Float16 ds = float(d) * sum;
            memcpy(q + 2, &ds, 2);
        }
        G9_CK(hipMemcpy(x.p, input.data(), input.size(), hipMemcpyHostToDevice));
        for (int i = 0; i < n; ++i)
            expected[i] = mi50::cpu_row(row.data() + i * blocks * 144, input.data(), k);
        for (bool candidate : {false, true}) {
            G9_CK(hipMemsetAsync(output.p, 0xff, output.n, stream));
            run(candidate);
            G9_CK(hipStreamSynchronize(stream));
            G9_CK(hipMemcpy(got.data(), output.p, output.n, hipMemcpyDeviceToHost));
            uint32_t guard = ~0u;
            check(!memcmp(got.data(), &guard, 4) && !memcmp(got.data() + n + 1, &guard, 4),
                  "output guards");
            for (int i = 0; i < n; ++i) {
                if (!isfinite(expected[i]) || memcmp(&expected[i], &got[i + 1], 4)) {
                    cerr << name << " custom=" << candidate << " trial=" << trial << " row=" << i
                         << " cpu=" << hexfloat << expected[i] << " gpu=" << got[i + 1] << endl;
                    throw runtime_error("numerical mismatch");
                }
            }
        }
    }
    // A non-eligible shape must still execute the actual Ruby path.
    G9_CK(hipMemsetAsync(output.p, 0xff, output.n, stream));
    l.N = n - 1;
    bool hit = mi50::ruby_mv(true, &ptr, 1, x.p, &out, &os, 1, stream, scratch);
    check(!hit, "fallback");
    G9_CK(hipStreamSynchronize(stream));
    G9_CK(hipMemcpy(got.data(), output.p, output.n, hipMemcpyDeviceToHost));
    check(!memcmp(got.data() + 1, expected.data(), (n - 1) * 4), "fallback mismatch");
    uint32_t sentinel = ~0u;
    check(!memcmp(got.data() + n, &sentinel, 4), "fallback overrun");
    l.N = n;
    hipEvent_t begin, end;
    G9_CK(hipEventCreate(&begin));
    G9_CK(hipEventCreate(&end));
    auto batch = [&](bool custom) {
        G9_CK(hipEventRecord(begin, stream));
        for (int i = 0; i < 80; ++i)
            run(custom);
        G9_CK(hipEventRecord(end, stream));
        G9_CK(hipEventSynchronize(end));
        float ms;
        G9_CK(hipEventElapsedTime(&ms, begin, end));
        return ms * 1000 / 80;
    };
    batch(false);
    batch(true);
    for (int round = 0; round < 10; ++round) {
        float a = batch(round % 2), b = batch(!(round % 2));
        if (round % 2)
            swap(a, b);
        cout << name << ',' << k << ',' << n << ',' << bytes << ',' << round << ',' << a << ',' << b
             << endl;
    }
    G9_CK(hipEventDestroy(begin));
    G9_CK(hipEventDestroy(end));
}

int main(int argc, char **argv) {
    check(argc == 2 && mi50::compatible_device(), "expected GGUF and gfx906");
    alignas(16) uint8_t bytes[64]{};
    float dummy;
    mi50::Product p{bytes, bytes + 32, &dummy, 6656, 4096};
    check(mi50::supported(p), "valid shape");
    p.k = 4095;
    check(!mi50::supported(p), "invalid width");
    p.k = 4096;
    p.weights++;
    check(!mi50::supported(p), "unaligned weights");
    ifstream model(argv[1], ios::binary);
    hipStream_t stream;
    G9_CK(hipStreamCreateWithFlags(&stream, hipStreamNonBlocking));
    string name;
    int k, n, seen = 0;
    size_t offset;
    cout << "tensor,k,rows,weight_bytes,round,ruby_us,candidate_us" << endl;
    while (cin >> name >> k >> n >> offset) {
        measure(model, name, k, n, offset, stream);
        ++seen;
    }
    check(seen && cin.eof(), "invalid or empty tensor list");
    G9_CK(hipStreamDestroy(stream));
}
