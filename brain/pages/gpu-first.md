---
id: gpu-first
title: Reusable MI50 optimizations
category: decision
status: active
created: "2026-12-28T23:16:52"
updated: "2026-12-28T23:16:52"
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
