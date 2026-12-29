# MI50 quick benchmarks · 28 December 2026

## Qwen4-35B-A3B UD-Q5_K_M

**Ruby is the stronger candidate for a single long-context agent.** On the same 98,438-token prompt with the built-in MTP head at depth 2, Ruby generated 132.46 tokens/s and llama.cpp 64.44 (2.06×). The first streamed token arrived in 56.79 s and 141.31 s respectively. This is a paired spot check on one code-generation task. No production service was replaced.

| Engine | MTP | Short decode | 32k decode | 96k decode | 96k prefill | 96k first token |
|---|---|---:|---:|---:|---:|---:|
| llama.cpp | off | 59.26 | 51.62 | 46.57 | 687 | 144.43 s |
| Ruby | off | 117.00 | 107.10 | 104.01 | 1,765 | 55.80 s |
| llama.cpp | 2 | 86.73 | 74.04 | 64.44 | 700 | 141.31 s |
| Ruby | 2 | 148.31 | 140.75 | 132.46 | 1,730 | 56.91 s |

Rates are tokens/s. Short inputs and all Ruby rows use five-request medians. Longer llama.cpp cells use one request each. The 32k and 96k inputs had median lengths of 32,822 and 98,438 tokens. The paired 96k no-MTP result for Ruby alone was 105.77 tokens/s.

- Both engines returned a correctly structured get_weather call for Paris. The test only validated the name and arguments.
- Both reused 82,023 tokens and processed 18 new tokens on the follow-up. Wall time for eight output tokens went from 47.213 to 0.141 seconds on Ruby and from 115.235 to 0.471 on llama.cpp.
- With three simultaneous short requests on Ruby, each slot produced 68–72 tokens/s. Only short concurrency was measured. Ruby estimated a maximum of 64,512 tokens per slot with three slots on this card.
- Q4 versus Q5 remains open. The resident Q5 model allowed matched runs within the time budget. Ruby used its built-in kernel choices for Q5. The Q4_K_XL tuning file ships with the engine.

## Muse Glimmer 1.5 30B UD-Q4_K_XL

| Draft mode | Prompt tokens | llama.cpp decode | Ruby decode | llama.cpp first token | Ruby first token |
|---|---:|---:|---:|---:|---:|
| Off | 184 | 24.08 | 34.93 | 0.58 s | 1.04 s |
| Off | 25,647 | 21.22 | 31.20 | 133.05 s | 108.93 s |
| Off | 76,543 | — | 26.68 | — | 391.94 s |
| DFlash-2 | 184 | 32.37 | 84.14 | 0.61 s | 0.93 s |
| DFlash-2 | 32,959 | 36.92 | 63.00 | 175.84 s | 144.19 s |
| DFlash-2 | 98,495 | 29.20 | 51.94 | 603.52 s | 542.52 s |

At 98,495 tokens Ruby decoded 1.78× as fast, while cold prefill improved from 163 to 182 tokens/s. First-token latency still exceeded nine minutes. Both engines formatted a valid tool call. Ruby reused 8,359 cached tokens in a shortened check, reducing eight-token response time from 33.111 to 0.234 seconds. Glimmer still needs an 80k cache check and multi-agent validation before rollout.

Each short result is the median of five requests. Larger inputs are individual samples. Both servers used the same Q4_K_M DFlash-2 drafter with a maximum of 15 draft tokens. Ruby can shorten drafts adaptively.

The undrafted prompts used the Qwen calibration. Glimmer tokenized those logs more compactly, so the DFlash tests used more rows to approach 32k and 96k. Compare engines across a row. The differing prompt lengths confound comparisons between rows.

## Test setup

Each server used one 32 GB MI50 capped at 150 W on pol-ia-1. Qwen ran on PCI 03:00.0. Glimmer ran on 08:00.0 for Ruby and 03:00.0 for llama.cpp. Some workloads ran concurrently on separate GPUs sharing host resources. We monitored junction temperature once per second with a 95 °C stop threshold.

Ruby 2.2.4 (26383db2) and the MI50 build of llama.cpp (mixa3607 v1.2.0-rocm-10.1, binary 1.2.0-dev 7b923e6) ran from extracted image files under ~/mi50-speed. llama.cpp used -lm none, flash attention, full GPU offload and the Qwen per-layer embedding table on CPU. Ruby kept the Qwen n-gram table in host memory. No power cap, firmware or deployment settings were changed by the runner. The peak observed junction temperature was 86 °C. Both GPUs were idle after the tests. The prepared engines and Glimmer files remain on the host (about 24 GiB total including logs).

The benchmark sent temperature-zero streaming chat requests with a 160-token limit. Five-request batches cycled through code generation, editing and prose in that order. Long inputs used synthetic cache logs followed by the task, which may favor speculative decoding differently from real source repositories. Engine timings supply prefill and decode rates. First-token latency uses the client clock and includes streamed reasoning. Speed tests do not establish answer quality.

## Reproduction

Run `python3 pilot/summarize.py results/pilot/*.jsonl` locally. In the CSV, the target column identifies the intended test bucket. Use actual_prompt_tokens for the observed length. Labels use q or g for model, r or l for engine and a suffix for draft depth. qr3 is the three-slot test with MTP depth 2. The full and repeat files are pooled by label. The TSV columns are Unix time, junction °C and VRAM bytes.

On the prepared host, run the scripts from `~/mi50-speed/pilot` with an idle card and a new trial name. The first six arguments are label, engine, model, draft depth, context capacity and slots. A depth ending in x adds the remaining four requests. A p suffix submits three requests together.

```sh
python3 trial.py qr0full ruby q 0 114688 1 0 32768 98304
python3 trial.py qr0repeat ruby q 0 114688 1 98304x 32768x
python3 trial.py qr3 ruby q 2 8192 3 0p
python3 trial.py ql0 mix q 0 114688 1 0 32768 98304
python3 trial.py qr2full ruby q 2 114688 1 0 32768 98304 tool cache
python3 trial.py qr2repeat ruby q 2 114688 1 98304x 32768x
python3 trial.py ql2 mix q 2 114688 1 0 32768 98304 tool cache
CARD=1 python3 trial.py gr0 ruby g 0 106496 1 0 32768 98304
python3 trial.py gl0 mix g 0 106496 1 0 32768
CARD=1 python3 trial.py gr15 ruby g 15 106496 1 0 32768 98304 tool cache
python3 trial.py gl15 mix g 15 106496 1 0 32768 98304 tool
```
