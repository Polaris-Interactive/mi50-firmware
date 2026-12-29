# Phase 1 · MI50 performance lab

Use Python 3.11+ and the standard library. The runner speaks streaming OpenAI chat completions. It also starts the two engines installed for the pilot on pol-ia-1. Model paths, CPU embedding placement, draft protocol, context size and slots live in [profiles](profiles). No firmware or service changes are needed.

For pinned Ruby comparisons see [Phase 2 tuning](tuning/README.md).

## Check the lab

From the checkout root, run these commands. Tests start temporary servers on loopback. They require no GPU or API key.

```bash
python3.11 -m unittest discover
python3.11 -m lab.report results/pilot/*.jsonl > /tmp/mi50-pilot.csv
```

[Reprocessed pilot](../results/pilot/phase1-pilot.csv) includes all 74 old responses. Refer to the [pilot methodology](../BENCHMARKS.md) for labels, model versions and caveats. Missing fields are blank. The pilot has no aligned batch timestamps or per-request quality grades. [Host samples](../results/host/) are passive sensor checks while live services held VRAM.

## Run on the prepared host

```bash
ssh mi50
cd ~/mi50-speed
export PYTHONPATH="$PWD/phase1"
python3 -m lab.profile sample runs/idle-0 --card 0 --seconds 10
python3 -m lab.run runs/glimmer-smoke --profile phase1/lab/profiles/glimmer-q4.json \
  --card 1 --engine ruby --model glimmer --quant UD-Q4_K_XL \
  --tokens-per-line 16 --depths 0 --clients 1 --tasks edit code tool \
  --repeat 1 --followup --plan
```

Remove `--plan` to execute. The plan checks dimensions and context, without reading weights or contacting a server. Use a fresh output directory for each run. Each managed launch requires an idle MI50 at 150 W and the pilot engine directories `ruby/` and `mix/` under the working directory. The host's DRM and ROCm indices matched at verification. Recheck mapping after hardware changes. Both preflight checks reject occupied cards. The watchdog stops the managed process group at 95 °C junction or sensor loss. External endpoints are never stopped by the lab.

### Matched Qwen4 comparison

After both Q4 shards are complete and card 0 is free, run this from the same directory. Check for idle VRAM between runs. The runner computes weight and executable hashes, which adds startup time outside the measurement.

```bash
for engine in llama.cpp ruby; do
  python3 -m lab.run "runs/q4-$engine" --profile phase1/lab/profiles/qwen4-q4.json \
    --card 0 --engine "$engine" --model qwen4 --quant UD-Q4_K_XL \
    --tokens-per-line 20.6 --depths 0 8192 32768 65536 98304 \
    --clients 1 --tasks edit code prose tool --repeat 5 --followup
done
python3 -m lab.compare runs/q4-llama.cpp runs/q4-ruby
```

Start small. A full grid can take hours. The supplied profiles use one engine slot. Use `--clients 1 3 6` for queue pressure. To measure concurrent slots, raise the profile's slots after calculating VRAM needs. For a 131,072-token input, raise per-slot context beyond the prompt plus generated tokens and template margin. The current profiles deliberately reject that size. The matrix planner checks context, not total VRAM. To disable speculative decoding set draft_depth to zero in a copy of the profile. Pair equal profiles across engines. Repeat with Glimmer using its profile, model name glimmer and 16 tokens per line. Qwen's calibration comes from Q5, so verify Q4's reported lengths.

### Lodestar or a different model

Use an existing, authorized inference key in the named environment variable. The endpoint must be HTTPS or HTTP on loopback. This sends actual inference requests and can trigger a model load. Omit `--card` when the client runs on a different host. The engine and quantization labels here are supplied by the operator.

```bash
python3.11 -m lab.run runs/gateway-smoke \
  --base-url https://ai.polaris-interactive.com/v1 --key-env LODESTAR_API_KEY \
  --model glimmer-ruby --engine ruby --quant UD-Q4_K_XL \
  --tokens-per-line 16 --depths 0 --tasks edit tool --repeat 1 --followup
```

No gateway credentials are stored. Use non-secret profiles and endpoints. The runner records message hashes and timing data, discards generated text and never executes model output. Managed server logs are separate and should be reviewed before sharing.

### Read the output

- **manifest.json** records configuration, source hashes, environment and run status. A failed trial preserves completed batches. Exit 2 on a completed run signals a failed quality check. Check the manifest to distinguish CLI usage errors.
- **requests.jsonl** records task, nominal depth, actual usage, timings, client overlap and grading. TTFT starts at HTTP dispatch and includes queueing and the first visible or reasoning/tool delta. Aggregate throughput divides total output tokens by total complete batch wall time. Client overlap does not prove concurrent execution on the GPU.
- **summary.csv** includes medians and nearest-rank p95. Five observations give a p95 equal to the maximum. Server-reported decode speed takes priority. The fallback uses output tokens and time between first and last streamed output. Batched chunks can distort this estimate.
- **Cache** labels describe the intended request sequence. Each cold request changes a prefix near the start. No service cache is flushed. A follow-up appends the answer and another user turn. Check cached tokens before claiming reuse. The comparator pairs initial requests only and excludes a pair with reported reuse above 5% of a nonzero target. Ratios above 1 favor the candidate. A lost pass deserves investigation even when the candidate is faster.
- **Quality** checks cover an exact repository edit, a constrained Python AST and one structured weather call. Follow-ups now require OK with no tool calls, or ABORT for the optional repository regression case. Truncation or a missing finish reason fails. Complete prose is ungraded. The runner records a SHA-256 digest of each completion including reasoning, final text, tool payloads and finish reason. It omits generated tool IDs. Earlier runs lack these hashes and used a 16-token follow-up limit. Early Phase 2 follow-ups had a 256-token cap. Follow-ups now receive the configured generation budget, including reasoning. These are smoke checks, not a coding-quality evaluation. Long inputs are synthetic logs, not real project histories.
- **samples.jsonl** captures GPU and memory utilization, clocks, VRAM, junction and power every 250 ms where available. Energy integrates device power between valid readings. Joules per output token covers the whole measured workload including prefill and pauses, excludes warm-up and requires at least 95% coverage with known output counts. It includes idle draw. Memory busy percentage is not bandwidth in GB/s.

### Kernel profiling

Add `--trace` to a short managed trial for a separate rocprofv3 run. This requires a compatible profiler runtime and permissions. The profiler can include model initialization and warm-up. Never compare instrumented timings with baseline runs. Rank a captured CSV with:

```bash
python3 -m lab.profile kernels runs/profile/trace/*kernel_trace.csv
```

The ranking sums dispatch durations. Overlapping GPU work counts separately. Verify real counter and trace support on the target runtime before inferring bottlenecks. Ruby dispatch tracing was verified on the MI50 host. Actual memory bandwidth remains unmeasured.

For a single-request trace recorded on the inference host, filter out server initialization and warm-up with the saved monotonic clock interval. Compressed CSV files are supported.

```bash
d=results/dec29/qtrace
python3.11 -m lab.profile kernels "$d/kernels.csv.gz" --request "$d/requests.jsonl" --phase after-first
```

Use `before-first` or `after-first` for a rough phase split, or omit `--phase` for the whole request. The boundary is client-observed TTFT. It includes transport and buffering, so verify kernel identities before attributing a cost exclusively to prefill or decode. Use request and trace timestamps from the same host and clock domain.
