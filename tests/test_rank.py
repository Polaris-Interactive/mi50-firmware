import json
import tempfile
import unittest
from itertools import product
from pathlib import Path

from lab.tuning.__main__ import audit
from lab.tuning.rank import rank
from lab.tuning.summary import summarize


class Ranking(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.run_data("base", 10)

    def run_data(self, name, seconds=5, change=None, **options):
        config = {
            "engine": "ruby",
            "model": "q",
            "quant": "q4",
            "card": 0,
            "trace": False,
            "max_tokens": 512,
            "no_warmup": False,
            "followup": True,
            "repeat": 5,
            "tasks": ["edit", "code", "tool", "repo"],
            "depths": [0, 8192],
            "clients": [1],
            "seed": 42,
            "tokens_per_line": 16,
        }
        config.update(options)
        rows = []
        for task, depth, clients in product(
            config["tasks"], config["depths"], config["clients"]
        ):
            states = ["cold"]
            if task != "tool" and config["followup"]:
                states.append("followup")
            for run, agent, state in product(
                range(config["repeat"]), range(clients), states
            ):
                rows.append(
                    {
                        "task": task,
                        "depth": depth,
                        "parallel": clients,
                        "run": run,
                        "agent": agent,
                        "cache_state": state,
                        "usage": {"prompt_tokens": depth + 100},
                        "timings": {"cache_n": 0},
                        "request_sha256": f"in{len(rows)}",
                        "answer_sha256": f"final{len(rows)}",
                        "response_sha256": f"out{len(rows)}",
                        "grade": {"passed": True},
                        "elapsed_s": seconds,
                        "ttft_s": 1,
                        "batch_id": str(len(rows)),
                        "batch_s": seconds,
                        "finish_reason": "stop",
                    }
                )
        manifest = {
            "config": config,
            "status": "complete",
            "expected_requests": len(rows),
            "completed": len(rows),
            "failed_checks": 0,
            "kernel": "linux",
            "gpu": {"card": 0, "power_cap_w": 150, "driver_build_id": "kernel-amdgpu"},
            "sources": {"run.py": "abc"},
            "telemetry": {"peak_junction_c": 85},
            "profile": {
                "sha256": ["ruby", "a", "b"],
                "engine_tables": {},
                "context": 16384,
                "kv": "f16",
                "revision": "123",
                "weights": ["a", "b"],
                "draft_method": "mtp",
                "draft_depth": 2,
            },
            "artifacts": [{"sha256": v} for v in ("ruby", "a", "b")],
        }
        if change:
            change(manifest, rows)
        path = self.root / name
        path.mkdir(exist_ok=True)
        (path / "manifest.json").write_text(json.dumps(manifest))
        (path / "requests.jsonl").write_text("\n".join(map(json.dumps, rows)))

    def result(self, minimum=5):
        result = rank(self.root, "base", minimum)
        json.dumps(result, allow_nan=False)
        return result["winner"], {r["name"]: r for r in result["rows"]}

    def test_completion_and_external_drafts(self):
        def external(m, rows):
            m["profile"].update(draft_file="alt", draft_depth=3)
            m["artifacts"].append({"sha256": "alt"})
            m["profile"]["sha256"].append("alt")
            rows.reverse()

        (self.root / "notes").mkdir()
        (self.root / "notes" / "manifest.json").write_text("{}")
        self.run_data("mtp", 4, external)
        self.run_data("slower", 6)
        self.run_data("tie", 10)
        winner, rows = self.result()
        self.assertEqual(winner, "mtp")
        self.assertEqual(list(rows), ["mtp", "slower", "base", "tie"])
        self.assertEqual(rows["mtp"]["total_elapsed_s"], 280)
        self.assertEqual(rows["mtp"]["response_mismatches"], 0)
        self.assertTrue(rows["tie"]["reasons"])

    def test_screening_counts(self):
        def changes(m, rows):
            rows[1]["response_sha256"] = "changed"
            del rows[2]["response_sha256"]
            rows[3]["request_sha256"] = "different"
            rows[1]["grade"]["passed"] = None

        self.run_data("candidate", change=changes)
        winner, rows = self.result()
        self.assertIsNone(winner)
        row = rows["candidate"]
        self.assertEqual(row["response_mismatches"], 2)
        self.assertEqual(row["request_mismatches"], 1)
        self.assertEqual(row["failed_grades"], 1)
        self.assertEqual(row["median_elapsed_s"], 5)

    def test_independent_vetoes(self):
        for name, change in {
            "answer": lambda m, r: r[0].update(answer_sha256="changed"),
            "response": lambda m, r: r[1].update(response_sha256="changed"),
            "request": lambda m, r: r[1].update(request_sha256="changed"),
            "followup": lambda m, r: r[1].update(grade={"passed": 1}),
            "duplicate": lambda m, r: r.__setitem__(1, r[0]),
            "missing": lambda m, r: r.pop(),
            "failed": lambda m, r: m.update(status="failed"),
            "stop": lambda m, r: m.update(safety_stop="sensor lost"),
            "thermal": lambda m, r: m["telemetry"].update(peak_junction_c=95),
            "unknown": lambda m, r: m.pop("telemetry"),
            "precision": lambda m, r: m["profile"].update(kv="q8_0"),
            "context": lambda m, r: m["profile"].update(context=12000),
            "revision": lambda m, r: m["profile"].update(revision="changed"),
            "cache": lambda m, r: [row["timings"].update(cache_n=8000) for row in r],
            "length": lambda m, r: [row["usage"].update(prompt_tokens=5) for row in r],
            "finish": lambda m, r: r[0].pop("finish_reason"),
            "binary": lambda m, r: m["artifacts"][0].update(sha256="other"),
            "shard": lambda m, r: m["artifacts"][-1].update(sha256="other"),
            "extra": lambda m, r: m["artifacts"].append({"sha256": "other"}),
            "gpu": lambda m, r: m["gpu"].update(card=1),
            "kernel": lambda m, r: m.update(kernel="other"),
            "source": lambda m, r: m["sources"].update(extra="new"),
            "elapsed": lambda m, r: r[1].update(elapsed_s=11),
            "first": lambda m, r: r[1].update(ttft_s=2),
            "invalid": lambda m, r: r[1].update(ttft_s=float("nan")),
        }.items():
            self.run_data(name, change=change)
        self.run_data("trace", trace=True)
        self.run_data("engine", engine="other")
        winner, rows = self.result()
        self.assertIsNone(winner)
        for name, row in rows.items():
            if name != "base":
                self.assertTrue(row["reasons"], name)
                self.assertEqual(row["median_elapsed_s"], 5)
        self.assertEqual(rows["elapsed"]["p95_elapsed_s"], 5)
        self.assertIn("p95 elapsed_s regression", rows["elapsed"]["reasons"])

    def test_promotion_matrix(self):
        for options in (
            {"tasks": ["edit", "tool", "code"]},
            {"tasks": ["edit", "tool", "repo"]},
            {"tasks": ["edit", "code", "repo"]},
            {"depths": [0]},
            {"depths": [8192]},
            {"followup": False},
            {"repeat": 2},
        ):
            with self.subTest(options=options):
                self.run_data("base", 10, **options)
                self.run_data("fast", 5, **options)
                self.assertIsNone(self.result()[0])
        self.assertEqual(self.result(2)[0], "fast")

    def test_bad_reference(self):
        self.run_data("base", 10, lambda m, r: r[0].pop("response_sha256"))
        self.run_data("fast")
        winner, rows = self.result()
        self.assertIsNone(winner)
        self.assertIn("ineligible baseline", rows["fast"]["reasons"])
        with self.assertRaises(ValueError):
            rank(self.root, "absent")

    def test_registry(self):
        def pin(m, rows):
            m["profile"].update(
                sha256=[a["sha256"] for a in m["artifacts"]], engine_tables={}
            )

        store = self.root / "registry"
        self.run_data("base", 10, pin)
        self.assertIsNone(audit(self.root, "base", store)["winner"])
        self.assertFalse(store.exists())
        self.run_data("fast", 5, pin)
        report = audit(self.root, "base", store)
        self.assertEqual(report["winner"], "fast")
        record = json.loads((store / (report["key"] + ".json")).read_text())
        self.assertEqual(record["scope"]["artifacts"], ["ruby", "a", "b"])
        with self.assertRaises(FileExistsError):
            audit(self.root, "base", store)
        self.run_data("fast", 5, lambda m, r: m["profile"].pop("sha256"))
        self.assertIsNone(audit(self.root, "base", store)["winner"])

    def test_summary_separates_answer_and_reasoning(self):
        def changed(m, rows):
            rows[0]["response_sha256"] = "reasoning"
            rows[1]["response_sha256"] = "other"
            rows[1]["answer_sha256"] = "answer"

        self.run_data("fast", 5, changed)
        row = next(summarize(self.root, "base"))
        self.assertEqual(row["response_changes"], 2)
        self.assertEqual(row["answer_changes"], 1)
        self.assertEqual(row["cold_batch_median_s"], 5)
        self.assertFalse(row["winner"])
