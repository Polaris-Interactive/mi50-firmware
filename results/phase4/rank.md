# MI50 kernel rankings

## Primary target — Glimmer `k_gl_w4` NT=1

Start with the 96k edit after first output. The short prose trace spends most of its W4 time in other variants. Neither Qwen4 trace contains this family.
NT=1 selects first template argument 1 across all second arguments. These calls are included in the family totals below.

| Trace | Phase | NT=1 calls | Sum ms | Phase dispatch % | Est. ms saved at 2× | Request % saved |
|---|---|---:|---:|---:|---:|---:|
| g96trace | after-first | 32,874 | 3,315.496 | 15.820 | 1,657.748 | 0.292 |
| g96trace | before-first | 406 | 220.083 | 0.038 | 110.042 | 0.019 |
| gtrace | after-first | 8 | 0.490 | 0.108 | 0.245 | 0.018 |
| gtrace | before-first | 214 | 22.236 | 2.040 | 11.118 | 0.808 |

## Reading the estimates

- Each trace covers one profiled request. Client time to first streamed output approximates the prefill/decode split. A dispatch crossing it counts in both windows with its duration clipped to each window.
- A hypothetical 2× speedup saves half the selected dispatch time if all of it lies on the critical path and other work stays fixed. Divide by the full request elapsed time from `requests.jsonl` for the estimated latency reduction. Dispatches can overlap, so these optimistic estimates can overstate real savings. No end-to-end speedup was measured.
- Memory traffic is unmeasured. The CSVs lack byte counters and cache hit rates. Calls and durations alone cannot establish HBM bandwidth or a memory bottleneck. These individual requests also give no production traffic weights.

## Top five families per trace and phase

Ranked by summed dispatch duration within each window. Percentages use all dispatch time in that window. Template variants share a base name and generated `Cijk_*` symbols form one group. [Full ranking](rank.csv).

