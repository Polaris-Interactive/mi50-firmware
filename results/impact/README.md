# Verified decoding on two MI50s

29 December 2026 · Q4 · Ruby 26383db2 · [Reproduction and implementation](../../kernels/impact/README.md)

## Local HTTP server results

| Workload | Stock → experimental decode, tokens/s | Throughput change | Total request time | Time saved |
|---|---:|---:|---:|---:|
| Qwen4, 18 Python edits | 231.3 → 304.2 | +31.5% | 46.50 → 38.50 s | 17.2% |
| Qwen4, six fresh code generations | 179.8 → 178.6 | −0.6% | 13.64 → 13.70 s | −0.4% |
| Glimmer, eight completed requests | 114.8 → 129.8 | +13.1% | 80.96 → 72.89 s | 10.0% |
| Glimmer, four held-out 384-token prefixes | 58.5 → 63.9 | +9.3% | 29.71 → 27.46 s | 7.6% |

Throughput is total generated tokens divided by total server decode time. Request time includes prefill, excludes process startup and is summed across the indicated requests per arm. These private servers used the same compiler, model files, one slot, F16 KV and greedy decoding in each comparison. Neither service ran through Lodestar. The test did not simulate production traffic, full contexts or simultaneous clients. Runs on the two GPUs sometimes overlapped. Neither production configuration changed.

**Qwen4.** A request-local index proposes tokens from the prompt and learns one-token substitutions after the target corrects a draft. The target still verifies each emitted token. On card 1, each arm ran three Python edits and one unrelated code prompt six times each, with server order reversed halfway through. All 24 candidate responses matched the reference hashes and token counts with no cached prompt tokens. The adapter activated nine times in each candidate server run. An earlier inactive prototype was excluded. The slight loss on fresh code argues for limiting rollout to edits. See [HTTP results](qwen/http/summary.csv), [standalone controls](qwen/README.md) and [implementation](../../kernels/qwen/README.md).

**Glimmer.** The new kernel verifies columns in pairs. A second change budgets draft computation before verification and offers same-session suffixes after edits. The kernel alone reached 126.2 tokens/s on the eight completed requests. The combined version reached 129.8. All response fingerprints matched. Six of eight passed exact checks on both systems. Both queue-module answers failed the strict output check on both systems. The much larger standalone generator gain used a fixed-depth baseline. See [Glimmer evidence](glimmer/README.md) and [controls](glimmer/summary.csv).

**Decision.** Keep these as opt-in experiments. Require larger independent edit sets, long-context and concurrency checks, and investigation of the shared grading failures before deployment. No measured equivalence result guarantees quality on unseen inputs.
