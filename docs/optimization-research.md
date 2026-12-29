# What to optimize next on two MI50s

29 December 2026 · Research and test proposals · Ruby 26383db2

The best experiment depends on what the user waits for. Keep one model on each card as the service control. The [public results](public-benchmarks.md) and [local HTTP trials](../results/impact/README.md) answer different questions. No new GPU timings were collected for this review.

## First experiments, in order

| Priority | User workload | First comparison | Main decision metric |
|---|---|---|---|
| 1 | Short Qwen edits | Two MTP configurations × verified prompt copy off/on | Seconds per correct edit and fallback cost on fresh code |
| 2 | Repeated coding sessions | One slot vs two with identical interleaving and a grouped control | Follow-up time to first token, memory and full response equality |
| 3 | Cold Glimmer repositories | Reuse packed weights across adjacent prefill chunks for one projection | Combined packing and matrix time, then cold request time |
| 4 | Glimmer generation | Choose verification width by measured cost per committed token | Time per output token by context bucket |
| 5 | Cold Qwen repositories | Tune the two main prompt kernels independently by shape | Time to first token and joules per prompt |

The order favors cheap, informative tests. For workloads dominated by one-off long inputs, start at 3 or 5. Gather a traffic histogram before estimating fleet gains.

## General techniques applied to this stack

