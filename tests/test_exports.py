"""Contract fixtures derived from upstream writers, without simulators or models."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from roborundiff.read import read_run

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_rlinf_coverage_trace(tmp_path):
    result = subprocess.run(
        [sys.executable, "-I", EXAMPLES / "rlinf_coverage.py"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "ranks version recorded unique repeats missing unexpected",
        *[
            f"{ranks} {row}"
            for ranks in (1, 2, 4, 8)
            for row in ("before 512 384 128 116 0", "after 500 500 0 0 0")
        ],
    ]
    assert not list(tmp_path.iterdir())


def test_rlinf_export_preserves_counted_trials(tmp_path):
    dst = tmp_path / "trial-files"
    cmd = [sys.executable, EXAMPLES / "rlinf_coverage.py", "--out", dst]
    subprocess.run(cmd, check=True, capture_output=True)
    assert (dst / "plan.toml").exists()
    bad_sets = []
    for ranks in (1, 2, 4, 8):
        for version in ("before", "after"):
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "roborundiff",
                    "audit",
                    dst / f"{version}_{ranks}.jsonl",
                    "--plan",
                    dst / "plan.toml",
                    "--json",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            assert result.returncode == (2 if version == "before" else 0)
            data = json.loads(result.stdout)
            if version == "before":
                missing = {f["case_id"] for f in data["findings"] if f["code"] == "missing_case"}
                assert len(missing) == 116
                assert data["coverage"]["duplicates"] == 128
                bad_sets.append(missing)
            else:
                assert data["coverage"]["matched"] == data["episodes"] == 500
    assert len(set.intersection(*bad_sets)) == 18
    assert subprocess.run(cmd, check=False, capture_output=True).returncode != 0


def test_rlinf_rejects_changed_sources_before_export(tmp_path):
    (tmp_path / "base.env.py").write_text("raise RuntimeError('unexpected code')")
    dst = tmp_path / "out"
    result = subprocess.run(
        [sys.executable, "-I", EXAMPLES / "rlinf_coverage.py", "--sources", tmp_path, "--out", dst],
        text=True,
        check=False,
        capture_output=True,
    )
    assert result.returncode != 0
    assert "checksum mismatch for base.env.py" in result.stderr
    assert not dst.exists()


class ExportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "cases.jsonl"

    def export(self, *args):
        return subprocess.run(
            [sys.executable, EXAMPLES / "export.py", *args, "--out", self.out],
            check=False,
            text=True,
            capture_output=True,
        )

    def test_openpi_identity_restarts_per_task(self):
        path = self.root / "client.log"
        path.write_text(
            "INFO:root:Task suite: libero_goal\n"
            "  0%|   |\rINFO:root:\nTask: open drawer\nINFO:root:Starting episode 1...\n"
            "INFO:root:Success: True\nINFO:root:# episodes completed so far: 1\n"
            "INFO:root:\nTask: close drawer\nINFO:root:Starting episode 1...\n"
            "INFO:root:Success: False\nINFO:root:Total episodes: 2\n"
        )
        result = self.export("openpi", path, "--seed", "7")
        self.assertEqual(result.returncode, 0, result.stderr)
        a, b = read_run(self.out)
        self.assertEqual(a.case_id, 'openpi/["libero_goal","open drawer",0,7]')
        self.assertTrue(a.success)
        self.assertFalse(b.success)
        self.assertNotEqual(a.case_id, b.case_id)
        self.assertIn("client.log:6", a.source)
        self.assertIsNone(a.claim)

    def test_openpi_incomplete(self):
        path = self.root / "client.log"
        valid = "INFO:root:Task suite: libero_goal\nTask: open\nINFO:root:Starting episode 1...\nINFO:root:Success: True\nINFO:root:Total episodes: 1\n"
        for invalid in [
            valid.split("Total")[0],
            valid.replace("episodes: 1", "episodes: 2"),
            valid.replace("episode 1", "episode 2"),
            valid.replace("True", "pending"),
            valid.replace("Task: open", ""),
            valid + valid,
            valid.replace("Task: open", "Task: open\nERROR:root:Caught exception: failed"),
        ]:
            with self.subTest(log=invalid):
                path.write_text(invalid)
                p = self.export("openpi", path, "--seed", "7")
                self.assertEqual(p.returncode, 2, p.stderr)
                self.assertNotIn("Traceback", p.stderr)
                self.assertFalse(self.out.exists())

    def test_robotuse_verifier(self):
        runs = self.root / "runs"
        for seed, claim in enumerate((None, "failed", "completed")):
            d = runs / str(seed) / "episode"
            d.mkdir(parents=True)
            summary = {
                "task": "BananaInBowlTask",
                "environment": "robolab",
                "robot_profile": "arm",
                "seed": seed,
                "task_success": False,
                "verifier_evaluated": True,
                "orchestrator_status": "completed",
                "tool_calls": 9,
                "motion_speed_scale": 1.5,
                "model": "local",
                "provider": "cpu",
                "manipulation": {"playbook": {"version": 0, "sha256": "abc"}},
                "orchestrator_result": {"status": claim, "verified": False} if claim else None,
            }
            (d / "summary.json").write_text(json.dumps(summary))
            (d / "verifier.json").write_text('{"evaluated":true,"task_success":false,"error":null}')
            (d / "events.jsonl").write_text("unrelated")
        p = self.export("robotuse", runs)
        self.assertEqual(p.returncode, 0, p.stderr)
        a, b, c = read_run(self.out)
        self.assertFalse(a.conflict)
        self.assertIsNone(a.claim)
        self.assertEqual(b.claim, "failure")
        self.assertTrue(c.conflict)
        self.assertIn("2/episode/verifier.json", c.source)
        self.assertIsNone(c.model_calls)
        self.assertEqual(c.conditions["motion_speed_scale"], 1.5)
        self.assertEqual(c.conditions["model"], "local")
        self.assertEqual(c.conditions["playbook_sha256"], "abc")
        self.assertEqual(c.conditions["playbook_version"], 0)
        self.assertEqual(c.case_id, 'robotuse/["robolab","arm","BananaInBowlTask",2]')

    def test_robotuse_missing_evidence(self):
        d = self.root / "run"
        d.mkdir()
        summary = {
            "task": "t",
            "seed": 1,
            "environment": "sim",
            "robot_profile": "arm",
            "task_success": False,
            "verifier_evaluated": True,
        }
        verdict = {"evaluated": True, "task_success": False}
        for changes, errors in [
            ({}, {"evaluated": False}),
            ({}, {"task_success": 0}),
            ({"task_success": True}, {}),
            ({"first_grasp_only": True}, {}),
            ({"plan_only": True}, {}),
            ({"error": "aborted"}, {}),
            ({"seed": None}, {}),
            ({"orchestrator_result": {"status": "n/a"}}, {}),
            ({}, {"error": "timeout"}),
            ({"verifier_evaluated": False}, {}),
        ]:
            with self.subTest(changes=changes, errors=errors):
                (d / "summary.json").write_text(json.dumps(dict(summary, **changes)))
                (d / "verifier.json").write_text(json.dumps(dict(verdict, **errors)))
                p = self.export("robotuse", d)
                self.assertEqual(p.returncode, 2, p.stderr)
                self.assertNotIn("Traceback", p.stderr)
                self.assertFalse(self.out.exists())
        (self.root / "unfinished").mkdir()
        (d / "summary.json").write_text(json.dumps(summary))
        self.assertEqual(self.export("robotuse", self.root).returncode, 2)
        self.assertFalse(self.out.exists())

    def test_libero_preserves_slots(self):
        from examples.libero_export import save_episodes

        target = self.root / "run" / "eval.stats"
        data = {
            "suite": "libero_10",
            "task_id": 1,
            "task_file": "task.bddl",
            "seed": 7,
            "indices": [0, 1, 0],
            "dones": [False, True, True],
            "max_steps": 220,
        }
        path = save_episodes(target, **data)
        self.assertEqual(path, target.with_suffix(".jsonl"))
        rows = list(read_run(path))
        self.assertEqual([r.success for r in rows], [False, True, True])
        self.assertEqual(rows[2].case_id, 'libero-vector/["libero_10",1,"task.bddl",7,0,2]')
        self.assertIsNone(rows[1].steps)
        self.assertEqual(rows[1].conditions["max_steps"], 220)
        with self.assertRaises(FileExistsError):
            save_episodes(target, **data)
        with self.assertRaises(ValueError):
            save_episodes(self.root / "bad.stats", **dict(data, dones=[False]))
        self.assertFalse((self.root / "bad.jsonl").exists())
