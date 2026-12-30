import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ActionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_file = self.root / "robot files $(false).jsonl"
        self.run_file.write_text('{"case_id":"x::error::","success":false,"claim":"success"}\n')

    def invoke(self, status, **inputs):
        summary = self.root / "summary"
        output = self.root / "output"
        for path in (summary, output):
            path.write_text("")
        env = dict(os.environ, GITHUB_STEP_SUMMARY=str(summary), GITHUB_OUTPUT=str(output))
        env.update({"RRD_" + key.upper(): value for key, value in inputs.items()})
        env["RRD_RUN"] = self.run_file.name
        action = Path(__file__).resolve().parents[1] / "action.py"
        result = subprocess.run(
            [sys.executable, "-I", "-B", action],
            check=False,
            env=env,
            cwd=self.root,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(output.read_text(), f"exit-code={status}\n")
        self.assertNotIn("::error::", result.stdout + result.stderr)
        return summary.read_text()

    def test_protocol_is_an_audit_gate(self):
        base = self.root / "before.jsonl"
        base.write_text('{"id":1,"success":true,"suite":"before"}\n')
        self.run_file.write_text('{"id":1,"success":false,"suite":"after"}\n')
        report = self.invoke(1, mode="audit", baseline=base.name, id="id", protocol="suite")
        self.assertIn("protocol_changed", report)
        self.assertNotIn("regression ·", report)
        self.assertIn("before.jsonl:1", report)
        self.invoke(2, mode="replay", protocol="suite")

    def test_replay_and_check_job_summaries(self):
        subprocess.run([sys.executable, "-m", "roborundiff", "record", self.run_file], check=True)
        self.assertIn("0 changes", self.invoke(0, mode="replay"))
        self.assertIn("1 claim conflict", self.invoke(1, mode="check", expect="1"))
        self.assertIn("Invalid", self.invoke(2, mode="check", expect="2"))
        base = self.root / "base.jsonl"
        self.run_file.rename(base)
        self.run_file.write_text(
            '{"case_id":"x::error::","success":false,"end_reason":"step_limit"}\n'
        )
        self.assertIn("success → missing", self.invoke(1, mode="replay"))
        self.assertIn("claim loss", self.invoke(1, mode="check", baseline=base.name))
        self.assertIn(
            "step limit", self.invoke(0, mode="check", baseline=base.name, integrity="true")
        )
        self.assertIn("Invalid", self.invoke(2, mode="replay", baseline=base.name))
        self.assertIn("Invalid", self.invoke(2, mode="check", expect="--help"))
        self.assertIn("Invalid", self.invoke(2, mode="typo"))

    def test_plan_audit(self):
        plan = self.root / "plan file.toml"
        plan.write_text('version=1\ncases=["x::error::"]')
        options = {"mode": "audit", "baseline": self.run_file.name, "plan": plan.name}
        self.assertIn("inherited", self.invoke(0, **options))
        plan.write_text('version=1\ncases=["missing"]')
        self.assertIn("missing_case", self.invoke(1, **options))
        self.assertIn("Invalid", self.invoke(2, mode="check", plan=plan.name))

    def test_adapter_and_reconcile(self):
        self.run_file.write_text('{"rollout":{"Success_Rate":1}}')
        self.assertIn("PASS", self.invoke(0, mode="audit", format="robomimic"))
        self.assertIn("Invalid", self.invoke(2, mode="replay", format="openpi"))
        self.assertIn("Invalid", self.invoke(2, mode="reconcile", baseline="bogus"))

    def test_experiment_columns(self):
        base = self.root / "old.jsonl"
        base.write_text('{"arm":"a","seed":1,"won":true}\n')
        self.run_file.write_text(base.read_text() + '{"arm":"b::error::","seed":1,"won":0}\n')
        inputs = {
            "mode": "audit",
            "id": "seed",
            "success": "won",
            "group_by": "arm",
            "baseline": base.name,
        }
        self.assertIn("New group", self.invoke(0, **inputs))
        self.assertIn("Invalid", self.invoke(2, mode="check", id="seed"))

    def test_scenario_options_on_job_summary(self):
        self.run_file.write_text('{"trial":0,"pose":"a","success":true}\n')
        options = {"mode": "audit", "id": "trial", "scenario": "pose"}
        self.assertIn("scenario_count", self.invoke(1, repeats="2", **options))
        (self.root / "poses.csv").write_text("pose\na\nb\n")
        self.assertIn("1/2 labels", self.invoke(1, scenario_plan="poses.csv", **options))

    def test_lost_start_label_blocks_without_a_minimum(self):
        import json

        base = self.root / "before.json"
        self.run_file = self.root / "after.json"
        row = {"episode_ix": 0, "seed": 0, "success": True, "metrics": {"init_state_id": 0}}
        base.write_text(json.dumps({"per_episode": [row]}))
        row.update(success=False, metrics={})
        self.run_file.write_text(json.dumps({"per_episode": [row]}))
        report = self.invoke(1, mode="audit", baseline=base.name, task="push")
        self.assertIn("scenario_label_lost", report)
        self.assertIn("outcome skipped", report)
        self.assertNotIn("regression ·", report)

    def test_minimum_pair_coverage_in_audit_only(self):
        parent = self.root / "before.jsonl"
        parent.write_text('{"slot":1,"pose":"a","success":true}\n')
        self.run_file.write_text('{"slot":1,"pose":"b","success":false}\n')
        options = {"mode": "audit", "id": "slot", "scenario": "pose", "baseline": parent.name}
        report = self.invoke(1, min_pair_coverage="95", **options)
        self.assertIn("low_pair_coverage", report)
        self.assertIn("- Changed start labels · 1/1", report)
        self.assertIn("- Unverified start labels · 0/1", report)
        self.assertIn("scenario_changed", self.invoke(0, **options))
        self.assertIn("Invalid", self.invoke(2, mode="check", min_pair_coverage="95"))
