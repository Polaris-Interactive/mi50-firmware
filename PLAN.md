# GPU-first roadmap

Build around the AMD gfx906 instruction set and measured operation shapes. Treat Qwen4 and Muse Glimmer as the first workloads. Keep Lodestar responsible for routing, authentication and deployments, with Ruby and llama.cpp providing production inference and fallbacks. Changing a model should require a new profile and validation, with new kernels only for missing or slow operations.

## 1. Reproducible performance lab

**Status, 28 December 2026.** [Lab](lab/README.md) implemented and tested locally and on the host. Both cards returned passive telemetry. The next checkpoint is a managed inference smoke test on a free GPU, then a short profiler trace. No live model qualification yet with this harness. Existing workloads hold both cards and Lodestar is installing Qwen4 Q4. The [pilot](results/phase1-pilot.csv) remains the reference until those runs finish.

- Preserve the original [pilot](BENCHMARKS.md) and its raw data. The Qwen4 pilot used Q5, Glimmer Q4.
- Run the same workload through a direct OpenAI-compatible endpoint or Lodestar. Capture provenance, real token counts, cold and follow-up latency, generation and prefill rates, speculative acceptance when reported, errors, task success and concurrent throughput.
- Collect timestamped GPU, memory, temperature, clock and power samples. Report measured joules per output token for the whole workload, including prefill. Keep hardware counter profiling separate from timing. Unsupported sensors remain unknown.
- Smoke test first. Then compare Q4 on both engines, speculation off and on. Sweep short, 8k, 32k, 64k, 96k and 128k inputs with 1, 3 and 6 clients where capacity permits. Use five repeated trials, record prompt lengths and cache hits, and separate queued clients from genuine parallel slots.
- Exit criteria for the harness are offline integration tests, reproducible reports and a host verification. Model qualification is tracked separately. A configuration qualifies only after matched runs, quality checks, thermal checks and a realistic coding task replay. No production changes during benchmarking.

## 2. Establish tuned reference configurations

Pin engine revisions, GGUF checksums, context, power cap and draft files. Search draft depth, batch size, cache precision and slot count within memory limits. Compare Qwen MTP heads separately and Glimmer DFlash depths 4, 8 and 15. Check applicable upstream patches before writing replacements. Store winning profiles by hardware, engine revision, tensor shape, type and workload. Revalidate at model or driver change. Reject regressions in quality, stability or tail latency. Do not select solely on short decode speed.

## 3. Lodestar integration and cache reuse

Expose backend capabilities, queue and prefix reuse metrics. Evaluate session placement, checkpoint restore and RAM budgets before adding persistent storage. Isolate tenants and invalidate state on model, tokenizer, template or adapter changes. Keep recurrent and sliding-window state model-specific. Compare time to finish full agent tasks, including cold starts, tool calls and competing sessions.

## 4. Shared GPU primitives

Profile representative workloads. Rank kernels by total time, frequency, memory traffic and potential impact on end-to-end latency. Choose one measured bottleneck. Start a standalone HIP library with correctness tests against CPU and engine reference outputs. Integrate first through one adapter, then the other where tensor layouts permit. Candidates include quantized GEMV/GEMM, attention, fused operations, grouped experts and draft verification. Maintain the upstream fallback for unsupported shapes and devices.

## 5. Adaptive execution and portability

Optimize accepted tokens per second under mixed traffic. Evaluate dynamic batching, draft depth and cached prefix scheduling. Keep ISA-specific tuning separate from model logic. Test an additional model before declaring an optimization reusable. Only explore supported power settings after establishing a stable baseline, thermal headroom and explicit approval. Firmware changes are outside this plan.

## Decision rule

For a deployment switch, target at least 1.5× decode at 96k with verified cache and tools, acceptable task quality and no unacceptable first-token or queue penalty. Keep both options at 1.3–1.5×. Below that, profile before further investment. These are selection criteria, not promised gains. All earlier target speeds are hypotheses.
