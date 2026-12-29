# Phase 3 · Ruby sessions on two MI50s

29 December 2026 · Ruby 26383db2 · Q4 weights · F16 KV · evaluation only

Two slots preserved both coding conversations when requests alternated. Keep these profiles opt-in. The sample is small, reasoning changed after one-slot eviction, and Qwen has little spare VRAM.

## Coding replay

Each row compares one and two slots on the same GPU. The two clients alternate serially (A1 B1 A2 B2). TTFT is median time to first token across just the two follow-ups. Total is elapsed request time for all four turns including cold prompts and generation, excluding server startup. Cached tokens are summed over the follow-ups.

| Model | Input depth | TTFT, 1 → 2 slots | Total, 1 → 2 slots | Cached tokens, 1 → 2 slots |
|---|---|---:|---:|---:|
| Qwen4 | Short | 0.400 → 0.112 s | 8.03 → 7.58 s | 0 → 1,505 |
| Glimmer 1.5 | Short | 4.259 → 0.394 s | 30.58 → 22.20 s | 0 → 2,122 |
| Qwen4 | ~8K | 4.287 → 0.076 s | 20.87 → 12.43 s | 0 → 17,187 |
| Glimmer 1.5 | ~8K | 39.018 → 0.684 s | 185.11 → 110.84 s | 0 → 19,562 |

The grouped control (A1 A2 B1 B2) achieved the same cache counts with either slot count. All 64 turns passed grading. All 32 paired requests and final answers matched across slot counts. Six interleaved follow-ups differed in reasoning between slot counts. In every case the two-slot response matched the grouped control and the one-slot response differed. The replay now exits with a failure on full-response drift. This screen cannot establish zero quality loss across workloads.

Short runs allocated 16,384 tokens per slot. The longer runs allocated 114,688 for Qwen and 106,496 for Glimmer. Two-slot peak sampled usage was 33.67 GB for Qwen and 21.61 GB for Glimmer out of 34.34 GB each. Peak junction temperatures were 71°C and 85°C respectively. Simultaneous generation and full-length contexts remain unqualified. The [summary](summary.csv) includes both orders. Raw [short](short/) and [long](long/) runs include fingerprints and launch manifests.

## Isolation and admission

The [gateway tests](isolation/) used the Go gateway, TLS node client and Beacon proxy against authenticated Ruby with a test deployment store. An identical second request reused 904/905 tokens on Qwen and 1,034/1,035 on Glimmer. A different API key with the same session label reused zero tokens on both. These six requests tested routing only. Adaptive admission was covered by Go tests. Concurrent overload through a live deployment still needs testing.

## Tool branch and reset

The [two-slot probe](checkpoints/) extended a tool conversation with a long log, replayed the initial prompt and then requested a reset. Zero host budget still permits live KV and device checkpoints.

| Model | Host budget | Rewind tokens reused | Rewind TTFT | Reset tokens reused |
|---|---:|---:|---:|---:|
| Qwen4 | 0 MiB | 1,174 | 0.010 s | 0 |
| Qwen4 | 4,096 MiB | 1,174 | 0.011 s | 0 |
| Glimmer | 0 MiB | 0 | 6.589 s | 0 |
| Glimmer | 4,096 MiB | 0 | 6.646 s | 0 |

All 16 tool calls passed. Full response fingerprints matched across budgets at each stage. Neither two-slot run demonstrated an incremental benefit from host RAM.

The [single-slot Glimmer control](single-checkpoint/glimmer/) recovered 0 tokens with zero host budget and 1,712 of 1,713 tokens with 4,096 MiB. Rewind TTFT fell from 6.604 to 0.140 seconds. All eight tool calls passed with identical responses across budgets. The checkpoint and isolation runs used 16,384 tokens per slot.

With [two slots and G9_GL_SLOT_KEEP=0](keep-checkpoint/glimmer/), Glimmer favored the longest reusable prefix. Rewind improved from 6.621 seconds with zero host budget to 0.140 seconds with 4,096 MiB and 1,712 cached tokens. All eight tool calls passed. Request and response hashes matched both previous Glimmer probes stage by stage. Explicit reset reused zero tokens. This setting remains lab-only until its effect on competing sessions is measured.

## Promotion decision

All four cross-slot comparisons exited with code 2 because of the reasoning changes. Repeat with representative repositories, simultaneous requests, sustained pressure and longer prompts before promotion. Measure the effect of the Glimmer setting on other conversations. The [engine review](../../docs/ruby-cache.md) explains why the unscoped archive stays disabled. Scoped restoration after eviction remains open.

See the [replay commands](../../lab/SESSIONS.md) and [opt-in deployment guide](../../lodestar/SESSIONS.md).
