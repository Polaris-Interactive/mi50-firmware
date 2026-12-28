# MI50 speed tests: Qwen4 and Muse Glimmer 1.5

Dec 28, 2026 · @Roch Blondiaux

**Test Ruby before writing any kernel.** This MI50-only engine now runs both Qwen4-35B-A3B and Muse Glimmer 1.5, and claims 2x to 3.7x llama.cpp on one card. The open question is whether that holds at 96k of context with several agents.

Do these four first: Q1 and G1 (baselines), then Q2 and G3 (Ruby). They decide whether the rest is worth running.

All speeds quoted here are claims by the tools’ authors, not measurements from this machine. Ruby’s come from search previews of its GitHub page, which could not be opened in full on 28 December. Check its README for the current version and options before starting.

## Rules for a fair test

Measure llama.cpp first, on the same model file, or no later gain means anything. The November numbers for this card are for Qwen3.6 at Q5\_K\_M, so they are not a Qwen4 baseline.

- **Same conditions:** one MI50, 150 W cap, same GGUF file, cool card at start, 5 runs, report the median.
- **Three depths:** near-empty, 32k and 96k of context. Speed at 96k decides, because that is where the coding agents work.
- **Two loads:** 1 agent, then 3 agents at once.
- **Real text:** code editing, new code and prose. Speculative decoding speeds up edits far more than prose.
- **Cache check:** send the same 80k prompt twice, adding one message the second time. The second reply should start within seconds.
- **Quality check:** same prompts at temperature 0, plus one working tool call, before trusting any speed.

Use `-lm none` with llama.cpp on this machine: loading from memory-mapped files hangs the card. The current container image (b11513) is too old for Qwen4 and needs updating first.

## Qwen4-35B-A3B tests

Ruby is the main candidate: its author claims 139 t/s, or 257 with MTP, against 69 for llama.cpp on one MI50 at 150 W ([Ruby](https://github.com/G0ldd1/ruby-gfx906)). No speed at 96k was found, so that is what to check.

| # | Test | What it tells us |
| --- | --- | --- |
| Q1 | Latest llama.cpp, UD-Q4\_K\_XL, MTP off then on | The real baseline |
| Q2 | Ruby, same file, MTP off then on | Whether the 2x claim holds here |
| Q3 | Q1 and Q2 at 32k and 96k | Whether the gain survives long context |
| Q4 | Ruby with 1 then 3 agents, plus the cache check | Whether it fits agent work |
| Q5 | KV cache f16 against q8\_0 | Speed and memory cost of each |
| Q6 | UD-Q5\_K\_XL against UD-Q4\_K\_XL | Speed lost for slightly better quality |
| Q7 | The 18 patches in [Ruby issue #118](https://github.com/G0ldd1/ruby-gfx906/issues/118) | Claimed +24% at long context |
| Q8 | [Lbnf llama.cpp fork](https://github.com/Lbnf-creator/llama.cpp-gfx906), only if Ruby fails Q3 or Q4 | Claimed +27% generation, on two 16 GB cards |

llama.cpp baseline (add the MTP flags for the second run):

```bash
llama-server -m Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf \
  -dev ROCm0 -ngl 99 -fa on -lm none --jinja -np 1 -c 131072 \
  -ot per_layer_token_embd=CPU \
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0
# MTP run: --spec-type draft-mtp --spec-draft-n-max 2
```

Ruby:

```bash
docker run --rm -it --device=/dev/kfd --device=/dev/dri --group-add video \
  --group-add $(getent group render | cut -d: -f3) \
  --security-opt seccomp=unconfined \
  -p 127.0.0.1:8080:8080 -v /srv/models/qwen4:/models \
  -e MODEL=Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf \
  ghcr.io/g0ldd1/ruby-gfx906:latest
```

Qwen4 keeps its n-gram table in system RAM: about 12 GB free for Q4\_K\_XL and 15 GB for Q5\_K\_XL. Stop the current model container before each run.

## Muse Glimmer 1.5 tests

The DFlash-2 drafter is the biggest lever. Ruby claims 58.9 t/s on average with it, against 24.6 for llama.cpp. The gain depends on the text: 144 t/s when rewriting a file, only 36.8 on prose ([Ruby](https://github.com/G0ldd1/ruby-gfx906)).

| # | Test | What it tells us |
| --- | --- | --- |
| G1 | Latest llama.cpp, UD-Q4\_K\_XL, no drafter | The real baseline |
| G2 | llama.cpp with DFlash-2, draft length 4, 8 and 15 | The best length for this card |
| G3 | Ruby, same file, drafter off then on | Whether the 2.4x claim holds here |
| G4 | Cold prefill at 32k and 96k | The weak spot of a dense model |
| G5 | Ruby with 3 chats, plus the cache check | Whether it fits agent work |
| G6 | KV cache f16 against q8\_0 | Mostly memory; the cache is already small |
| G7 | Two cards, each layer split across both | Whether the PCIe x4 slot kills the gain |

Meta recommends a draft length of 15 ([Meta docs](https://dev.meta.ai/docs/muse-glimmer/spec-decode)). Shorter may win here, because checking drafts uses compute, which is the MI50’s weak side.

```bash
llama-server -m Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf \
  -dev ROCm0 -ngl 99 -fa on -lm none --jinja -np 1 -c 131072 \
  --temp 1.0 --top-p 0.95 --top-k 64 --reasoning-effort high
# DFlash-2 run: -md dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf \
#   --spec-type draft-dflash2 --spec-draft-n-max 15
```

Before G4, check that Ruby accepts more than 32k of context for Glimmer: one of its pull requests mentions a 32k ceiling. G7 needs the second MI50 installed; Ruby’s setting for it is `G9_TSPLIT=0,1`.

## What to do with the results

These thresholds are suggestions, measured at 96k against llama.cpp with its own speculative decoding on:

- **Ruby is 1.5x faster or more, with working tool calls and cache reuse:** switch to it.
- **Between 1.3x and 1.5x:** keep both, and use Ruby only where it wins.
- **Below 1.3x, or the cache check fails:** stay on llama.cpp and try the Lbnf fork.

Last, rerun the winner at 175 W and 190 W. Prefill should gain the most. Watch the junction temperature, which already reached 95 °C at 150 W under agent load.

**Custom kernels come after this.** Profile the winner at 96k, find the slowest step, and improve that one inside the existing engine. Ruby is MIT-licensed, so fixing long-context speed there is less work than starting a new engine.

## Results to fill in

Speeds in tokens per second, median of 5 runs, one agent, speculative decoding on.

| Setup | Write, short | Write, 32k | Write, 96k | Read, 32k | Read, 96k | Cache works? |
| --- | --- | --- | --- | --- | --- | --- |
| Qwen4, llama.cpp |  |  |  |  |  |  |
| Qwen4, Ruby |  |  |  |  |  |  |
| Glimmer, llama.cpp |  |  |  |  |  |  |
| Glimmer, Ruby |  |  |  |  |  |  |

## Sources

- [Unsloth: Qwen4](https://unsloth.ai/docs/models/qwen4) and [Muse Glimmer](https://unsloth.ai/docs/models/muse-glimmer), for model files and settings
- [Meta: speculative decoding](https://dev.meta.ai/docs/muse-glimmer/spec-decode), for the DFlash-2 flags
- [Lbnf llama.cpp fork](https://github.com/Lbnf-creator/llama.cpp-gfx906), for its two-card results
- [Ruby](https://github.com/G0ldd1/ruby-gfx906), search preview only for current speeds
- Project doc `mi50-setup-and-bench.md`, for this machine’s limits and temperatures
