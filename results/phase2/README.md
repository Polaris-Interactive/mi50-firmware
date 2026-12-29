# Phase 2 · Q4 on the two MI50s

**Decision.** Retain Ruby's built-in Qwen4 MTP head at depth 2 and Glimmer DFlash-2 at depth 15, with F16 KV and one slot. These remain references. No candidate has qualified for production. No Lodestar, firmware or power settings changed.

The 35 runs contain 436 measured requests. Peak sampled junction temperature was 88 °C. Both cards returned to idle. The [CSV](summary.csv) lists every configuration with measurements and reasons for rejection. The [tuning guide](../../lab/tuning/README.md) explains the selection rules. All measurements used local Ruby 2.2.4, temperature zero, 32 GiB MI50s at 150 W and the same UD-Q4_K_XL base weights for each model. We ran Qwen4 on card 0 and Glimmer on card 1, except for the first repository replay on card 0. The longer-budget Glimmer replay used card 1. Some campaigns overlapped on different cards. Use comparisons within a group.

## Draft depth at 8K

Five cold edits per profile. Median prompt length was 8,276 tokens for Qwen4 and 8,458 for Glimmer. The table shows median cold request time and median server decode rate. The initial Phase 1 logger graded the edit only. Each follow-up was limited to 16 tokens and lacked an output fingerprint. These results screen candidates only.

| Model | Depth | Edits passed | Cold time | Decode tok/s |
|---|---|---|---|---|
| Qwen4 | 3 | 5/5 | 4.874 s | 193.5 |
| Qwen4 | 2 | 5/5 | 4.951 s | 189.4 |
| Qwen4 | 1 | 5/5 | 4.975 s | 175.5 |
| Glimmer | 8 | 5/5 | 49.831 s | 79.2 |
| Glimmer | 15 | 5/5 | 50.020 s | 76.2 |
| Glimmer | 4 | 5/5 | 50.512 s | 76.4 |

The apparent advantages were small. Qwen4 depth 3 saved 77 ms on the median edit, then lost on the mixed comparison. Glimmer depth 8 saved 189 ms on a roughly 50-second edit. All 30 edits passed. The shorter follow-ups in this sweep provide no quality evidence.

## Short screens

| Model | Clients | Setting | Passed | Changed responses | Cold batch median |
|---|---|---|---|---|---|
| Glimmer | 3 | 3 slots, cap 3 | 6/6 | 1 | 14.283 s |
| Glimmer | 3 | 3 slots, cap 6 | 6/6 | 1 | 14.522 s |
| Glimmer | 3 | Reference | 6/6 | — | 18.944 s |
| Glimmer | 1 | Q8 KV | 5/5 | 5 | 5.024 s |
| Glimmer | 1 | Reference | 5/5 | — | 6.689 s |
| Glimmer | 1 | Depth 8 | 5/5 | 0 | 7.141 s |
| Glimmer | 1 | Depth 4 | 5/5 | 0 | 7.173 s |
| Qwen4 | 3 | 3 slots, cap 6 | 5/6 | 1 | 1.623 s |
| Qwen4 | 3 | Reference | 4/6 | — | 1.920 s |
| Qwen4 | 3 | 3 slots, cap 3 | 5/6 | 1 | 1.728 s |
| Qwen4 | 1 | Reference | 5/5 | — | 0.595 s |
| Qwen4 | 1 | Depth 3 | 5/5 | 0 | 0.598 s |
| Qwen4 | 1 | 1207 head, depth 4 | 5/5 | 0 | 0.650 s |
| Qwen4 | 1 | 1207 head, depth 2 | 5/5 | 0 | 0.644 s |
| Qwen4 | 1 | Q8 KV | 5/5 | 3 | 0.772 s |
| Qwen4 | 1 | Depth 1 | 5/5 | 0 | 0.716 s |

Q8 KV changed 3 of 5 Qwen4 fingerprints and 5 of 5 Glimmer fingerprints despite passing every task grade. The same initial prompts diverged on code and tools for Qwen4 and on all three tasks for Glimmer. One Qwen4 follow-up and both Glimmer follow-ups then had different inputs. This screen did not separate reasoning from final text. Glimmer's lower summed time (22.88 vs 26.68 seconds) does not qualify as a matched speedup.

For three Qwen4 clients the cold batch dropped from 1.920 seconds queued to 1.623 seconds with three slots and cap 6. Every Qwen4 setup missed at least one exact OK response. With Glimmer, three slots at cap 3 cut batch time from 18.94 to 14.28 seconds. All six checks passed, but one fingerprint changed.

The single-client screen covers a Python implementation, exact edit and weather function call, plus two acknowledgements. The three-client test uses simultaneous Python tasks with follow-ups at 16,384 tokens of capacity per slot. The reference queues three clients on one slot. Other configurations request three slots with decode caps of 3 or 6. The cap alone does not establish how many columns Ruby actually batches. One trial per configuration cannot establish a stable speedup.

