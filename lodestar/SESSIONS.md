# Two-agent evaluation

Use [ruby-sessions.yaml](ruby-sessions.yaml) only with the Phase 3 Lodestar panel and Beacon changes. The existing [single-slot configuration](ruby-mi50.yaml) remains available. The evaluation deployments use distinct names and the same model paths, image and per-slot context. Both configurations target the same GPUs, so do not load both versions on one card.

## Setup

1. Build both components from the matching Lodestar checkout. Read `docs/RUBY_SESSIONS.md` there. Keep Beacon's private inference network isolated.
2. Configure `BEACON_RUBY_KEYS_DIR=/etc/beacon/ruby-keys`. If Beacon runs in Docker, mount that dedicated directory read-only into Beacon at the same path. It must be outside the model tree and accessible to the Docker daemon.
3. Create two fresh, separate private files on the node. Ensure the corresponding model process can read its own key. Do not copy the files into the repository or deployment YAML.

```sh
umask 077
mkdir -p /etc/beacon/ruby-keys
(set -C; openssl rand -hex 32 > /etc/beacon/ruby-keys/qwen4-ruby-sessions.key)
(set -C; openssl rand -hex 32 > /etc/beacon/ruby-keys/glimmer-ruby-sessions.key)
```

4. Import the evaluation YAML on the panel after confirming the names are unused. The keys are mounted individually at `/run/lodestar/ruby.key`. Beacon uses `/health` for readiness. Check the actual load and VRAM before routing traffic. Two Qwen slots leave less than 1 GB of sampled VRAM headroom in our full-context allocation test. The prompt length was about 8K, so the test does not demonstrate two full-length conversations.
5. Check authenticated `GET /v1/models/qwen4-ruby-sessions` and `GET /v1/models/glimmer-ruby-sessions` for the `prompt_cache` object and current admission limit.

## Client changes

Use one stable `X-Session-Id` per coding conversation. Send the entire history on each turn. The panel derives a private Ruby namespace for that API key, deployment and session. A missing hint falls back to the first serialized message or a completion prefix. Ruby checks actual tokens before reusing state.

A client can use `prompt_cache_key` for subdivisions and `prompt_cache_reset: true` together with that key to start a new generation. Server restart, deployment changes and slot eviction may require a full prompt read. The [pinned engine review](../docs/ruby-cache.md) explains why the shared conversation archive stays off.

For an authorized staging endpoint, the lab can read a client key from the environment. The command sends only the bundled coding fixtures.

```bash
python3.11 -m lab.session runs/q-client --base-url "$LODESTAR_BASE_URL" \
  --key-env LODESTAR_API_KEY --model qwen4-ruby-sessions --repeat 5
```

Compare cache metrics and every response hash. Route back to the previous model ID and unload the evaluation deployment to roll back. This repository does not switch any production aliases.
