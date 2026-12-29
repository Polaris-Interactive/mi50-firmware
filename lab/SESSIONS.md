# Multi-turn replay and checkpoint checks

Use a fresh output directory for each run. On the prepared host the lab package lives at `~/mi50-speed/phase3/lab`. The current checkout contains the latest report and quality checks. Use Python 3.11 or later.

```bash
cd ~/mi50-speed
export PYTHONPATH="$PWD/phase3"
ulimit -c 0
mkdir -p runs/replay
spec=phase3/lab/tuning/specs/qwen4-tune.json
for n in 1 2; do
  p=runs/replay/qwen4-$n
  python3 -m lab.tuning.sessions "$spec" "$p.json" --slots "$n"
  python3 -m lab.session "$p" --profile "$p.json" --card 0 --depth 8192 --tokens-per-line 20.6
  sleep 6
done
python3 -m lab.session_report runs/replay/qwen4-1 runs/replay/qwen4-2
python3 -m lab.session_report --compare runs/replay/qwen4-1 runs/replay/qwen4-2
```

For Glimmer use `glimmer-tune.json`, card 1 and 16 tokens per line. For the short screen add `--context 16384` when generating profiles and use `--depth 0`. Keep both depth and per-slot context matched within each comparison. The profile builder copies the reference pins and enables ephemeral server authentication. Ruby receives a temporary file descriptor, never a secret on its command line.

The runner sends two serial conversations, A1 A2 B1 B2 versus A1 B1 A2 B2. It freezes the first order's history in memory for the second order. Each managed order starts a new server. Repeats alternate order. External [Lodestar](../lodestar/SESSIONS.md) targets use fresh client hints but cannot be restarted by the lab. Session IDs, raw replies and generated keys stay out of artifacts. Exit code 2 flags failed grades or changed response fingerprints. Earlier raw runs recorded drift in comparison.jsonl separately. Timing excludes startup. Inspect measured cached tokens, answer and full response changes before interpreting speed.

The optional `--compare` check requires matching request hashes across both trials. It exits with code 2 for a failed grade or output drift within or across trials. If a changed first reply affects the next prompt, the trials are incomparable. Investigate the first differing turn before interpreting latency.

## RAM and rewind

For the recorded checkpoint and gateway tests, generate the profiles above with `--context 16384`. Use a separate output directory for each model and slot count.

```bash
python3 -m lab.checkpoints runs/rewind --profile runs/replay/qwen4-2.json --card 0 --tokens-per-line 20.6

# Glimmer control with longest-prefix selection
python3 -m lab.tuning.sessions phase3/lab/tuning/specs/glimmer-tune.json runs/replay/keep.json --slots 2 --context 16384 --gl-slot-keep 0
python3 -m lab.checkpoints runs/rewind-keep --profile runs/replay/keep.json --card 0 --tokens-per-line 16
```

Both passes use the same tool request. A second request extends the conversation with a tool result and a long log. Then the original request is repeated, followed by an explicit reset. Ruby gets either 0 or 4096 MiB of host checkpoint budget. Zero leaves live KV and any VRAM checkpoints intact. This is a rewind inside one session. Full eviction and durable restoration are separate concerns.

## Gateway isolation

Build the optional test executable from the matching Lodestar checkout for the Linux MI50 host. Copy it to the benchmark directory. With a free card and the same profile as above, run the second command on the host.

```bash
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go test -c -o lodestar-gw-p3.test ./internal/panel/gateway
python3 -m lab.lodestar runs/isolation --binary ./lodestar-gw-p3.test --profile runs/replay/qwen4-2.json --card 0
```

The test uses the real Go gateway, TLS node client and Beacon proxy with an in-memory deployment store and a local authenticated Ruby process. Two test API keys send the same prompt and session label. Only the repeated request for the first key may report a cache hit. The 32-token cap keeps this a routing test. It does not grade the generated answer or test production Docker networking.
