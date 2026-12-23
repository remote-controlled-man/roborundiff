import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "review"

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "roborundiff", *args],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_pr_review_handles_adversarial_case_ids_and_ci(self):
        base, new = self.root / "a.json", self.root / "b.json"
        case = "</script><img src=x>\\ | \n @all"
        for path, ok in [(base, True), (new, False)]:
            path.write_text(json.dumps([{"case_id": case, "success": ok}]))
        result = self.invoke("diff", base, new, "--out", self.out, "--fail-on", "regression")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("1 regression", result.stdout)
        data = json.loads((self.out / "report.json").read_text())
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["pairs"][0]["case_id"], case)
        markdown = (self.out / "report.md").read_text()
        self.assertIn("regression", markdown.lower())
        self.assertNotIn("<img", markdown)
        self.assertNotIn("</script><img", (self.out / "index.html").read_text())
        self.assertEqual(self.invoke("diff", base, new, "--out", self.out).returncode, 2)
        report = self.invoke("report", self.out)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("index.html", report.stdout)

    def test_bundled_demonstrations_are_independent_of_data_downloads(self):
        for name in ("claims", "regression", "budget"):
            dest = self.root / name
            p = self.invoke("demo", name, "--out", dest)
            self.assertEqual(p.returncode, 0, p.stderr)
            summary = json.loads((dest / "report.json").read_text())["summary"]
            if name == "claims":
                self.assertEqual(summary["new_conflicts"], 2)
            if name == "regression":
                self.assertEqual((summary["regressions"], summary["gains"]), (1, 1))
            if name == "budget":
                self.assertEqual(
                    (summary["budget"]["baseline"], summary["budget"]["candidate"]), (1, 0)
                )

    def test_partial_data_never_passes_and_duplicates_write_nothing(self):
        a = self.root / "a.json"
        b = self.root / "b.json"
        row = {"case_id": "a", "success": False}
        a.write_text(json.dumps([row, dict(row, case_id="b")]))
        b.write_text(json.dumps([row, row]))
        self.assertEqual(self.invoke("diff", a, b, "--out", self.out).returncode, 2)
        self.assertFalse(self.out.exists())
        b.write_text(json.dumps([row]))
        self.assertEqual(self.invoke("diff", a, b, "--out", self.out).returncode, 2)
        self.assertIn("Incomplete coverage", (self.out / "report.md").read_text())

    def test_review_distinguishes_missing_conditions_and_missing_claims(self):
        a = self.root / "cases.json"
        a.write_text(json.dumps([{"case_id": "x", "success": True}]))
        self.assertEqual(self.invoke("diff", a, a, "--out", self.out).returncode, 0)
        md = (self.out / "report.md").read_text()
        self.assertIn("No recorded conditions for 1", md)
        self.assertIn("No explicit success or failure claims", md)

    def test_claim_gate_shows_decision_and_verdict_in_pr_summary(self):
        a, b = self.root / "a.json", self.root / "b.json"
        a.write_text('[{"case_id":"x","success":false,"claim":"failure","conditions":{"limit":2}}]')
        b.write_text('[{"case_id":"x","success":false,"claim":"success","conditions":{"limit":4}}]')
        gated = self.invoke("diff", a, b, "--fail-on", "new-conflict", "--out", self.out)
        self.assertEqual(gated.returncode, 1, gated.stderr)
        md = (self.out / "report.md").read_text()
        self.assertIn("failed · claim success", md)
        self.assertIn("failed · claim failure", md)
        self.assertIn("limit", md)
        self.assertIn("0 of 1", md)
        partial = self.root / "partial"
        b.write_text(
            '[{"case_id":"x","success":false,"claim":"success"},{"case_id":"y","success":true}]'
        )
        self.assertEqual(
            self.invoke("diff", a, b, "--fail-on", "new-conflict", "--out", partial).returncode, 2
        )
