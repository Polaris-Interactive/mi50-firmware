# Glimmer validation

[Summary](summary.csv) · [Reproduction](../../../kernels/impact/README.md) · [HTTP fingerprints](http/) · [Generator and numerical evidence](multi/)

The local baseline uses Ruby 26383db2 with Phase 4's single-column experiment disabled, F16 KV and the same Glimmer and DFlash GGUFs. The card 0 server had a single 106,496-token slot. Requests were short, greedy and serial. Time excludes startup. Throughput divides total output tokens by total server decode seconds. Wall time includes reading the prompt. No production service or public gateway was involved.

| Eight completed tasks | Decode tok/s | Wall seconds |
|---|---:|---:|
| Ruby, 15 drafts | 114.8 | 80.96 |
| Ruby, 7 drafts | 113.5 | 81.72 |
| Paired kernel, 15 drafts | 126.2 | 74.66 |
| Paired kernel, revision lookup, 7 drafts | 128.2 | 73.70 |
| Paired kernel, revision lookup, adaptive draft budget | 129.8 | 72.89 |

Each arm generated the same 7,950 tokens by count and matched full response fingerprints including reasoning, finish reason and normalized tool calls. The four standard code, repository, edit and tool checks passed. The two cache settings tasks passed. Both queue settings tasks failed the exact-answer check on every arm. Identical failures show no observed regression and remain failures. The revision-only rows in the summary are the two second requests in the settings pairs. All five arms had zero prompt cache hits. Lookup proposes discarded suffix tokens for verification without restoring KV.

Four additional prompts in reverse arm order (Rust, SQL, science, Go) took 29.71 → 27.46 seconds and matched through the 384-token limit. The earlier three-prompt screen also used a 384-token limit. These were throughput checks with incomplete answers. The summary leaves grades blank for those checks. Each HTTP workload was measured once per setting, so treat modest differences as preliminary.

## Attribution

The HIP change packs activation payloads together, interleaves two independent integer dot products and distributes reductions across four waves at widths divisible by four. Per-column accumulation order is unchanged. The narrower variant only changes widths 8 and 16. Both passed [576 scalar comparisons each](multi/wide.check), including odd widths, tail rows, row and v4 layouts, and four and eight waves. [Full logits](multi/logits.txt) matched on card 1 for 8 and 16 columns, including a comparison to sequential decoding.

[Generator ABBA](multi/ab.jsonl) used six raw prompts twice per arm on card 1, reversing the prompt order halfway through. The combined wide kernel and confidence-based budget improved aggregate decode from 53.1 to 85.0 tokens/s. All token ID digests matched. The first three prompts informed tuning, and the other three improved from 53.1 to 83.4 tokens/s. Four prompts reached 256 tokens. This baseline verifies a fixed draft width. Ruby HTTP already adapts verification, so use HTTP results for serving estimates.

The [single-prompt screen](multi/variants.txt) separates the HIP changes at fixed depth 15. Baseline 60.4, paired dot products 67.9, parallel reduction 61.2 and combined 69.4 tokens/s, with identical output and 199 accepted drafts. The [width screen](multi/screen.jsonl) used the original GPU kernel. The server hash list records the first, inactive Qwen prototype too. Its replacement hash is under Qwen HTTP results.
