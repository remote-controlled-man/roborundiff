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
