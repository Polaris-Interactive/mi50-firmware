# Running Ruby on the two MI50s through Lodestar

Use [ruby-mi50.yaml](ruby-mi50.yaml) with the Lodestar panel. Its importer creates or updates records by name. Check that the node ID is `pol-ia-1` and that the two new names are unused before importing. Keep the existing llama.cpp deployments and aliases during evaluation.

## 1. Put the files in Beacon's model directory

Open **Nodes → pol-ia-1 → Models → Install a model**. Select **Hugging Face**. Leave Revision and Destination blank and Overwrite unchecked. Submit each download separately.

| Repository | Files |
|---|---|
| `unsloth/Qwen4-35B-A3B-GGUF` | `UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-*.gguf` |
| `unsloth/Muse-Glimmer-1.5-30B-GGUF` | `Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf,dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf` |

Confirm Qwen has both shards in the UD-Q4_K_XL subdirectory. Ruby opens the second from the first and uses the built-in MTP head. The existing UD-Q5_K_M files can stay in their own subdirectory.

**Optional shortcut for Glimmer.** The two verified benchmark files are in `/home/gimli/mi50-speed`. Beacon mounts `/srv/models` as `/models`. To skip downloading Glimmer, an administrator on the host can copy the two files into a fresh directory using the commands below. The benchmark SSH account has no passwordless sudo. If the destination already exists, inspect it first. The commands stop if the directory exists.

```bash
(
  set -eu
  src=/home/gimli/mi50-speed
  dest=/srv/models/Muse-Glimmer-1.5-30B-GGUF
  sudo mkdir -m 0755 "$dest"
  sudo install -m 0644 "$src/Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf" "$src/dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf" "$dest/"
  cd "$dest"
  sha256sum -c - <<'HASHES'
638bff03d01a73b9a6efb869f8044e629f42664e947d1fc41956cdc192d584fa  Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf
06617fd223cfaaa9ced6eb06d926a63e28b91f3ddfe9601de39933203f0e4be9  dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf
HASHES
)
```

## 2. Import and measure

In **Deployments → Import YAML**, select the file and press **Import**. The two deployments start unpinned. The image is pinned by digest to the Ruby 2.2.4 build. Both use the generic OpenAI kind with a direct g9-server entrypoint, container port 8080 and readiness probe /v1/models. Each container has its own private network address. Beacon passes through the selected GPU. No host port publishing or extra GPU selection variable is needed.

| Model ID | PCI address | Context per slot | Draft settings |
|---|---|---:|---|
| qwen4-ruby | 0000:03:00.0 | 114,688 | MTP depth 2 |
| glimmer-ruby | 0000:08:00.0 | 106,496 | DFlash-2 up to 15 |

For each selected card, wait for in-flight work to finish, then unpin and unload any deployment still occupying it. Open the Ruby deployment, use **Measure**, then **Load** if unloaded. Watch the logs for the model name, a single gfx906 device, the expected draft mode and the listening server. If Measure reports card_not_empty, check which deployment holds that card. If the panel rejects kind_openai, check the installed Beacon's reported features.

Generic OpenAI measurement skips the llama.cpp warm-up. Check actual VRAM under a representative request before sharing the card or pinning. Each deployment starts with one Lodestar slot and one Ruby slot. If increasing concurrency, change both, remeasure and retest context capacity. Keep session slot affinity off. The llama.cpp slot and metrics views do not apply.

## 3. Test through the gateway

Set LODESTAR_API_KEY locally to a panel-issued inference key with access to the models. The following requests use the production gateway and may trigger model loading or eviction. Run when the cards are available.

```bash
for model in qwen4-ruby glimmer-ruby; do
  curl --fail-with-body --no-buffer --max-time 1200 \
    https://ai.polaris-interactive.com/v1/chat/completions \
    -H "Authorization: Bearer ${LODESTAR_API_KEY:?Set a Lodestar inference key}" \
    -H 'Content-Type: application/json' \
    --data "{\"model\":\"$model\",\"messages\":[{\"role\":\"user\",\"content\":\"Reply with the word READY.\"}],\"temperature\":0,\"max_tokens\":256,\"stream\":true}"
done
```

Verify both return generated text and finish successfully. Test an actual tool call, a long prompt and a follow-up in the intended client. Allow for proxy and client timeouts. Glimmer took about nine minutes to read a cold 96k prompt in the direct benchmark. The YAML load timeout only covers server startup. The 30-minute idle TTL allows eventual unloading, and another deployment may evict an idle model sooner. For dedicated cards, pin only after checking measured budgets.

## 4. Switch clients or roll back

Keep the existing base URL and change the client model ID. Try qwen4-ruby for coding and glimmer-ruby as a separate model. To roll back, restore the previous client ID, unpin and unload Ruby, then restore the previous loads and pin settings. The YAML leaves existing aliases alone.

The importer and protocol validation passed in a temporary Lodestar database. Live deployment was not attempted. The [benchmarks](../BENCHMARKS.md) used Qwen4 Q5 and Glimmer Q4 directly. Both Q4 models have [direct measurements](../results/dec29/README.md) and [tuning results](../results/phase2/README.md). Live end-to-end validation through Lodestar remains open. See [Ruby's Qwen4 model notes](https://github.com/G0ldd1/ruby-gfx906/blob/main/models/qwen4-35b-a3b/README.md) and [Glimmer settings](https://github.com/G0ldd1/ruby-gfx906/blob/main/docs/muse-glimmer.md).

For the opt-in Phase 3 deployment pair, see [two-agent evaluation](SESSIONS.md). Those profiles require a session-aware Lodestar build and new per-deployment key files.