| Trace | Phase | Rank | Family | Calls | Sum ms | Dispatch % | Est. ms saved at 2× | Request % saved |
|---|---|---:|---|---:|---:|---:|---:|---:|
| g96trace | after-first | 1 | `k_gl_w4` | 67,841 | 9,684.967 | 46.21 | 4,842.484 | 0.854 |
| g96trace | after-first | 2 | `k_gl_attn` | 15,756 | 8,708.389 | 41.55 | 4,354.195 | 0.768 |
| g96trace | after-first | 3 | `k_gl_mix_row` | 31,815 | 922.013 | 4.40 | 461.007 | 0.081 |
| g96trace | after-first | 4 | `k_gl_comb` | 15,756 | 539.277 | 2.57 | 269.639 | 0.048 |
| g96trace | after-first | 5 | `k_gl_w4y` | 67,840 | 278.831 | 1.33 | 139.416 | 0.025 |
| g96trace | before-first | 1 | `k_mmq` | 40,144 | 276,925.987 | 47.71 | 138,462.994 | 24.427 |
| g96trace | before-first | 2 | `Cijk` | 676,572 | 131,150.172 | 22.59 | 65,575.086 | 11.569 |
| g96trace | before-first | 3 | `k_gl_softmax_tile` | 298,142 | 57,990.303 | 9.99 | 28,995.152 | 5.115 |
| g96trace | before-first | 4 | `k_h_trans` | 280,410 | 50,034.901 | 8.62 | 25,017.451 | 4.414 |
| g96trace | before-first | 5 | `k_q8w` | 80,288 | 39,929.100 | 6.88 | 19,964.550 | 3.522 |
| gtrace | after-first | 1 | `k_gl_w4` | 2,086 | 373.183 | 82.04 | 186.592 | 13.553 |
| gtrace | after-first | 2 | `k_gl_mix_row` | 945 | 26.568 | 5.84 | 13.284 | 0.965 |
| gtrace | after-first | 3 | `k_gl_attn` | 468 | 14.423 | 3.17 | 7.211 | 0.524 |
| gtrace | after-first | 4 | `k_gl_w4y` | 2,085 | 8.478 | 1.86 | 4.239 | 0.308 |
| gtrace | after-first | 5 | `k_bf16_v4` | 88 | 5.176 | 1.14 | 2.588 | 0.188 |
| gtrace | before-first | 1 | `k_mmq` | 208 | 671.921 | 61.65 | 335.961 | 24.403 |
| gtrace | before-first | 2 | `k_q8w` | 416 | 183.794 | 16.86 | 91.897 | 6.675 |
| gtrace | before-first | 3 | `Cijk` | 624 | 96.544 | 8.86 | 48.272 | 3.506 |
| gtrace | before-first | 4 | `k_gl_w4` | 493 | 83.608 | 7.67 | 41.804 | 3.036 |
| gtrace | before-first | 5 | `k_qx` | 208 | 9.375 | 0.86 | 4.687 | 0.340 |
| q96trace | after-first | 1 | `k_mv_fastn` | 4,141 | 136.286 | 20.90 | 68.143 | 0.129 |
| q96trace | after-first | 2 | `k_q4_gu` | 1,640 | 104.327 | 16.00 | 52.163 | 0.099 |
| q96trace | after-first | 3 | `k_q4_down` | 1,640 | 76.566 | 11.74 | 38.283 | 0.073 |
| q96trace | after-first | 4 | `k_hcfn` | 2,000 | 52.060 | 7.98 | 26.030 | 0.049 |
| q96trace | after-first | 5 | `k_q4_router_b` | 1,640 | 29.076 | 4.46 | 14.538 | 0.028 |
| q96trace | before-first | 1 | `k_mmq_sg` | 19,497 | 12,417.183 | 23.98 | 6,208.592 | 11.773 |
| q96trace | before-first | 2 | `k_mmqk_share` | 11,640 | 12,290.584 | 23.74 | 6,145.292 | 11.653 |
| q96trace | before-first | 3 | `k_qs_e2` | 1,900 | 4,671.830 | 9.02 | 2,335.915 | 4.429 |
| q96trace | before-first | 4 | `k_mmq_pf` | 11,737 | 3,534.208 | 6.83 | 1,767.104 | 3.351 |
| q96trace | before-first | 5 | `k_qs_v6` | 1,900 | 3,105.052 | 6.00 | 1,552.526 | 2.944 |
| qtrace | after-first | 1 | `k_mv_fastn` | 3,737 | 117.851 | 26.13 | 58.925 | 10.381 |
| qtrace | after-first | 2 | `k_hcfn` | 2,960 | 75.533 | 16.74 | 37.766 | 6.653 |
| qtrace | after-first | 3 | `k_q4_gu` | 1,480 | 69.656 | 15.44 | 34.828 | 6.136 |
| qtrace | after-first | 4 | `k_q4_down` | 1,480 | 50.999 | 11.31 | 25.500 | 4.492 |
| qtrace | after-first | 5 | `k_q4_router_b` | 1,480 | 27.056 | 6.00 | 13.528 | 2.383 |
| qtrace | before-first | 1 | `k_mmqk_share` | 120 | 22.083 | 27.60 | 11.041 | 1.945 |
| qtrace | before-first | 2 | `k_mmq_pf` | 241 | 13.851 | 17.31 | 6.925 | 1.220 |
| qtrace | before-first | 3 | `k_router_gemm_s7` | 40 | 7.189 | 8.98 | 3.595 | 0.633 |
| qtrace | before-first | 4 | `k_mv_fast` | 102 | 4.021 | 5.03 | 2.011 | 0.354 |
| qtrace | before-first | 5 | `k_mmq_red` | 244 | 3.461 | 4.33 | 1.731 | 0.305 |

Regenerate from `results/dec29/*trace/{after,before}-first.csv` and adjacent request records with `python3 -B -m lab.kernel_rank`.
