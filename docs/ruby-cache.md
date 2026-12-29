# Ruby prompt caching at 26383db2

Static review of [G0ldd1/ruby-gfx906](https://github.com/G0ldd1/ruby-gfx906/commit/26383db2e10ad52fbdb732b16a3baf499e434023). No hardware tests.

**Callers can select a reuse namespace and reset it. Ruby chooses the physical slot.** I found no request control to pin or evict a slot, force a prefix length, disable all caching, or save, load or erase a named KV checkpoint. [GET /slots][ref1] reports status. The [scheduler][ref2] checks actual tokens and available state. Even an exact repeat reads the last token for logits.

## Request contract

[Supported routes][ref3] are `/v1/chat/completions`, `/v1/completions` and `/v1/responses` (HTTP and WebSocket). Send the full intended prompt or history. A cache key cannot reconstruct it.

| Input | [Validation and effect][ref4] |
| --- | --- |
| No session header | Shared cache, even with API auth. Key and retention hints have no effect. Reset is rejected. |
| `X-Ruby-Session` | Requires server API authentication and exactly one secret of 64 lowercase hex characters. Omitting the key gives a session-only namespace. |
| `prompt_cache_key` | Public string of 1–128 UTF-8 bytes without ASCII controls. The session and key together identify the namespace. Responses echoes the key. |
| `prompt_cache_retention` | With a session, only `"in_memory"` with a key is accepted. No TTL or persistence across restarts. |
| `prompt_cache_reset` | Boolean requiring session and key. Send `true` on a generation to start cold for that pair. |

[Binding][ref5] happens before queueing. [Reset][ref6] replaces the generation for future binds. Already bound work can finish. It does not wipe memory. Rotate the secret to abandon all keys. [Deleting a saved Responses record][ref7] never touches the engine.

## Eviction and memory

- **Routing** uses a [128-entry process-wide LRU][ref8], including session-only entries. A namespace reserves no KV memory. Slot replacement or concurrent use can cause a miss long before registry eviction. [Full Qwen replicas][ref9] route a scope to one card.
- **Live KV** scales with [slots × context per slot][ref10]. Default one slot. [Multi-slot Qwen4 with host KV][ref11] defaults the VRAM block cache setting `G9_KV_SLOTS` to 4096 unless already set.
- **Checkpoints** share [`G9_CKPT_HOST_MB`][ref12] (4096 MiB per engine, per replica), divided among slots. [VRAM spills and host eviction][ref13] use recency. Pinned memory pressure can reduce capacity. [Dropped host buffers][ref14] normally stay allocated for reuse. This budget excludes live KV and the archive.
- **Conversation archive** is separate pinned RAM, enabled by `--chat-resume MB` (default off, `G9_CHAT_RESUME_MIN` defaults to 512 tokens). It can restore displaced KV rows plus state, with [LRU eviction][ref15]. Only unscoped conversations use it. See [Qwen eligibility][ref16], [Qwen restore][ref17] and [Glimmer restore][ref18].

## Engine differences

**Qwen** prefers the [idle slot with most reusable state][ref19], breaking ties in favor of empty or completion slots, then least recently used. Changing scope clears slot history and checkpoints. Recurrent state needs the [longest valid checkpoint within the matching KV prefix][ref20] when direct continuation fails. Ruby recomputes the suffix. [Normal prefill][ref21] saves at prompt length minus one. [VRAM capacity][ref22] is `max(1, floor(4 / slots))` checkpoints per slot before host spill.

**Muse Glimmer** caps [slots at eight][ref23]. [Slot selection][ref24] favors continuation retaining at least `G9_GL_SLOT_KEEP` percent of the old tokens (default 50, zero favors longest reuse), otherwise LRU. It can rewind within the sliding window. Earlier positions need matching ring and optional DFlash state or a fresh prefill. [Checkpoint creation][ref25] requires at least `G9_GL_CKPT_MIN` (default 512) tokens **before** the last token. [Storage][ref26] defaults to host only. `G9_GL_CKPT_VRAM` adds per-slot device copies on one card. `G9_GL_CKPT=0` disables checkpoints and archive setup.

Both engines offer [optional system/tools and edit cuts][ref27] via `--sys-checkpoint` and `--edit-checkpoint` (128–255 tokens before the end). Extra prefill boundaries can change greedy Qwen4 output.

Glimmer also supports [cross-slot prefix copying][ref28] with multiple slots and checkpoints. `G9_GL_PREFIX_SHARE` defaults off. [`session` requires the same nonempty generation][ref29]. `all` additionally allows unscoped-to-unscoped copies. Neither crosses distinct keys or sessions. Copying stops before images and the final token. [Minimum additional gain][ref30] defaults to 512 tokens (`G9_GL_PREFIX_SHARE_MIN`).

## Tenant boundary and verification

Require a gateway-issued random session on every allowed generation, replace client-supplied headers and block alternate APIs that [ignore scoping][ref31]. Keep diagnostics private. Slots and memory remain shared, and [Glimmer image embeddings][ref32] use a separate file-hash cache (`G9_GL_VCACHE_MB`, default 1024 MiB). [Qwen vision][ref33] also uses file hashes. Use separate processes per trust boundary when shared caches or contention are unacceptable.

Check [actual cached tokens][ref34] in `usage.prompt_tokens_details.cached_tokens` (Chat) or `usage.input_tokens_details.cached_tokens` (Responses). Authenticated [GET /ruby/v1/cache][ref35] exposes [aggregate counters][ref36]. Evictions count registry removals, not slot or checkpoint churn.

[ref1]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L4050-L4052
[ref2]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-prompt-cache.h#L86-L121
[ref3]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/docs/prompt-cache.md#L30-L40
[ref4]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-prompt-cache.h#L24-L47
[ref5]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L4681-L4705
[ref6]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-prompt-cache.h#L49-L84
[ref7]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/response_state_http.h#L11-L29
[ref8]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-prompt-cache.h#L49-L84
[ref9]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L2468-L2484
[ref10]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L7-L15
[ref11]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L3827-L3828
[ref12]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L364-L378
[ref13]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/src/core/ckpt.cpp#L80-L161
[ref14]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/src/core/ckpt.cpp#L28-L61
[ref15]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/src/core/ckpt.cpp#L231-L307
[ref16]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L474-L484
[ref17]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L859-L905
[ref18]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server-glimmer.inc#L342-L389
[ref19]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-prompt-cache.h#L86-L110
[ref20]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L868-L918
[ref21]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L969-L995
[ref22]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L468-L472
[ref23]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L3745-L3747
[ref24]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server-glimmer.inc#L1193-L1209
[ref25]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server-glimmer.inc#L486-L490
[ref26]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server-glimmer.inc#L1211-L1244
[ref27]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L355-L363
[ref28]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server-glimmer.inc#L1246-L1260
[ref29]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-share.h#L40-L65
[ref30]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server-glimmer.inc#L1375-L1414
[ref31]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/docs/prompt-cache.md#L34-L40
[ref32]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server-glimmer.inc#L1459-L1509
[ref33]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L14-L16
[ref34]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/docs/prompt-cache.md#L14-L30
[ref35]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-native-runtime.h#L96-L127
[ref36]: https://github.com/G0ldd1/ruby-gfx906/blob/26383db2e10ad52fbdb732b16a3baf499e434023/tools/g9-server.cpp#L3395-L3402
