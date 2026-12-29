# MI50 inference lab

Benchmark and optimize local LLM inference on AMD Instinct MI50 GPUs (gfx906). The lab compares Ruby and llama.cpp, measures session reuse, and tests HIP kernels and speculative decoding against a fixed reference. The current workloads are Qwen4 35B A3B and Muse Glimmer 1.5 30B.

The reference host has two 32 GB MI50s capped at 150 W each. Each model runs on one card. The experiments are opt-in. This repository contains no firmware images or model weights and requires no firmware changes.

## Quick start without a GPU

Run from the repository root with Python 3.11 or newer. The Python lab uses the standard library. Tests start temporary loopback servers and need no credentials.

```bash
python3.11 -m unittest discover
python3.11 -m lab.report results/pilot/*.jsonl
```

Preview a Glimmer benchmark without loading weights or contacting a server. The plan prints three batches and five requests, including follow-ups.

```bash
python3.11 -m lab.run runs/glimmer-smoke \
  --profile lab/profiles/glimmer-q4.json --card 1 \
  --engine ruby --model glimmer --quant UD-Q4_K_XL \
  --tokens-per-line 16 --depths 0 --clients 1 \
  --tasks edit code tool --repeat 1 --followup --plan
```

## Run on hardware

1. Read the [lab setup](lab/README.md) and check the [model profiles](lab/profiles/) against local GGUF paths, draft files and available context. Managed runs expect the prepared Linux host with Ruby and llama.cpp installed. The lab also supports an existing streaming OpenAI-compatible endpoint.
2. For a managed run, confirm the GPU index, idle state, power limit and temperature monitoring. Remove `--plan` only on the prepared host. Use a fresh directory under `runs/` for each trial.
3. Compare the same prompts, model files, decoding settings and output budgets. Record the engine revision, cache state, timings, energy and correctness. Keep credentials and private prompts out of committed artifacts.

For native experiments, follow the [HIP build guide](kernels/README.md) for the ROCm toolchain and pinned Ruby sources. [Lodestar](lodestar/README.md) handles service deployment separately.

## Measured results

Local single-client HTTP tests on Ruby 2.2.4 with UD-Q4_K_XL weights, F16 KV and greedy decoding. Rates are generated tokens divided by total decode time. Request time also includes prompt processing.

| Workload | Ruby tok/s | Experimental tok/s | Request time saved |
|---|---:|---:|---:|
| Qwen4 · 18 Python edits | 231.3 | 304.2 | 17.2% |
| Qwen4 · 6 fresh code generations | 179.8 | 178.6 | −0.4% |
| Glimmer · 8 mixed requests | 114.8 | 129.8 | 10.0% |
| Glimmer · 4 held-out prefixes | 58.5 | 63.9 | 7.6% |

All paired response fingerprints matched in these trials. Both Glimmer variants failed the same two exact checks in the mixed set. Qwen's copy optimization helped edits and slightly slowed fresh code. These short tests do not establish production readiness or guarantee unchanged quality on unseen inputs.

See the [HTTP and CLI evidence](results/impact/README.md), [reproduction steps](kernels/impact/README.md) and [public comparison protocol](docs/public-benchmarks.md).

## Repository guide

| Area | Where to start |
|---|---|
| Benchmark runner and profiling | [Lab](lab/README.md) · [Q4 baselines and traces](results/dec29/README.md) |
| Draft settings and quality checks | [Tuning](lab/tuning/README.md) · [Comparison](results/phase2/README.md) · [Ruby options](docs/ruby.md) |
| Multi-session cache reuse | [Replay](lab/SESSIONS.md) · [Results](results/phase3/README.md) · [Staging profiles](lodestar/SESSIONS.md) |
| GPU kernels | [Build and validation](kernels/README.md) · [Trace rankings](results/phase4/rank.md) · [Measurements](results/phase4/README.md) |
| Original pilot | [Report](BENCHMARKS.md) · [Scripts](pilot/README.md) · [Data](results/pilot/) · [Brief](docs/original-brief.md) |
| Next experiments | [Roadmap and quality gates](PLAN.md) · [Optimization research](docs/optimization-research.md) |

Keep raw runs, engine builds, weights and local secrets outside version control. Promote only reviewed evidence to `results/` with the configuration, limitations and reproduction steps. Preserve the reference implementation for unsupported hardware, shapes and workloads.
