# Phase 2 · Ruby tuning

The [campaign runner](campaign.py) varies one setting at a time around the managed Q4 profiles. The [auditor](rank.py) rejects mismatches before selecting a lab winner. Neither command changes Lodestar. See [measurements](../../results/phase2/README.md) and [upstream flags and patch review](../../docs/ruby.md).

## Plan and run

Use Python 3.11+ on the prepared host with the current `lab/` directory on PYTHONPATH. Work from `~/mi50-speed` alongside the extracted `ruby/` directory. The examples assume the current package is in `phase2-current/lab/`. Verify the DRM and ROCm card mapping first. Use idle MI50s at the existing 150 W cap.

```bash
cd ~/mi50-speed
export PYTHONPATH="$PWD/phase2-current"
ulimit -c 0
q="$PYTHONPATH/lab/tuning/specs/qwen4-tune.json"
g="$PYTHONPATH/lab/tuning/specs/glimmer-tune.json"
python3 -m lab.tuning.campaign "$q" runs/q-preview reference d3 head4 --card 0
```

This prints the resolved commands, profiles and hashes. Execution requires `--execute` and a new output directory. Plans require no GPU or weights. The first entry must be `reference`. The two [specs](specs/) pin the binary, weight shards, draft files and Qwen tuning table. File SHA-256 values are checked before startup. The same process reuses hashes for unchanged inodes with matching size, ctime and mtime. The server binds to loopback. Managed launches check idle state before and after hashing and stop on junction temperature ≥95 °C or loss of that sensor.

For Qwen's optional head, place [the published 1207 Q8 GGUF](https://huggingface.co/Goldd1/Qwen4-35B-A3B-MTP-GGUF) at `heads/mtp-Qwen4-35B-A3B-1207-Q8_0.gguf` relative to the engine directory's parent. The built-in profile passes `--mtp-file none` to prevent discovery of sibling files. The external head has its own gap and draft vocabulary. A comparison at matched depth measures the whole head configuration.

```bash
# Short screening only
python3 -m lab.tuning.campaign "$q" runs/q-short reference head2 head4 d1 d3 q8 \
  --card 0 --depths 0 --repeat 1 --execute
python3 -m lab.tuning.campaign "$g" runs/g-short reference d4 d8 q8 \
  --card 1 --depths 0 --repeat 1 --execute

# One queued slot against three slots, with decode batch caps 3 and 6
python3 -m lab.tuning.campaign "$g" runs/g-multi reference slots3 batch6 \
  --card 1 --depths 0 --tasks code --context 16384 --clients 3 --repeat 1 --execute

# Matched long and short tasks, 70 measured requests per configuration
python3 -m lab.tuning.campaign "$q" runs/q-full reference d3 head4 plain --card 0 --execute
python3 -m lab.tuning.campaign "$g" runs/g-full reference d4 d8 plain --card 1 --execute
```

The runner continues after failed grades and exits with status 2 at the end if any failed. Startup or transport errors abort the sequence. Do not mix output from different campaigns. For three slots the supplied sweep limits context to 16,384 per slot, including on the single-slot comparator. The cap is a conservative test budget. Check peak VRAM before increasing it. Batch caps affect decode scheduling. A requested slot count alone does not demonstrate simultaneous execution.

## Audit offline

```bash
python3 -m lab.tuning runs/q-full --registry runs/qualified
python3 -m lab.tuning.summary runs/q-short/reference runs/q-full/reference
```

The first command reports every measured profile, including rejected ones. It writes a new registry entry only for an eligible improvement. Each entry covers one hardware and driver build, engine and model digest set, workload and context. Exact GGUF hashes bind all tensor shapes and types, including mixed quantization. A driver, model, template, binary or workload change calls for a fresh run. The registry has no production loader.

- Require a complete matching matrix with at least five repeats, short code and tool cases, a repository replay with follow-up, and an 8K or longer edit with follow-up. Check measured prompt lengths and reject substantial cold cache reuse. Use temperature zero. Compare inputs and response fingerprints on every turn, including reasoning, visible text, tool function payloads and finish reason. Ignore generated tool IDs. A changed answer also changes the following input.
- Require every automated grade to pass, including exact OK follow-ups or ABORT for the repository case. Missing fingerprints, ungraded prose, truncated generations, unsafe temperatures and reduced KV precision veto selection. Investigate any drift separately. A difference alone does not establish a quality loss.
- Compare total request latency including queueing. Require a strict improvement and no worse nearest-rank p95 for first-token or completion latency, pooled and per task, depth, client count and turn. With five repeats p95 is the slowest sample. Treat small differences cautiously.
- Keep production unchanged until representative repository replays, open-ended review and stability tests also pass. The automated set uses synthetic log padding. It cannot certify identical behavior on arbitrary prompts.

## Repository replay

The optional single-task command below isolates a port reuse regression from commit `1728999`. The current default matrix also includes this case. It uses a frozen source excerpt and compares the proposed fix with a known Python AST. Generated code is never executed. A second question tests whether an active listener should stop the launch. The runner records a separate answer fingerprint so reasoning changes can be distinguished from changes to the final payload. The full response fingerprint still governs fidelity.

```bash
python3 -m lab.tuning.campaign "$q" runs/q-replay reference d3 plain --card 0 --depths 0 --tasks repo --execute
```
