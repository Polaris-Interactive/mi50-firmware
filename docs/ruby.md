# Ruby 2.2.4 on MI50

Public [g9-server source][server] at `26383db2`. These are native server options. No hardware tests were run for this note.

## Qwen4-35B-A3B

- **Built-in head** — `--mtp auto --mtp-file none` selects depth 2 if present. Bare g9-server defaults to MTP off, Docker to auto. `--mtp 0` disables drafting. `none` only disables external head discovery.
- **Separate head** — `--mtp auto --mtp-file PATH` selects the [1207 Q8_0 head][head] explicitly. Auto normally raises its depth from 3 to 4, with gap 4 and draft vocabulary 65,536. Override with `--mtp D`, `--mtp-gap G`, `--draft-vocab N`. Check the startup log because a matching sibling file can change an auto run.
- **Concurrency** — `--slots N` defaults to 1, tested through 8. Each slot needs its own context. `--batch-max B` caps decode columns, defaults to the Qwen4 slot count up to 8, and does not size prefill. There is no `--batch` flag. [Server parser][flags] · [Slot guidance][slots]
- **KV** — `--kv f16` is the default. `q8_0` roughly halves cache storage and `tq4` roughly quarters it. Lower precision can change replies. [PR #94][94] includes tq4 support.
- **Experimental shared verification** — [G9_MTP_BUDGET=1][env] targets 3–4 simultaneous text writers on one card. Use 3–4 slots, batch cap at least the slot count, depth ≥2, device Q8 KV, scheduling, warm-up and MTP batching enabled. Host KV and DFlash exclude it. The [code][budget] also accepts tq4, while the guide specifies Q8. Check the activation log.

For a head comparison use `--mtp 2 --mtp-gap 0 --draft-vocab 0` on both to enable the same [adaptive controller][head].

**Skip reapplying [PR #119](https://github.com/G0ldd1/ruby-gfx906/pull/119).** It closed unmerged, but the [maintainer took all 18 commits into the 2.2.4 branch](https://github.com/G0ldd1/ruby-gfx906/issues/118#issuecomment-8151027074). The [24% long-context gain](https://github.com/G0ldd1/ruby-gfx906/issues/118) was measured on 2.2.2. [2.2.4][changes] reports 18–20% faster Q4_K_XL prefill versus 2.2.3, smaller long-chat decode gains and less follow-up work.

## Muse Glimmer 1.5 30B

Use `--mtp auto --dflash-file PATH --dflash-n-max 15` with the [matching DFlash-2 GGUF][gl]. Glimmer has no native MTP head. The draft cap is 1–15, default 15 with auto. Adaptive drafting may shorten or skip cycles. `--mtp 0` disables DFlash. Set `G9_GL_SPEC=0` to disable prompt lookup too.

Up to 8 slots each reserve `--ctx` tokens. Q8_0 attention weights (including Q4_K_M) take turns unless `G9_GL_BATCH_Q8_ATTN=1` on one card. Cache precision is independent. Choose `--kv f16`, `f16-q8_0` (8-bit values only) or `q8_0`. Glimmer lacks tq4.

[Included patches][changes] cover [DFlash-2][61], [slots][102], [8-bit KV][108] and [compact drafts][110]. [PR #121][121] adds opt-in `G9_GL_ATTN_V2=1` for long contexts. It requires F16 KV, disables graphs and can change wording. Upstream measured little single-chat gain at 5K–15K. Separate proposals for [row split][122], [layer split][123] and [Qwen3.8 dual-card tuning][125] are outside this pin.

[server]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/tools/g9-server.cpp
[flags]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/tools/g9-server.cpp#L3556-L3642
[budget]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/tools/g9-server.cpp#L439-L456
[head]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/docs/mtp-head.md
[slots]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/docs/quickstart.md
[env]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/docs/env.md
[gl]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/docs/muse-glimmer.md
[changes]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2/CHANGELOG.md
[61]: https://github.com/G0ldd1/ruby-gfx906/pull/61
[94]: https://github.com/G0ldd1/ruby-gfx906/pull/94
[102]: https://github.com/G0ldd1/ruby-gfx906/pull/102
[108]: https://github.com/G0ldd1/ruby-gfx906/pull/108
[110]: https://github.com/G0ldd1/ruby-gfx906/pull/110
[121]: https://github.com/G0ldd1/ruby-gfx906/pull/121
[122]: https://github.com/G0ldd1/ruby-gfx906/pull/122
[123]: https://github.com/G0ldd1/ruby-gfx906/pull/123
[125]: https://github.com/G0ldd1/ruby-gfx906/pull/125
