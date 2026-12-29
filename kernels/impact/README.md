# Verified speculative decoding experiments

Use only the private [Phase 4 build](../README.md), two idle MI50s and local Q4 weights. The deployed images remain unchanged. The harness requires an existing Ruby CMake build with Makefiles, the exact instrumented checkout from Phase 4, its ROCm SDK and its generated link files. The code creates additional executables alongside the defaults. It never replaces a service.

## Reproduce

On the prepared host use `~/mi50-speed/phase4` as the working directory. Copy the three source folders under `kernels/` there and keep the lab package on PYTHONPATH. Set `src` to the absolute path of the private, instrumented Ruby source. Use a fresh results directory on repeat. Launch GPU jobs sequentially on each card.

```bash
export ROCM_PATH=$HOME/mi50-speed/mix/opt/rocm/core-10.1
export PATH="$ROCM_PATH/bin:$ROCM_PATH/llvm/bin:$PATH"
export LD_LIBRARY_PATH="$ROCM_PATH/lib:$ROCM_PATH/llvm/lib:$ROCM_PATH/lib/rocm_sysdeps/lib"
export PYTHONPATH="$HOME/mi50-speed/phase3"
src="$PWD/ruby-gfx906-26383db2e10ad52fbdb732b16a3baf499e434023"
cmake --build build --target g9-gen g9-server -j 6
python3 kernels/verify/build.py "$src" build both wide
python3 kernels/impact/build.py "$src" build wide
python3 kernels/impact/server.py "$src" build
python3 kernels/impact/combine.py build wide
python3 kernels/qwen/http_build.py "$src" build
mkdir -p trial/logits
for mode in both wide; do
    bash kernels/verify/check.sh "$src" build/$mode
    ROCR_VISIBLE_DEVICES=0 build/$mode/check
done
bash kernels/verify/logits.sh trial/logits
python3 kernels/impact/generator.py 1 trial/ab.jsonl wide
for mode in bin bin@7 wide rev-wide@7 adaptive-wide; do
    python3 kernels/impact/replay.py trial/qual-$mode.jsonl "$mode" graded+patch 2048
done
for mode in adaptive-wide bin; do
    python3 kernels/impact/replay.py trial/hold-$mode.jsonl "$mode" holdout 384
done
python3 kernels/qwen/http_replay.py bin trial/q-bin.jsonl
python3 kernels/qwen/http_replay.py qcopy trial/q-active.jsonl
python3 kernels/qwen/http_replay.py qcopy trial/repeat-qcopy.jsonl
python3 kernels/qwen/http_replay.py bin trial/repeat-bin.jsonl
```

The HTTP harness uses an ephemeral API key and localhost. Glimmer reuses a session only within each settings revision pair. A request can use the outgoing suffix for speculative proposals only when the session generation matches and the token prefix overlaps. The request keeps up to 8,192 previous tokens in memory during verification. The target still decides each output. No global prompt archive is created. The budget controller starts at seven drafts, tries fifteen after accepting at least six and returns to seven after two short passes. Ruby retains its verification policy. The earlier fixed-cap revision trial can be reproduced by using the adaptive binary with the budget flag off, revision on and seven drafts.

The standalone Glimmer generator always resets the sequence and the draft rings. The candidate bounds drafting at seven and chooses how many proposals to verify from their cumulative confidence and a rough cost model. The stock CLI verifies up to fifteen. Ruby HTTP already adapts verification, so CLI gains are not a forecast of service throughput.

The Qwen HTTP adapter is single-slot and opt-in via `MI50_COPY=1`. It only offers proposals for short text prompts under greedy decoding without penalties or grammar. Its verified-copy branch uses Ruby's normal forward pass and commit logic. The first prototype accidentally required Ruby's n-gram lookup to be disabled and never activated. The measured adapter keeps the hardware and buffer checks independently of that setting. An activation message must appear for each copy-eligible edit.

## Audit archived measurements locally

```bash
python3.11 -m kernels.impact.report results/impact/glimmer
python3.11 -m kernels.impact.qreport results/impact/qwen/http
python3.11 kernels/qwen/report.py results/impact/qwen
```
