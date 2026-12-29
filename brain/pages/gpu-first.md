---
id: gpu-first
title: Reusable MI50 optimizations
category: decision
status: active
created: "2026-12-28T23:16:52"
updated: "2026-12-29T02:35:02"
---

<!-- compiled_truth -->
Build around gfx906 and reusable operations. Use Qwen4 and Glimmer as initial reference workloads. Keep model-specific state, tokenization and draft methods in adapters. Establish a reproducible lab on [[mi50-host]] before investing in kernels. Target reusable HIP primitives with Ruby and GGML integration, retaining Lodestar as the deployment layer. See PLAN.md for sequencing.


## Timeline

- time: 2026-12-28T23:16:52
  kind: decision
  summary: "Created this page: Reusable MI50 optimizations"
  source: Owner planning discussion
  affects: [gpu-first]

- time: 2026-12-28T23:16:52
  kind: decision
  summary: Owner approved GPU-first plan and Phase 1 benchmarking.
  source: brain update-truth
  affects: [gpu-first]

- time: 2026-12-29T00:49:47
  kind: decision
  summary: Owner requires zero quality degradation from optimization. Keep the reference when fidelity is uncertain. Reject speed gains with quality regressions and investigate output drift before promotion.
  source: Owner direction during Phase 2
  affects: [gpu-first]

- time: 2026-12-29T01:13:39
  kind: decision
  summary: "Count reasoning against the full generation budget even for one-word follow-ups. The 256-token cap truncated every Glimmer replay acknowledgement. With the full budget the same reference answered all five correctly, using 327–480 tokens per follow-up. Treat truncation as failed evidence and rerun matched profiles."
  source: "Phase 2 Glimmer repository replay, results/phase2/README.md"
  affects: [gpu-first]

- time: 2026-12-29T01:31:09
  kind: decision
  summary: "Scope Ruby reuse by caller and deployment in Lodestar. Leave exact token comparison and model-specific RAM checkpoints inside the engine. Ruby 26383db2 only archives unscoped chats, so leave --chat-resume off and require full histories after eviction."
  source: "Phase 3 source review, docs/ruby-cache.md"
  affects: [gpu-first]

- time: 2026-12-29T01:53:58
  kind: decision
  summary: "Gate shared kernels on tensor layout and floating-point reduction order as well as device and shape. Ruby 26383db2 v4 Q4_K uses eight ordered wave sums on the tested layers. The vendored GGML MMVQ uses row weights and different scaling and summation, so it must retain its own fallback until independently matched."
  source: "Phase 4, kernels/README.md and Ruby gl_w4.h and vecdotq.cuh"
  affects: [gpu-first]

- time: 2026-12-29T02:23:54
  kind: decision
  summary: "Use a serving baseline as well as deterministic CLI checks before estimating speedups. Ruby 26383db2's Glimmer server already adapts verification, unlike the CLI. Verified Qwen4 prompt-copy gains concentrate on edits and do not transfer to unrelated generation. Gate by workload and retain upstream fallbacks."
  source: "MI50 impact experiments, results/impact/README.md"
  affects: [gpu-first]

- time: 2026-12-29T02:32:39
  kind: decision
  summary: "Use Ruby's public single-stream results as reproduction targets only. Qwen's 349 tok/s edit used the external 1207 Q8_0 head at depth 4. Phase 2 already tested that configuration and saved only 0.34% in mixed request time. Cross head settings with verified copy on identical work before attributing gains. Glimmer's public 144 tok/s rewrite used Q4_K_M versus our UD-Q4_K_XL. Never multiply unmatched speedups or claim parity from different tasks."
  source: "results/phase2/README.md, Ruby bench/2.2.2.md and README at 26383db2"
  affects: [gpu-first]

- time: 2026-12-29T02:34:10
  kind: decision
  summary: "Separate cold prefill, verified decode and session reuse. At Ruby 26383db2 Glimmer 96K uses staged Q4_K packing and k_mmq, while Qwen's direct k_mmq_sg requires Q8_0 v4. Test Glimmer packing plus GEMM together, retain the rocBLAS transposed layout, and measure whole requests. The current Qwen HTTP copy path is limited to one slot and at most 8192 prompt tokens."
  source: "docs/optimization-research.md, results/dec29/g96trace, kernels/qwen/http_build.py"
  affects: [gpu-first]

- time: 2026-12-29T02:35:02
  kind: decision
  summary: "Include untested optimization ideas in research for the team to evaluate. Label hypotheses separately from measurements, give a falsifiable trial and retain all fidelity gates for adoption."
  source: "User direction, 29 December 2026"
  affects: [gpu-first]
