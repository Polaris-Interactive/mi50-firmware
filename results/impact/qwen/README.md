# Qwen4 35B A3B UD-Q4_K_XL on MI50 card 1

Ruby g9-gen MTP2, greedy, one sequence, no thinking, 4096 context.
The main comparison uses three rounds of five modes on four prompts with
one excluded warm-up. The model stays resident and each sequence resets.
See [implementation and reproduction](../../../kernels/qwen/README.md).

| Mode | Three edits, decode tok/s | Prefill + decode seconds |
|---|---:|---:|
| Ruby MTP2 | 237.01 | 7.526 |
| Wider Ruby lookup | 256.04 | 7.121 |
| Ruby suffix | 273.05 | 6.831 |
| Prompt copy | 290.87 | 6.543 |
| Prompt copy with substitution (IMPACT_COPY=2) | 302.86 | 6.367 |

The three edits total 1,279 output tokens. Rates use summed per-prompt
median durations. The best variant gains 27.78% in decode throughput and
18.20% including prefill. Fresh interval-merging code saw zero copies and
a 0.26% difference, consistent with noise. This experiment measures the
CLI on short Python tasks. Sampling, concurrency and long
contexts are outside its scope.

## Verification

All 60 measured cases and the warm-up matched the emitted MTP2 token IDs
and the unmodified binary's output bytes for their respective prompts.
All four outputs parsed as Python and all three edits matched the requested
changes. The fresh-generation example was checked for syntax and output
agreement only. Its generated assertions were not executed.

The [per-case timings](timings.csv) and [summary](summary.csv) were
recomputed offline from [the log](run.log) and [stdout](run.out).
The percentages above measure throughput. Elapsed prefill plus decode
time fell 15.4% from 7.526 to 6.367 seconds.

The raw log contains all generated IDs. Byte lengths delimit run.out.
The stock files come from separate runs of the unmodified Phase 4 binary.
The report checks IDs against the default MTP2 path, bytes against stock,
Python syntax, and the requested edits ignoring trailing whitespace.
Use the copies/proposed/kept counters for copy acceptance. Ruby's default
depth-based percentage can exceed 100% when lookup drafts exceed depth 2.

## Local HTTP follow-up

The [HTTP comparison](http/summary.csv) tested a separate integration of the same proposal logic in Ruby's single-slot server with MTP2 and 114,688 tokens of configured context. Each request used an independent session and disabled thinking. One run in each order gave six measurements per prompt per arm. The edit set improved from 231.3 to 304.2 tokens/s. All responses matched by fingerprint, including completion reason. Fresh code generation changed from 179.8 to 178.6 tokens/s.

The tested executable digest is in [qcopy2.sha256](http/qcopy2.sha256). Ruby defaults to n-gram lookup. An earlier prototype never activated because it required n-grams to be off. The final adapter checks available space for deferred MTP state directly. It activated on all 18 edit requests. Reproduce with [the HTTP harness](../../../kernels/impact/README.md). These are localhost tests on short workloads.

SHA256SUMS records the original remote build inputs. The local Python scripts were subsequently formatted. Treat the archived hashes as provenance for the run.
