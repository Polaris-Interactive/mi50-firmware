# GPU-first roadmap

Build around the AMD gfx906 instruction set and measured operation shapes. Treat Qwen4 and Muse Glimmer as the first workloads. Keep Lodestar responsible for routing, authentication and deployments, with Ruby and llama.cpp providing production inference and fallbacks. Changing a model should require a new profile and validation, with new kernels only for missing or slow operations.

**Quality applies to every phase.** Keep the deployed reference whenever fidelity is uncertain. Compare identical inputs and full responses at temperature zero, including reasoning, structured tools and follow-ups. Investigate every difference before promotion. Reject any loss of correctness, context capacity or stability, even with faster inference. Repeat realistic repository tasks and review open-ended answers before deployment. For future kernels compare outputs against the original implementation at the tensor and logit level as well. A passing sample cannot prove quality on unseen inputs.

## 1. Reproducible performance lab

**Status, 29 December 2026.** [Lab](lab/README.md) verified on both MI50s with Ruby and llama.cpp. [Q4 measurements and kernel traces](results/dec29/README.md) cover matched requests, cache reuse, energy and concurrency. The Q4 replay also makes the [pilot](results/pilot/phase1-pilot.csv) useful for a Q5 comparison. No production switch was made.

- Preserve the original [pilot](BENCHMARKS.md) and its raw data. The Qwen4 pilot used Q5, Glimmer Q4.
- Run the same workload through a direct OpenAI-compatible endpoint or Lodestar. Capture provenance, real token counts, cold and follow-up latency, generation and prefill rates, speculative acceptance when reported, errors, task success and concurrent throughput.
- Collect timestamped GPU, memory, temperature, clock and power samples. Report measured joules per output token for the whole workload, including prefill. Keep hardware counter profiling separate from timing. Unsupported sensors remain unknown.
- Smoke test first. Then compare Q4 on both engines, speculation off and on. Sweep short, 8k, 32k, 64k, 96k and 128k inputs with 1, 3 and 6 clients where capacity permits. Use five repeated trials, record prompt lengths and cache hits, and separate queued clients from genuine parallel slots.
- Exit criteria for the harness are offline integration tests, reproducible reports and a host verification. Model qualification is tracked separately. A configuration qualifies only after matched runs, quality checks, thermal checks and a realistic coding task replay. No production changes during benchmarking.

## 2. Establish tuned reference configurations

**Status, 29 December 2026.** The [campaign runner and quality checks](lab/tuning/README.md) support both Q4 profiles. The [first campaign](results/phase2/README.md) compares Ruby settings on both cards. Keep current references pending qualification. The [upstream review](docs/ruby.md) covers existing patches and constraints on the knobs under test.

Pin engine revisions, GGUF checksums, context, power cap and draft files. Search draft depth, batch size, cache precision and slot count within memory limits. Compare Qwen MTP heads separately and Glimmer DFlash depths 4, 8 and 15. Check applicable upstream patches before writing replacements. Store winning profiles by hardware, engine revision, tensor shape, type and workload. Revalidate at model or driver change. Reject regressions in quality, stability or tail latency. Do not select solely on short decode speed.

## 3. Lodestar integration and cache reuse

**Status, 29 December 2026.** Implemented opt-in Ruby session scoping and adaptive admission in the sibling Lodestar checkout. [Two-session tests](results/phase3/README.md) compare slot counts, branch rewind, explicit reset and cross-key isolation. [Evaluation profiles](lodestar/SESSIONS.md) keep F16 KV and use engine-local checkpoints. The pinned engine's conversation archive covers unscoped traffic only. Full session restoration across eviction remains open. Production and long-context qualification remain separate.

Expose backend capabilities, queue and prefix reuse metrics. Evaluate session placement, checkpoint restore and RAM budgets before adding persistent storage. Isolate tenants and invalidate state on model, tokenizer, template or adapter changes. Keep recurrent and sliding-window state model-specific. Compare time to finish full agent tasks, including cold starts, tool calls and competing sessions.

## 4. Shared GPU primitives

**Status, 29 December 2026.** [Ranked four traces](results/phase4/rank.md). Built a [standalone gfx906 Q4_K primitive](kernels/README.md) with a private Ruby adapter. [Results and promotion decision](results/phase4/README.md) cover both MI50s. GGML requires a separate implementation because its layout and arithmetic differ. Production remains on the original engines.

Profile representative workloads. Rank kernels by total time, frequency, memory traffic and potential impact on end-to-end latency. Choose one measured bottleneck. Start a standalone HIP library with correctness tests against CPU and engine reference outputs. Integrate first through one adapter, then the other where tensor layouts permit. Candidates include quantized GEMV/GEMM, attention, fused operations, grouped experts and draft verification. Maintain the upstream fallback for unsupported shapes and devices.

**Follow-up.** [Multi-column verification and copy proposals](results/impact/README.md) produced measurable gains on both models. The HTTP comparison uses Ruby's adaptive verifier and MTP2 controls. Preserve original paths until longer runs, concurrency, and production integration are qualified.

## 5. Adaptive execution and portability

Start with the [public comparison protocol](docs/public-benchmarks.md) and [ranked experiments](docs/optimization-research.md). Cross verified copying with both Qwen head configurations. Profile Glimmer packing and matrix multiplication together for cold prompts. Test session reuse separately. Keep untested ideas available for exploration and require measured evidence for promotion.

Optimize accepted tokens per second under mixed traffic. Evaluate dynamic batching, draft depth and cached prefix scheduling. Keep ISA-specific tuning separate from model logic. Test an additional model before declaring an optimization reusable. Only explore supported power settings after establishing a stable baseline, thermal headroom and explicit approval. Firmware changes are outside this plan.

## Decision rule

For a deployment switch, target at least 1.5× decode at 96k with verified cache and tools, acceptable task quality and no unacceptable first-token or queue penalty. Keep both options at 1.3–1.5×. Below that, profile before further investment. These are selection criteria, not promised gains. All earlier target speeds are hypotheses.