**Choose drafts by cost.** [Speculative decoding](https://proceedings.mlr.press/v202/leviathan23a.html) separates proposing from verification. [Dynamic lookahead](https://arxiv.org/abs/2405.04304) and [edit-oriented speculation](https://arxiv.org/abs/2506.02780) suggest choosing how much to draft and when to reuse source spans. Ruby already adapts its server drafts. Compare against that controller. For each cycle log proposal source, offered length, accepted prefix, committed tokens including corrections, draft time, verification time and state repair. Rank policies by summed cycle time divided by total committed tokens. A longer draft can raise acceptance counts while slowing the request. Keep target verification and all state updates. Greedy equality cannot qualify sampling.

**Reuse exact prefixes.** [SGLang](https://arxiv.org/abs/2312.07104) motivates routing by shared prefixes. [Our 8K interleaved replay](../results/phase3/README.md) reduced median follow-up TTFT from 4.287 to 0.076 s on Qwen and 39.018 to 0.684 s on Glimmer. Only two follow-ups per cell were timed. Six paired turns across the replay changed reasoning. Preserve tenant and session boundaries, exact token prefixes, model, template, adapter and position state. Check eviction, cancellation, reset and token mismatches against isolated replay. Keep the [unscoped archive disabled](ruby-cache.md).

**Control queue delays.** [Sarathi-Serve](https://arxiv.org/abs/2403.02310) motivates chunking long prompts around active generation. Replay one 32K arrival during a short stream, then three clients, with the current scheduler as control. Sweep 512, 1,024 and 2,048 tokens per chunk where supported. Verify from a timeline that the scheduler actually yields between chunks. Measure worst inter-token gap, p95 TTFT, total throughput and cold latency. More chunks can repeat weight preparation. Single-slot Qwen copy currently bypasses multi-slot execution.

## What the hardware and traces change

[AMD's specifications](https://rocm.docs.amd.com/en/latest/reference/gpu-specs.html) identify GCN5.1 gfx906 with 60 compute units and 64-lane waves per MI50. Use the [gfx906 instruction reference](https://releases.llvm.org/20.1.0/docs/AMDGPU/AMDGPUAsmGFX906.html) and inspect emitted ISA for packed integer dot products, loads, waits and scratch spills. Check [GCN memory coalescing](https://gpuopen.com/learn/gcn-memory-coalescing/) before widening vector loads. Sweep workgroup size only when the reduction order can be preserved. Larger tiles can reuse data but consume more registers and local data share (LDS). Our [counter sample](../results/phase4/traffic.csv) shows FFN down falling from 88 to 48 vector registers with nearly unchanged bytes fetched. [Generation barely moved](../results/phase4/README.md). Register count alone is a poor selection metric.

These [dispatch rankings](../results/phase4/rank.md) are from individual profiled requests on card 0. Before and after first streamed output approximate prefill and decode. Times can overlap. The following estimates assume every saved millisecond lies on the critical path and other work stays fixed.

| Cold 96K request | Summed dispatch time before first output | If those kernels take 10% less time |
|---|---:|---:|
| Glimmer weight packing + matrix multiply | 39.93 + 276.93 s | 31.69 s saved, about 5.6% of request |
| Glimmer probability transpose alone | 50.03 s | 5.00 s saved, about 0.9% |
| Qwen two leading prompt kernels | 12.42 + 12.29 s | 2.47 s saved, about 4.7% |

These are sensitivity calculations, not measured savings. Check unprofiled wall time. Do not sum estimates across overlapping changes.

### Glimmer prefill

The [96K CSV](../results/dec29/g96trace/before-first.csv) records 80,288 staged `k_q8w` calls and 40,144 `k_mmq<1,true,false>` calls, together 54.59% of pre-output dispatch time. The counts alone cannot pair calls. [Ruby's direct path](https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/src/kernels/gemm.hip#L1414-L1424) requires Q8_0 v4 layout. A Q4_K model needs its own packing analysis.

1. Log matrix identity, layout, shape, chunk number, packed byte count and scales. Determine whether identical packed rows recur and how far apart. If the working set cannot fit alongside the full F16 cache, skip persistent packing.
2. Trial a bounded cache for one frequently reused weight. Compare expanded bytes and scales exactly. Track hits, extra VRAM and copy traffic. Invalidate on model or layout change. Keep scratch storage separate from live cache state.
3. If reuse is too sparse, generate packed tiles inside the consuming kernel. Preserve every intermediate rounding step and accumulation order. Compare unpack cost, LDS conflicts, spills and total pair time against staged Ruby. Faster packing can still lose if it slows the larger multiplication.

### Glimmer attention and verification

[FlashAttention](https://arxiv.org/abs/2205.14135) motivates reducing intermediate memory traffic. [Ruby already tiles online softmax](https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/src/models/muse-glimmer/glimmer.hip#L1562-L1643) and transposes probabilities to select a rocBLAS layout. Test a softmax output tile written in the desired orientation to a separate safe buffer. Preserve FP16 rounding and mask handling. Avoid overwriting scores still being read. Compare softmax, transpose and both matrix calls together. Check partial tiles and causal boundaries.

For [short prose](../results/dec29/gtrace/after-first.csv), widths 16 and 8 of the eight-wave W4 kernel together account for 55.33% of post-output dispatch time. At [96K](../results/dec29/g96trace/after-first.csv), attention alone accounts for 41.55%. Retune after the paired-column change. Compare adaptive Ruby against the candidate at 7 and 15 draft caps, logging actual widths. Separate cold prefill from steady generation. Preserve the existing attention fallback when reuse would change arithmetic.

### Qwen prompt and expert paths

[The upstream scalar-register kernel](https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/src/kernels/mmq_sg.inc) already shares activations without LDS. Its comments describe 190 W experiments. At our 150 W cap, replay observed shapes with default ordering and smaller or larger row groups. Compare achieved clocks and energy. Keep [shared quantized products](https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/src/kernels/mv_share.hip) separate. For small expert batches collect tokens per expert and active workgroups before considering grouping. Reorder independent work only, preserve expert selection and combine results in original order.

## Untested ideas for the lab

These are hypotheses for this stack. The papers motivate mechanisms, and any speedups need independent measurement on gfx906.

| Idea | Smallest useful test | Stop or redesign if |
|---|---|---|
| Long-document copy index | First run a shadow index over 32K and 96K prompts. Compare a bounded rolling suffix table with the current 8K guard. Verify exact source tokens after hash matches. Measure useful span length and CPU cost before enabling proposals. | Indexing costs more time than the verification cycles it could save. |
| Local suffix learning | Inspired by [SuffixDecoding](https://arxiv.org/abs/2411.04975), index generated text within one request as well as the prompt. Replay repeated JSON and test boilerplate. Clear on cancellation. | Repetition is too scarce or fresh-code latency rises. |
| Two competing continuations | Following [Sequoia](https://arxiv.org/abs/2402.12374), first log where copy and MTP disagree. Offline, count correct alternate branches. Only then try a two-leaf verifier with isolated branch state. | Extra accepted tokens cannot cover the measured cost of wider verification, or rollback changes logits. |
| Shared-prefix attention across concurrent requests | Following [Hydragen](https://arxiv.org/abs/2402.05099), test two same-owner sessions with a long common prefix. Start with shared reads and independent reductions in the original order. | Prefixes are short, state ownership is ambiguous or numerical results drift. |
| Clock-aware tile choice | At fixed power, alternate two equivalent schedules on each card after warm-up. Select a static winner by shape only if it survives sustained load. | Thermal variation reverses the ranking or energy per correct response rises. |
| Overlap packing with computation | Double-buffer one projection on a private stream with explicit events. Profile simultaneous traffic and compare with serialized execution. | Both stages compete for bandwidth, synchronization dominates or context capacity falls. |
| Split drafter and verifier across cards | Only when the second model is idle and memory permits, measure the actual peer-transfer and synchronization cost for draft state. Simulate the break-even point before implementing a split. | The critical path is serial, transfers exceed saved work or keeping both models available is more valuable. |

## Qualification

Use the [lab](../lab/README.md) with unchanged weights, F16 KV, existing power limits and the original engine available as fallback. Separate screen runs from held-out evaluation. Alternate order within card and repeat on both. Count cold and warm runs separately. Retain profiler traces outside timing runs. Record correct completions, failures, retries, actual cache hits, context capacity, energy and latency distribution. Report paired differences with sample counts. A handful of repeats cannot characterize tail latency.

Require bitwise checks on changed primitives, target logits and committed state, then full output, reasoning, tool and follow-up checks. Compare to the reference and an independent correctness grader. Stop promotion on unexplained divergence, quality loss or instability. Keep failures even when both versions fail. No changes to quantization, KV precision, token pruning, expert pruning or power limits are assumed. Follow the [deployment criteria](../PLAN.md#decision-rule).
