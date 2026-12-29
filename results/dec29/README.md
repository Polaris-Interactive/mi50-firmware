# Q4 measurements on pol-ia-1 · 29 December 2026

Both 32 GiB MI50s ran at their existing 150 W caps. These are direct local tests with the Phase 1 runner. Qwen4 used card 0, Muse Glimmer used card 1 for the paired smoke and long runs. Some work ran concurrently on different cards. The clock, power and memory samples in each directory describe that card during measured inference. All four GGUF hashes matched the published Hugging Face checksums. The Glimmer pair was already on disk from the pilot.

Ruby 2.2.4 and llama.cpp 7b923e6 used the same files within each comparison. Qwen4 UD-Q4_K_XL used built-in MTP depth 2, Glimmer 1.5 30B UD-Q4_K_XL used the Q4_K_M DFlash-2 drafter with a maximum depth of 15. Both used temperature zero. Compare jobs by the hash of the input messages. Generated answers and follow-up lengths can differ across engines. Timings and sample counts are in each requests.jsonl and summary.csv.

**Recommendation.** Prefer Ruby for Qwen4 Q4. For Glimmer, keep both engines available until longer coding tasks have been graded. Test output budgets above 1,024 tokens and prioritize persistent prefix reuse. No deployment, power or firmware settings changed.

This directory contains [66 lab request measurements](summary.csv), including follow-ups and four instrumented requests, plus 15 pilot replay measurements. Peak sampled junction temperature was 86 °C. Both GPUs were released at the end.

## Qwen4 quantization replay

This uses the original pilot script and prompts, with the Q4 path selected explicitly. It is separate from the graded Phase 1 edit. We matched all 15 task indices, prompt and generated token counts against the prior Q5 run. Each row is the median of five 160-token outputs across three task types, with one agent. Model quality was not graded here. Q4 used its shipped tuning table and Q5 used Ruby's built-in choices, so this measures the deployed combinations.

| Prompt | Ruby Q5_K_M decode | Ruby Q4_K_XL decode | Change | Q5 → Q4 first token |
|---|---:|---:|---:|---:|
| Short | 148.31 | 162.20 | +9.4% | 0.11 → 0.09 s |
| 32k | 140.75 | 146.23 | +3.9% | 18.54 → 17.21 s |
| 96k | 132.46 | 144.86 | +9.4% | 56.91 → 52.92 s |

Decode rates are tokens/s. From the project root run `python3.11 pilot/summarize.py results/pilot/qr2full.jsonl results/pilot/qr2repeat.jsonl results/dec29/pilot/q4pilot.jsonl`.

## Short smoke tests

| Model | Task | llama.cpp tokens/s | Ruby tokens/s | Checks |
|---|---|---:|---:|---|
| Qwen4 | Code | 92.2 | 181.7 | Both passed |
| Qwen4 | Edit | 100.8 | 233.6 | Both passed |
| Qwen4 | Tool | 88.2 | 191.4 | Both passed |
| Qwen4 | Prose | 67.4 | 137.6 | Ungraded |
| Glimmer | Code | 33.6 | 90.4 | Both passed |
| Glimmer | Edit | 39.4 | 125.4 | Both truncated at 512 tokens |
| Glimmer | Tool | 33.4 | 95.2 | Both passed |
| Glimmer | Prose | 17.1 | 49.8 | Ungraded |

Each cell is one observation. The short smoke tests used output limits of 512 tokens. The tool check validates structured arguments without executing the tool. No conclusions about general coding ability follow from this sample. The server-side decode rate excludes prompt processing and queueing.

Glimmer passed the same short edit (identical input hash) when the output allowance increased to 2,048 tokens. Ruby generated 942 tokens at 115.4 tokens/s, llama.cpp generated 909 at 39.8. See `gretry`. A separate preliminary retry, `gedit`, changed the case ID and is excluded from that comparison.

## Long edit and cache check

One request per engine, 1,024-token limit. The task was an exact edit of a Python function after a synthetic log. Both engines received identical input messages for each model. The output counts include reasoning. Energy is sampled GPU energy for the first request and its follow-up together. It excludes warm-up and CPU power.

| Model | Engine | Prompt tokens | First token | Decode tokens/s | Output tokens | Edit passed | GPU kJ |
|---|---|---:|---:|---:|---:|---|---:|
| Qwen4 | llama.cpp | 98,520 | 134.62 s | 73.07 | 168 | Yes | 20.42 |
| Qwen4 | Ruby | 98,520 | 52.62 s | 190.32 | 135 | Yes | 7.93 |
| Glimmer | llama.cpp | 98,570 | 605.82 s | 34.98 | 797 | Yes | 92.97 |
| Glimmer | Ruby | 98,570 | 542.95 s | 47.31 | 1,024 | No, truncated | 84.27 |

