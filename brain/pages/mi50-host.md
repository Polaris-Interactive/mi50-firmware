---
id: mi50-host
title: Dual MI50 host
category: reference
status: active
created: "2026-12-28T22:05:15"
updated: "2026-12-29T00:45:39"
---

<!-- compiled_truth -->
The host called pol-ai-1 by the owner reports hostname pol-ia-1. The local SSH alias mi50 reaches it over the VPN. Parallax secrets are service credentials. The SSH identity is configured separately. Both discrete cards were identified by amdgpu as Radeon Instinct MI50 32GB at PCI addresses 03:00.0 and 08:00.0 with baseline VBIOS 113-D1631711-100. The Cezanne display device is integrated.


## Timeline

- time: 2026-12-28T22:05:15
  kind: decision
  summary: "Created this page: Dual MI50 host"
  source: User and live SSH inventory
  affects: [mi50-host]

- time: 2026-12-28T22:05:15
  kind: decision
  summary: Record verified host naming and dual-card baseline for future firmware comparisons.
  source: brain update-truth
  affects: [mi50-host]

- time: 2026-12-28T22:52:40
  kind: evidence
  summary: "The 150 W single-MI50 Qwen4 UD-Q5_K_M test with MTP depth 2 and a matched 98,438-token prompt yielded 132.46 tok/s on Ruby 2.2.4 and 64.44 on llama.cpp 7b923e6. Both reused 82,023 cached tokens and formatted a valid tool call. This is a single paired test, with no production switch or three-agent long-context validation."
  source: BENCHMARKS.md
  affects: [mi50-host]

- time: 2026-12-28T23:06:07
  kind: evidence
  summary: "Muse Glimmer 1.5 UD-Q4_K_XL with DFlash-2 at 98,495 tokens reached 51.94 tok/s on Ruby versus 29.20 on llama.cpp. Cold first-token latency remained 542.52 versus 603.52 seconds. Single paired test on separate MI50s. Only a short cache check was completed for Glimmer."
  source: BENCHMARKS.md
  affects: [mi50-host]

- time: 2026-12-29T00:25:16
  kind: evidence
  summary: "Ruby 2.2.4 MTP depth 2 on the original 160-token pilot workload at 150 W gave Qwen4 UD-Q4_K_XL 162.20/146.23/144.86 tokens/s for short/32k/96k versus Q5_K_M 148.31/140.75/132.46. Five matched tasks per depth, different runs. Q4 is 9.4% faster at 96k. This is not a quality comparison."
  source: results/dec29/pilot/q4pilot.jsonl
  affects: [mi50-host]

- time: 2026-12-29T00:45:39
  kind: evidence
  summary: "On the Phase 1 single 96k edit, both Qwen4 Q4 engines passed. Ruby achieved 190.32 vs 73.07 tok/s. Glimmer Q4 Ruby truncated at 1,024, passed at 1,041 with a larger allowance, and reused its 96k prefix. All four short and long profiler captures succeeded. Qwen6-slot cold 8k aggregate throughput plateaued at three clients. See the report before extrapolating."
  source: results/dec29/README.md
  affects: [mi50-host]
