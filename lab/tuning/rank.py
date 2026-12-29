"""Rank managed Ruby runs against a fixed reference, retaining screening data."""

import json
import math
from collections import defaultdict
from itertools import product
from pathlib import Path
from statistics import median


def _positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def _p95(values):
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def _artifacts(manifest):
    # managed.build orders the binary, all weight shards, then optional external draft.
    profile = manifest["profile"]
    weights = profile["weights"]
    draft = bool(profile.get("draft_file")) and profile["draft_depth"] > 0
    hashes = [a["sha256"] for a in manifest["artifacts"]]
    if not weights or len(hashes) != 1 + len(weights) + int(draft) or not all(hashes):
        raise ValueError("missing or unexpected artifacts")
    if hashes != profile.get("sha256"):
        raise ValueError("unverified artifact pins")
    return hashes[: 1 + len(weights)]


def _inspect(path, minimum, row):
    reasons = row["reasons"]
    manifest = json.loads((path / "manifest.json").read_text())
    if (
        manifest["status"] != "complete"
        or manifest.get("safety_stop")
        or manifest.get("error")
    ):
        reasons.append("incomplete or unstable run")
    peak = (manifest.get("telemetry") or {}).get("peak_junction_c")
    if not _positive(peak) or peak >= 95:
        reasons.append("missing or unsafe junction temperature")

    requests = []
    with (path / "requests.jsonl").open() as stream:
        for line in stream:
            try:
                requests.append(json.loads(line))
            except json.JSONDecodeError:
                reasons.append("malformed request")
    if (
        not requests
        or len(requests) != manifest["completed"]
        or len(requests) != manifest["expected_requests"]
    ):
        reasons.append("incomplete request count")
    for field in ("elapsed_s", "ttft_s"):
        values = [r.get(field) for r in requests if _positive(r.get(field))]
        if len(values) != len(requests):
            reasons.append(f"invalid {field}")
        if values:
            row[f"median_{field}"] = median(values)
            row[f"p95_{field}"] = _p95(values)
            if field == "elapsed_s":
                row["total_elapsed_s"] = math.fsum(values)

    config = manifest["config"]
    if config["engine"] != "ruby" or config["trace"]:
        reasons.append("requires untraced Ruby")
    row["failed_grades"] = sum(
        (r.get("grade") or {}).get("passed") is not True for r in requests
    )
    if any(r.get("finish_reason") not in ("stop", "tool_calls") for r in requests):
        reasons.append("incomplete generation")
    if row["failed_grades"] or manifest.get("failed_checks"):
        reasons.append("failed or ungraded requests")

    pairs = {}
    groups = defaultdict(list)
    for r in requests:
        key = tuple(
            r[k] for k in ("task", "depth", "parallel", "cache_state", "run", "agent")
        )
        pairs[key] = r
        groups[key[:4]].append(r)
    expected = {
        (task, depth, clients, state, run, agent)
        for task, depth, clients in product(
            config["tasks"], config["depths"], config["clients"]
        )
        for state in (
            ("cold", "followup") if config["followup"] and task != "tool" else ("cold",)
        )
        for run in range(config["repeat"])
        for agent in range(clients)
    }
    if len(pairs) != len(requests) or pairs.keys() != expected:
        reasons.append("duplicate or incomplete workload matrix")
    if not manifest["gpu"].get("driver_build_id"):
        reasons.append("unknown driver build")
    if manifest["gpu"].get("power_cap_w") != 150:
        reasons.append("unexpected power cap")
    if manifest["profile"].get("kv") != "f16":
        reasons.append("reduced KV precision is screening only")
    for r in requests:
        if r["cache_state"] != "cold" or not r["depth"]:
            continue
        prompt = r.get("usage", {}).get("prompt_tokens")
        cached = r.get("timings", {}).get("cache_n")
        if not _positive(prompt) or prompt < r["depth"] * 0.95:
            reasons.append("missing or short long-context input")
            break
        if type(cached) is not int or not 0 <= cached <= 0.05 * prompt:
            reasons.append("unknown or substantial cold cache reuse")
            break
    if config["repeat"] < minimum:
        reasons.append("insufficient repeats")
    if not any(t == "edit" and d >= 8192 and s == "followup" for t, d, _, s in groups):
        reasons.append("requires 8k edit with followup")
    if not any(t == "repo" and s == "followup" for t, _, _, s in groups):
        reasons.append("requires repository replay with followup")
    for task in ("tool", "code"):
        if not any(t == task and d == 0 and s == "cold" for t, d, _, s in groups):
            reasons.append(f"requires short {task}")
    tails = {}
    for group, samples in groups.items():
        for field in ("elapsed_s", "ttft_s"):
            if all(_positive(r.get(field)) for r in samples):
                tails[group, field] = _p95([r[field] for r in samples])
    return manifest, pairs, tails


