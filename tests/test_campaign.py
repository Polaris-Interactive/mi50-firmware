import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab.managed import artifact
from lab.tuning.campaign import candidates, main
from lab.tuning.sessions import reference

SPECS = Path("lab/tuning/specs")
QWEN = SPECS / "qwen4-tune.json"
GLIMMER = SPECS / "glimmer-tune.json"


class Campaign(unittest.TestCase):
    def test_session_profiles(self):
        for spec in (QWEN, GLIMMER):
            profile = reference(spec, 2, 16384, 0)
            self.assertTrue(profile["ruby_sessions"])
            self.assertEqual(profile["kv"], "f16")
            self.assertEqual(profile["checkpoint_mb"], 0)
            self.assertEqual(profile["slots"], 2)
            self.assertEqual(profile["context"], 16384)
            for args in [(3, None, 0), (1, None, -1), (2, None, 4097), (2, 200000, 0)]:
                with self.assertRaises(ValueError):
                    reference(spec, *args)

    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory())) / "test"

    def plan(self, spec, *names, **kwargs):
        stream = io.StringIO()
        with redirect_stdout(stream):
            main(
                [
                    str(spec),
                    str(self.out),
                    "reference",
                    *names,
                    "--card",
                    "0",
                    *kwargs.get("extra", []),
                ]
            )
        self.assertFalse(self.out.exists())
        return [json.loads(line) for line in stream.getvalue().splitlines()]

    def test_isolated_heads(self):
        base, external, plain = self.plan(QWEN, "head2", "plain")
        self.assertEqual(base["command"][-1], "none")
        self.assertEqual(external["command"][-1], external["profile"]["draft_file"])
        self.assertEqual(base["profile"]["sha256"], external["profile"]["sha256"][:-1])
        self.assertEqual(plain["profile"]["draft_depth"], 0)
        self.assertEqual(plain["profile"]["sha256"], base["profile"]["sha256"])

    def test_dflash(self):
        base, shallow, medium, plain = self.plan(GLIMMER, "d4", "d8", "plain")
        self.assertEqual(
            [x["command"][-1] for x in (base, shallow, medium)], ["15", "4", "8"]
        )
        self.assertEqual(plain["env"]["G9_GL_SPEC"], "0")
        self.assertEqual(len(plain["profile"]["sha256"]), 2)

    def test_sweep_limits(self):
        with self.assertRaises(ValueError):
            self.plan(QWEN, "batch6")
        base, three, six = self.plan(
            GLIMMER, "slots3", "batch6", extra=["--context", "16384", "--clients", "3"]
        )
        self.assertEqual([x["profile"]["slots"] for x in (base, three, six)], [1, 3, 3])
        self.assertEqual(six["profile"]["batch_max"], 6)
        for names in [["d3"], ["reference", "reference"], ["reference", "../escape"]]:
            with self.assertRaises(ValueError):
                candidates(QWEN, names)

    def test_fresh_results_and_failed_grades(self):
        args = [str(QWEN), str(self.out), "reference", "d3", "--card", "0", "--execute"]
        with (
            redirect_stdout(io.StringIO()),
            patch("lab.tuning.campaign.time.sleep"),
            patch("lab.tuning.campaign.run.execute", side_effect=[2, 0]) as run,
        ):
            self.assertEqual(main(args), 2)
            self.assertEqual(run.call_count, 2)
            with self.assertRaises(FileExistsError):
                main(args)

    def test_hash_invalidated_on_replace(self):
        a = self.out.with_suffix(".gguf")
        a.write_bytes(b"GGUFdata")
        original = artifact(a)
        self.out.write_bytes(b"GGUFedit")
        self.out.replace(a)
        self.assertNotEqual(original["sha256"], artifact(a)["sha256"])
