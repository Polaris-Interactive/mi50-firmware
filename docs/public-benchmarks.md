# Public MI50 results and reproduction plan

29 December 2026 · Single stream on one 32 GB MI50 at 150 W · Generated tokens per second

These are the fastest task examples found in the reviewed sources. They establish useful comparison points. Neither the search nor the local results establish a world record.

| Published configuration | Task | Decode tok/s |
|---|---|---:|
| [Ruby 2.2.2, Qwen4 35B A3B UD-Q4_K_XL](https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/bench/2.2.2.md) | Rewrite | 349.0 |
| Same | Code / tools / JSON | 233.1 / 230.2 / 246.4 |
| Same | Chat / maths | 172.0 / 275.2 |
| Same | Six tasks combined | 256.5 |
| [Ruby 2.2.3, Glimmer 1.5 30B Q4_K_M with DFlash-2](https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/README.md#models) | Rewrite / prose | 144 / 36.8 |
| Same | Six tasks, up to 400 tokens each | 58.9 |

The [llama.cpp translation report](https://github.com/ggml-org/llama.cpp/discussions/34026) reached about 365 tok/s across parallel jobs. Keep aggregate capacity separate from one person's generation rate. The [Glimmer community survey](https://github.com/lifeidle/muse-glimmer-1.5-30b-benchmarks/blob/main/assets/BENCHMARKS.md) also lists other quantizations, multi-device systems and a custom MI50 INT4 implementation. Compare hardware count, workload and output budget before using those rows.

## What changes our interpretation

- **Qwen.** The public run used one slot, a 147,456-token capacity and the separate 1207 Q8_0 head at depth 4. Capacity gives no evidence that the prompt filled the context. Our [Phase 2 run](../results/phase2/README.md#repeated-qwen4-comparison) already compared that head configuration with built-in depth 2 on 50 paired requests. Total time fell from 84.59 to 84.30 seconds (0.34%). Both passed 47/50 with matching fingerprints. Short code and edit p95 worsened. Head, depth and draft policy can change together.
- **Copy interaction.** [Our HTTP trial](../results/impact/README.md) measured 231.3 → 304.2 on repeated Python edits with built-in MTP2 and 179.8 → 178.6 on fresh code. Multiplying 349 by 1.315 to predict 459 assumes independent gains across different prompts and controls. Both methods propose tokens for the same positions. Discard that forecast.
- **Glimmer.** Our target was UD-Q4_K_XL. Q4_K_M was our drafter. [Two revision requests](../results/impact/glimmer/summary.csv) reached 144.42 with one failed grade. Eight requests reached 129.83 with two failed grades shared with Ruby. Neither result establishes parity with the public rewrite or a speedup over 58.9. Keep production weights fixed in all optimization comparisons.

## Reproduction checklist

1. Preserve a historical arm using the published release and a separate local control using 26383db2. Pin base and draft hashes, engine build, template, effective settings from startup, context capacity, power and actual prompt lengths. Record missing artifacts. Treat substitutions as partial reproductions.
2. Follow [Ruby bench6.py](https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/bench/bench6.py) for Qwen. Freeze the rendered French requests, including the first 170 lines of the host Python standard library file chosen by the script. Save the input hash and Python version. Use temperature zero, preserve thinking on maths, warm up once and report the second of two passes. Repeat in two fresh servers. Sum output tokens divided by summed decode seconds. Preserve individual rates and wall times. Check the historical script against the pinned copy. Glimmer's published 400-token cap differs from this script. Obtain matching prompts and drafter before claiming replication.
3. On the local build run built-in depth 2 and external 1207 auto, each with HTTP copy disabled and enabled. Check [gap and vocabulary](ruby.md) and log actual copy activations. For attribution add external depth 2 with matched gap and vocabulary, then vary depth alone. Compare each enabled run to its own disabled control. Reverse order and repeat across both cards sequentially.
4. The [HTTP guard](../kernels/qwen/http_build.py) requires a single slot, positive MTP depth, at most 8,192 input tokens, greedy text without penalties, images or grammar. Count bypasses separately. A 96K run currently tests fallback. Score held-out repositories, fresh code, tools and prose separately. Report full response equality, correctness, TTFT, p95 and joules alongside decode. Apply the [quality gates](../PLAN.md) even when upstream answers fail.
