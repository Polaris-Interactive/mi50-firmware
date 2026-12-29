# Experimental gfx906 primitives

[Results](../results/phase4/README.md) · [Trace ranking](../results/phase4/rank.md) · [GPU-first plan](../PLAN.md)

The first operation is a single-column Q4_K × Q8_1 matrix-vector product. It consumes an existing v4 matrix and standard Q8_1 activation blocks. The kernel folds the activation sum into the dot product loop, eliminating a packing dispatch and its scratch allocation. It reads the signed activation bytes directly. The half-precision sum field would introduce different rounding.

The [standalone API](q4.hpp) contains no model names. The four compiled widths correspond to measured shapes. One workgroup handles 64 rows. Wave `w` visits blocks `w, w+8, ...` and the final reduction adds eight partial sums in order. Explicit FMAs and disabled implicit contraction preserve [Ruby's operation order](https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/src/models/muse-glimmer/gl_w4.h). Changing the number of waves requires a new numerical comparison.

## Build and test

Use an idle Linux gfx906 host with the ROCm SDK, CMake, GCC, Python 3.12 and the two local GGUFs. Run from the repository root. Set `ROCM_PATH` to the SDK root and `MODEL` and `DRAFT` to the target and DFlash file paths. The prepared host uses `$HOME/mi50-speed/mix/opt/rocm/core-10.1` for the SDK. No model files or server keys are needed for a standalone library build.

```bash
export LD_LIBRARY_PATH="$ROCM_PATH/lib:$ROCM_PATH/llvm/lib:$ROCM_PATH/lib/rocm_sysdeps/lib:${LD_LIBRARY_PATH:-}"
bash kernels/build.sh
```

For tests, download the pinned Ruby source into a fresh lab directory. The generator verifies the archive digest before extracting. The standalone benchmark checks the original HIP file digest before compiling it.

```bash
mkdir -p runs/primitive
rev=26383db2e10ad52fbdb732b16a3baf499e434023
curl -fsSL "https://codeload.github.com/G0ldd1/ruby-gfx906/tar.gz/$rev" -o runs/primitive/ruby.tgz
bash kernels/engine.sh runs/primitive/ruby.tgz runs/primitive/engine
export RUBY_SRC="$PWD/runs/primitive/engine/src/ruby-gfx906-$rev"
bash kernels/build.sh
for card in 0 1; do
    bash kernels/tests/run.sh "$card" runs/primitive/card"$card" "$MODEL" "$DRAFT"
done
python3 kernels/tests/report.py runs/primitive/card?/*.csv
```

The benchmark reads the first eligible tensor of each shape from each trusted GGUF. It runs the [scalar reference](tests/reference.hpp) on original rows, repacks them losslessly for the GPU, and tests both the upstream function and the candidate. A non-finite reference, changed bit, overwritten guard, wrong dispatch or HIP failure fails the run. The fallback check removes one row from the matrix and verifies the last output remains untouched. Device times come from HIP events on the same stream. The ten paired rounds alternate execution order with 80 operations per batch after warm-up.

## Integrated generator

The source generator changes only a separate extraction. The build targets `g9-gen`. The [adapter](adapters/ruby.hpp) keeps Ruby's call for unsupported configurations. The [experiment](adapters/experiment.hpp) allows only three selected 6,656-row shapes with one input column and one matrix. It requires v4, eight waves, dot4, no tensor split, a matching device and explicit `MI50_EXPERIMENT=1`. The scripts toggle this variable per child process. An error after a custom launch stops the test. Do not retry a failed kernel on the same output buffer.

```bash
exe=runs/primitive/engine/build/bin/g9-gen
bash kernels/tests/logits.sh 1 "$exe" "$MODEL"
python3 kernels/tests/decode.py 0 "$exe" "$MODEL" "$DRAFT"
python3 kernels/tests/decode.py 0 "$exe" "$MODEL"
```

The logit check uses Ruby's `--check-n` and additionally compares all float32 decode logits across independent runs with the adapter off and on. A private file descriptor receives the arrays during this check only. The script discards the arrays after comparing them. The generator benchmark uses a fixed synthetic prompt in off/on/on/off order and checks output hashes, token counts, draft passes and accepted counts. These tests are separate from the deployed image and the production profiles.

## Portability limits

[GGML's Q4_K MMVQ path](https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/third_party/llama.cpp/ggml/src/ggml-cuda/vecdotq.cuh#L509-L531) consumes row blocks and accumulates scale and minimum terms separately. A byte repack alone cannot establish equal outputs. Leave GGML, Qwen's expert kernels, multi-column verification, grouped projections, four-wave output heads and unsupported devices on their existing paths. A second adapter needs its own reference and logit comparison.

## Video-memory reads

Use a separate profiler run on one idle card for each shape. Here `shape` is a single line from a generated `.shapes` file matching the model argument. Avoid mixing profiled durations into benchmark timings.

```bash
export ROCR_VISIBLE_DEVICES=0
grep 'ffn_down' runs/primitive/card0/Muse*.shapes > runs/primitive/shape
rocprofv3 --pmc FETCH_SIZE -d runs/primitive/reads -o traffic --output-format csv \
    -- kernels/build/bench "$MODEL" <runs/primitive/shape
gzip -c runs/primitive/reads/traffic_counter_collection.csv >runs/primitive/ffn_down.csv.gz
python3 kernels/tests/traffic.py runs/primitive/*.csv.gz
```

The recorded `ffn_down` sample uses the target. The `fc.weight`, `attn_output` and `attn_k` samples use the draft. The last 800 product launches per variant exclude correctness checks and warm-up. Ruby's read volume includes the activation preparation immediately before each launch.