def _compare(reference, sample, baseline_row, row):
    base, old, tails = reference
    manifest, new, current = sample
    reasons = row["reasons"]
    for field, count in (
        ("request_sha256", "request_mismatches"),
        ("response_sha256", "response_mismatches"),
    ):
        row[count] = sum(
            not old.get(key, {}).get(field)
            or old[key][field] != new.get(key, {}).get(field)
            for key in old.keys() | new.keys()
        )
        if row[count]:
            reasons.append(f"missing or different {field}")
    if all(r.get("answer_sha256") for r in [*old.values(), *new.values()]):
        row["answer_mismatches"] = sum(
            old.get(key, {}).get("answer_sha256")
            != new.get(key, {}).get("answer_sha256")
            for key in old.keys() | new.keys()
        )
        if row["answer_mismatches"]:
            reasons.append("different final answers")
    if manifest["profile"].get("engine_tables") != base["profile"].get("engine_tables"):
        reasons.append("different engine tuning tables")
    for field in ("context", "revision", "kv", "draft_method"):
        if (
            not base["profile"].get(field)
            or manifest["profile"].get(field) != base["profile"][field]
        ):
            reasons.append(f"missing or different {field}")
    for field in ("kernel", "gpu", "sources"):
        if not base.get(field) or manifest.get(field) != base[field]:
            reasons.append(f"missing or different {field}")
    for field in (
        "model",
        "quant",
        "card",
        "max_tokens",
        "no_warmup",
        "followup",
        "tasks",
        "depths",
        "clients",
        "repeat",
        "seed",
        "tokens_per_line",
    ):
        if manifest["config"][field] != base["config"][field]:
            reasons.append(f"different {field}")
    for field in ("elapsed_s", "ttft_s"):
        pooled = row[f"p95_{field}"]
        original = baseline_row[f"p95_{field}"]
        if (pooled and original and pooled > original) or any(
            k[1] == field and current[k] > tails[k]
            for k in current.keys() & tails.keys()
        ):
            reasons.append(f"p95 {field} regression")
    if _artifacts(manifest) != _artifacts(base):
        reasons.append("different binary or weights")


def rank(root: Path, baseline: str, min_repeats: int = 5) -> dict:
    """Return all runs by summed request latency. Only strict improvements can win."""
    if min_repeats < 1:
        raise ValueError("min_repeats must be positive")
    paths = {
        p.name: p
        for p in root.iterdir()
        if (p / "manifest.json").is_file() and (p / "requests.jsonl").is_file()
    }
    if baseline not in paths:
        raise ValueError(f"unknown baseline {baseline}")
    rows = []
    reference = None
    for name in [baseline, *sorted(paths.keys() - {baseline})]:
        row = {
            "name": name,
            "reasons": [],
            "total_elapsed_s": None,
            "median_elapsed_s": None,
            "p95_elapsed_s": None,
            "median_ttft_s": None,
            "p95_ttft_s": None,
            "request_mismatches": None,
            "response_mismatches": None,
            "failed_grades": None,
            "answer_mismatches": None,
        }
        rows.append(row)
        try:
            sample = _inspect(paths[name], min_repeats, row)
            if name == baseline:
                reference = sample
            if reference is not None:
                _compare(reference, sample, rows[0], row)
            if name != baseline:
                if rows[0]["reasons"]:
                    row["reasons"].append("ineligible baseline")
                elif (
                    row["total_elapsed_s"] is not None
                    and row["total_elapsed_s"] >= rows[0]["total_elapsed_s"]
                ):
                    row["reasons"].append("no completion time improvement")
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
        ) as exc:
            row["reasons"].append(f"invalid run: {exc}")
    rows.sort(key=lambda r: (r["total_elapsed_s"] or math.inf, r["name"]))
    winner = next(
        (r["name"] for r in rows if r["name"] != baseline and not r["reasons"]), None
    )
    return {"winner": winner, "rows": rows}
