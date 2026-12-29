# Phase 4 · First gfx906 primitive

29 December 2026 · Two MI50 32 GB GPUs · Ruby 26383db2 · ROCm SDK with AMD clang 24.0.0git · no deployment changes

[Build and replay](../../kernels/README.md) · [Trace rankings](rank.md) · [Initial screen](summary.csv) · [Repeat](verify/summary.csv) · [Read counters](traffic.csv)

## Why this path

The four December traces cover Qwen4 and Glimmer before and after the first streamed output. Glimmer's Q4_K product family accounted for 46.21% of summed dispatch time after first output in the 96K edit. Single-column variants accounted for 15.82% including four-wave and grouped cases outside this experiment. Even doubling every single-column call would save an estimated 0.29% of this cold request if all those dispatches lay on the critical path. The majority of the request was spent before first output.

The candidate fuses activation preparation with the matrix-vector operation. It preserves Ruby's eight-wave reduction order and Q4_K bytes. The two independent checks use raw GGUF rows on CPU and the original Ruby `gl_w4_mv` function on GPU. Each pass tested 11 target and draft tensors × two cards × four activation patterns. All **661,504 output floats per pass** matched bit for bit. Patterns were zero, positive and negative signed extremes (±127), and a seeded mixed vector. The repeat also checked an unsupported row count against the CPU and verified the untouched final row.

## Isolated products

Median microseconds per operation in the repeat. Each cell compares Ruby → candidate. The benchmark alternated order over ten paired batches of 80 operations each. The private adapter selects only rows that won every batch on both cards across both screens.

| Weight | K × rows | Card 0, µs | Card 1, µs | Decision |
|---|---:|---:|---:|---|
| Target FFN down | 19,968 × 6,656 | 109.27 → 104.69 | 112.48 → 106.73 | Experiment |
| Target attention output | 4,096 × 6,656 | 26.20 → 25.00 | 29.05 → 25.78 | Experiment |
| Draft input projection | 33,280 × 6,656 | 174.34 → 170.61 | 178.46 → 173.09 | Experiment |
| Draft attention key | 6,656 × 1,024 | 14.29 → 19.72 | 16.35 → 19.87 | Upstream |
| Target attention key | 6,656 × 256 | 13.33 → 10.93 | 15.67 → 12.14 | Upstream, inconsistent wins |

The two selected target shapes also won on the corresponding draft tensors. Other widths, grouped projections, multi-column passes, GGML and Qwen retain their original code. These are repeated products on resident tensors. Compilation was active on the host during the screens. Results should be rechecked under realistic cache pressure.

## Memory traffic

A separate rocprofv3 `FETCH_SIZE` run on card 0 measured video-memory fetches. The [raw counter files](counters/) include setup and warm-up. The table uses 800 measured calls per variant. Upstream figures include the activation preparation. The product kernel used 88 vector registers in Ruby and 48–52 in the candidate.

| Shape | Ruby median KiB | Candidate median KiB |
|---|---:|---:|
| Draft input projection | 121,762 | 121,720 |
| Target FFN down | 73,059 | 73,033 |
| Draft attention output | 14,990 | 14,984 |
| Draft attention key | 3,764 | 3,755 |

Fetch volume changed by less than 0.3% on every measured shape. The candidate removes a launch and reduces register usage. These data do not isolate the cause of the timing differences. The original four traces lack hardware byte counters, so their full family ranking leaves traffic unmeasured.

## Integrated quality and generation

The private Ruby generator used the same compiler, archive and portable CPU settings for both paths. The original source was built separately before the adapter was added. [Model hashes](live/models.sha256) match the pinned Phase 3 weights. [Binary hashes](live/binaries.sha256) identify the local builds.

On card 1, two synthetic prompts each produced 16 complete float32 logit vectors. For both, the [comparison](live/logits.txt) passed Ruby's single-token versus multi-column check with the experiment off and on. The 12,931,072 bytes per prompt also matched across the two runs, covering 6,465,536 float values in total.

On card 0, the coding replay used a 14-token prompt, 2,048-token context, greedy generation and a 256-token limit. Four launches per mode ran in reference, candidate, candidate, reference order. The generator reports decode separately from model loading and prefill. The card 1 logit check overlapped part of the DFlash run. The two measurements per configuration are a smoke test. They cannot establish production performance or general quality equivalence.

The [DFlash replay](live/dflash.csv) accepted 199 of 813 drafts over 57 passes each time. The reported rates were 60.0 and 59.6 tokens/s with Ruby and 59.9 and 60.0 with the experiment. That difference is smaller than the spread of the reference runs.

The [plain decode replay](live/plain.csv) measured 36.0 and 36.2 tokens/s with Ruby and 36.4 and 36.2 with the experiment. All eight output hashes, including the echoed prompt, matched [both unmodified upstream runs](live/upstream.sha256). The means of the rounded rates were 36.1 → 36.3 tokens/s for plain decode and 59.8 → 59.95 for DFlash.

## Decision

Keep the original engine. The GPU primitive passed the measured accuracy checks, but the small changes in generation rate do not establish an end-to-end gain. No 96K run with the candidate, multi-user load test or general model quality qualification was performed. No production service, model or firmware was changed.

The next experiment should measure and optimize multi-column verification at widths 8 and 16 for DFlash, then repeat the exact logit and draft acceptance checks. For long-context decode, the separate attention family consumed 41.55% of the 96K after-first trace. Qwen's measured hot path is different and requires its own reference comparison.