In a separate [retry](g96retry-ruby/requests.jsonl), Ruby passed the identical Glimmer edit with a 4,096-token allowance. It stopped at 1,041 tokens, 17 beyond the original cap, after 542.48 seconds to first token and 48.04 tokens/s during generation. The original 1,024-token result remains in the matched comparison.

For Qwen4, Ruby was 2.60× faster at generation with 61% less GPU energy on the measured pair. The speedup is task-dependent. For Glimmer, 1.35× faster generation did not translate into a successful edit at the same limit. Its ~9-minute cold prefill dominates elapsed time.

| Model | Engine | Follow-up first token | Reused tokens |
|---|---|---:|---:|
| Qwen4 | llama.cpp | 0.29 s | 98,687 |
| Qwen4 | Ruby | 0.08 s | 98,655 |
| Glimmer | llama.cpp | 0.81 s | 99,367 |
| Glimmer | Ruby | 0.60 s | 99,594 |

The runner appended each engine's own response and a brief follow-up. Cache reuse was measured directly, including when a previous reply truncated. It does not imply a successful answer. The follow-ups had a 16-token limit.

## Concurrency

Ruby Qwen4 Q4, six slots with 12,288 tokens each on card 0. Each client generated 160 tokens of prose from a fresh prompt. One synchronized batch per combination. Aggregate rate includes queue and prefill time. Per-client decode rate excludes them.

| Prompt | Clients | Median decode per client | Aggregate output tokens/s | Median first token | Last first token |
|---|---:|---:|---:|---:|---:|
| Short | 1 | 160.78 | 149.11 | 0.08 s | 0.08 s |
| Short | 3 | 78.94 | 207.58 | 0.24 s | 0.39 s |
| Short | 6 | 51.15 | 261.54 | 0.44 s | 0.80 s |
| 8k | 1 | 159.44 | 31.66 | 4.05 s | 4.05 s |
| 8k | 3 | 93.12 | 33.58 | 8.74 s | 13.39 s |
| 8k | 6 | 86.14 | 33.59 | 15.77 s | 27.54 s |

For cold 8k inputs, six clients produced essentially the same aggregate throughput as three and doubled the wait for the last client. Test session reuse before raising concurrency. No evidence here establishes six simultaneous 96k contexts.

## Profiling method

The separate `*trace` directories contain compressed rocprofv3 dispatch CSVs. The timing comparisons above exclude these runs. Use `python3.11 -m lab.profile kernels PATH/kernels.csv.gz --request PATH/requests.jsonl --phase before-first` to reproduce a phase ranking. The local monotonic clock and ROCm timestamps overlap. Durations are clipped to the client request, then split at the first streamed output. This is an approximate phase boundary. Dispatch times can overlap, so the percentages describe the sum of dispatch durations. The profiler logs SIGTERM during intentional server shutdown after writing the CSV. Short traces use a 64-token prose request, long traces use the 96k edit. Traces ran on card 0.

| Trace | Before first output | After first output |
|---|---|---|
| Qwen short | k_mmqk_share 27.6%, k_mmq_pf 17.3% | k_mv_fastn 26.1%, k_hcfn 16.7% |
| Qwen 96k | k_mmq_sg 24.0%, k_mmqk_share 23.7% | k_mv_fastn 20.9%, k_q4_gu 16.0% |
| Glimmer short | k_mmq 61.7%, k_q8w 16.9% | k_gl_w4 82.0%, k_gl_mix_row 5.8% |
| Glimmer 96k | k_mmq 47.7%, k_gl_softmax_tile 10.0% | k_gl_w4 46.2%, k_gl_attn 41.6% |

Rows combine all template variants of each function, using the percentages in before-first.csv and after-first.csv. The raw Glimmer 96k trace is 608 MiB and stays on mi50 in `~/mi50-speed/runs/dec29/` at the relative path in [trace.sha256](g96trace/trace.sha256). The remaining traces are archived as kernels.csv.gz.

First tuning experiment: benchmark the quantized matrix multiplication shapes from Glimmer's k_mmq and Qwen's k_mmq_sg and k_mmqk_share. Validate numerical agreement and cold time to first token on both engines before considering a shared implementation. Kernel names alone do not establish that the layouts or quantization schemes are interchangeable. For repeated cached Glimmer requests, profile k_gl_attn and k_gl_w4 separately.
