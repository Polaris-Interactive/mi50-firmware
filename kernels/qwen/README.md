# Verified prompt copying for Qwen4

This is an opt-in change to the single-sequence greedy MTP loop in Ruby
`g9-gen` at 26383db2e10ad52fbdb732b16a3baf499e434023. It uses the Phase 4
build as a read-only dependency. No engine library or server is replaced.

Set `IMPACT_COPY=2` on the generated executable. The controller indexes the
prompt once using Ruby's LookupIndex. A six-token or longer suffix match
offers up to seven tokens. A three-token match can resume a copy within
two positions of its projected cursor. After the target accepts at least
two tokens and corrects the next, try continuing past a one-token edit
and remember that substitution with its right neighbor for later drafts.
Mode 1 disables this last heuristic. Both modes skip the prediction logits
on copies, still fill the MTP state, and leave target forward_n, argmax,
commit and fallback decode intact. Greedy verification decides every token.
No draft or learned substitution survives a request.

## Reproduction on mi50

Copy the contents of this directory to an isolated directory next to
`~/mi50-speed/phase4`. Check that card 1 is free first. Run there with the
existing ROCm SDK, pinned source tree, static libraries and model available.

```bash
export ROCR_VISIBLE_DEVICES=1
source env.sh
run_case ../phase4/build/bin/g9-gen rank stock
bash stock.sh
bash suite.sh run
python3 report.py .
c++ -std=c++17 -I../phase4/ruby-gfx906-26383db2e10ad52fbdb732b16a3baf499e434023/src/core test_copy.cpp -o test_copy
./test_copy
```

The measured plan starts with a discarded warm-up, then runs three rounds
in different orders. Each prompt gets a full reset and prefill. The base
mode uses Ruby MTP2 defaults. Wide increases its short lookup limit to
seven. Suffix sets G9_NGRAM=0 and G9_SUFFIX=1. Copy and bridge are
IMPACT_COPY=1 and 2. The CLI uses greedy MTP regardless of sampler
temperature. The context is 4096 and output cap is 1024. The prompts
use frozen excerpts of lab/kernel_rank.py, lab/telemetry.py and
lab/compare.py, plus a new code-generation task.

For offline verification from the repository root run
`python3 kernels/qwen/report.py results/impact/qwen`. The report requires
identical emitted token sequences across modes and identical stdout bytes
to the original binary for every prompt. It also checks for truncation.
The combined edit rate divides output tokens by the sum of per-task median
times. Prefill plus decode excludes model loading, chat rendering and I/O
outside Ruby's timers. The CLI and server have different lookup policies.
These measurements do not establish production server performance.
