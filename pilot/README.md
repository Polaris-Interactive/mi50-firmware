# Legacy MI50 pilot

## Verify the archived summary

From the repository root, use Python 3.9+ with the standard library.

```sh
python3 pilot/summarize.py | diff -u results/pilot/summary.csv -
```

With no arguments the script reads [the pilot archive](../results/pilot/).
For a subset, pass explicit JSONL paths. Each needs its matching TSV.
The summary pools filenames ending in `full` and `repeat`, reports medians
by parallelism and target depth, and takes peak junction temperature across
the pooled trials. Use `actual_prompt_tokens` for the measured length.

## Replay Qwen4 UD-Q5_K_M

Use the prepared Linux MI50 host with Bash and Python 3.9+. Place this
directory at `~/mi50-speed/pilot`, alongside the extracted `ruby/` and
`mix/` engines. Verify the engines from `~/mi50-speed` with
`sha256sum -c results/pilot/engines.sha256` if the archive is present.
Each engine needs exactly one `opt/rocm/core-*/` directory.

The launcher requires both shards in
`/srv/models/Qwen4-35B-A3B-GGUF/UD-Q5_K_M/` and passes the first to the engine.

- `Qwen4-35B-A3B-UD-Q5_K_M-00001-of-00002.gguf`
- `Qwen4-35B-A3B-UD-Q5_K_M-00002-of-00002.gguf`

Use an idle card with less than 1 GiB VRAM in use and a 150 W cap.
The server binds to loopback on port 18976 for card 0 or 18977 for card 1.
The monitor requests shutdown at 95 °C junction or after 20 minutes.

Run these commands sequentially in a fresh output directory. Each trial
starts a new server. Keep the order of depths and the default cache length.

```sh
cd ~/mi50-speed
mkdir q5-replay && cd q5-replay || exit 1
export CARD=0
unset CACHE_LINES
python3 ../pilot/trial.py qr0full ruby q 0 114688 1 0 32768 98304
python3 ../pilot/trial.py qr0repeat ruby q 0 114688 1 98304x 32768x
python3 ../pilot/trial.py qr3 ruby q 2 8192 3 0p
python3 ../pilot/trial.py ql0 mix q 0 114688 1 0 32768 98304
python3 ../pilot/trial.py qr2full ruby q 2 114688 1 0 32768 98304 tool cache
python3 ../pilot/trial.py qr2repeat ruby q 2 114688 1 98304x 32768x
python3 ../pilot/trial.py ql2 mix q 2 114688 1 0 32768 98304 tool cache
python3 ../pilot/summarize.py ./*.jsonl
```

Arguments are `LABEL ENGINE MODEL DRAFT_DEPTH CTX SLOTS TEST...`.
For Qwen, depth 0 disables MTP and 2 enables two draft tokens.
The streaming workload uses temperature zero and a 160-token limit.
Test `0` runs five short prompts. A positive target runs once, `x` adds
runs 1–4, and `p` starts three clients together. The `qr3` label refers
to slots. Inspect `.checks` for tool validity, cache reuse and errors.
The other outputs are server logs, JSONL measurements and TSV telemetry
(Unix time, junction °C, VRAM bytes). Existing labels are protected.

See [the pilot report](../BENCHMARKS.md) for engine versions and Glimmer
commands. For `g`, put the files named in [muse.sha256](../results/pilot/muse.sha256)
beside the engine directories. Only drafted runs require DFlash.