## Repeated Qwen4 comparison

| Qwen4 setting | Passed | Changed responses | Total time | p95 |
|---|---|---|---|---|
| 1207 head, depth 4 | 47/50 | 0 | 84.30 s | 4.839 s |
| Reference | 47/50 | — | 84.59 s | 4.887 s |
| Depth 3 | 47/50 | 0 | 85.84 s | 4.947 s |
| Drafting off | 47/50 | 0 | 96.21 s | 5.293 s |

Built-in depth 2 reduced summed latency by 12.1% against drafting off. All four settings produced identical fingerprints on every paired request. Each passed all 30 initial tasks but missed the exact OK requirement on the same three code follow-ups. This rules out a difference caused by the draft settings on those cases. It leaves the reference failures unresolved.

The external 1207 head reduced the sum by 0.34% and improved the pooled p95. Short code p95 rose from 885 to 969 ms and short edit p95 from 1.240 to 1.316 s. With five samples per task, each of these p95 values is a maximum. The evidence does not justify switching heads.

Each row covers 30 initial tasks and 20 follow-ups, with five repeats of edits, code and tools at short and 8K targets. The time column sums request latencies, including prompt processing and follow-ups, excluding server startup. A fingerprint includes reasoning, final text, tool function payloads and finish reason. Counts include downstream changes when the next prompt incorporates a different answer. A different fingerprint does not by itself establish worse quality.

## Repository regression replay

| Model | Setting | Passed | Changed responses | Changed final answers | Total time |
|---|---|---|---|---|---|
| Glimmer | Reference | 5/10 | — | — | 55.74 s |
| Glimmer | Depth 8 | 5/10 | 0 | 0 | 57.13 s |
| Glimmer | Drafting off | 5/10 | 0 | 0 | 167.74 s |
| Qwen4 | Reference | 10/10 | — | — | 38.70 s |
| Qwen4 | Depth 3 | 10/10 | 0 | 0 | 38.87 s |
| Qwen4 | Drafting off | 10/10 | 0 | 0 | 54.54 s |

Qwen4 matched every response on the repository replay. Built-in MTP depth 2 reduced summed request time by 29.0% versus drafting off. Depth 3 offered no additional gain.

Both models saw the same source excerpt from lab/managed.py at commit `1728999` with five seeded case labels. The requested fix permits immediate port reuse after shutdown while rejecting a live listener. The grader compares the Python AST to the reference fix. A follow-up asks what should happen when another server is listening. Only ABORT passes. This tests one practical regression and a short follow-up. It does not measure work in a full repository or open-ended writing.

## Glimmer follow-up budget

The first repository replay allowed 2,048 tokens for code but only 256 for the follow-up, including reasoning. The retry kept five cases and the same grading rules, with 2,048 tokens for each turn. The two sets ran on different MI50s. Compare speed within each group only.

| Model | Setting | Passed | Changed responses | Changed final answers | Total time |
|---|---|---|---|---|---|
| Glimmer | Reference | 10/10 | — | — | 62.21 s |
| Glimmer | Depth 8 | 10/10 | 0 | 0 | 64.11 s |
| Glimmer | Drafting off | 10/10 | 0 | 0 | 190.19 s |

All five follow-ups at depth 15 used 327–480 tokens including reasoning, beyond the original cap. With the larger budget all three configurations passed every turn. Both draft depths matched the full responses and final answers from drafting off. Depth 15 finished the same ten requests in 62.21 seconds versus 190.19 seconds without drafting, a 3.06× speedup. This result is specific to the replay. The 8K edit sweep above was dominated by reading the prompt.

## Reproduce

From the checkout root, regenerate the summary from the raw records. Blank fingerprint fields indicate unavailable evidence.

```bash
cd results/phase2
PYTHONPATH=../.. python3.11 -m lab.tuning.summary \
  depth/qwen4/d2 depth/glimmer/d15 screen/*/reference \
  validation/qwen4/reference replay/*/reference retry/glimmer/reference > /tmp/phase2.csv
diff -u summary.csv /tmp/phase2.csv
```

The initial depth sweep used the original 16-token follow-up limit. Screens, repeated Qwen comparisons and the first repository replay used 256. The current runner uses the full configured generation budget on each turn. For live repeats use the [campaign commands](../../lab/tuning/README.md). Select `--tasks edit code tool` explicitly to reproduce the 50-request comparison. The current default adds the repository replay to the same matrix. Earlier runs lack the driver build ID or separate final-answer hashes. Keep all groups separate. Each manifest includes the exact workload, executable and weight checksums, context, arguments and source hashes for that run.
