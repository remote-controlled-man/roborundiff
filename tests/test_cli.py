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

    def test_missing_claim_is_a_check_finding_and_optional_diff_gate(self):
        a, b = self.root / "a.json", self.root / "b.json"
        a.write_text('[{"case_id":"tower","success":false,"claim":"success"}]')
        b.write_text('[{"case_id":"tower","success":false}]')
        lost = self.invoke("check", a, b)
        self.assertEqual(lost.returncode, 1, lost.stdout)
        self.assertIn("claim_loss", lost.stdout)
        self.assertEqual(self.invoke("check", a, b, "--expect", "2").returncode, 2)
        self.assertEqual(self.invoke("diff", a, b, "--out", self.out).returncode, 0)
        gated = self.invoke("diff", a, b, "--out", self.root / "gated", "--fail-on", "claim-loss")
        self.assertEqual(gated.returncode, 1, gated.stderr)

    def test_first_observed_is_advisory_unless_selected(self):
        a, b = self.root / "a.json", self.root / "b.json"
        a.write_text('[{"case_id":"tower","success":false,"claim":"unknown"}]')
        b.write_text('[{"case_id":"tower","success":false,"claim":"success"}]')
        check = self.invoke("check", a, b)
        self.assertEqual(check.returncode, 0, check.stdout)
        self.assertIn("first_observed_conflict", check.stdout)
        regular = self.invoke("diff", a, b, "--out", self.out, "--fail-on", "new-conflict")
        self.assertEqual(regular.returncode, 0, regular.stderr)
        strict = self.invoke(
            "diff",
            a,
            b,
            "--out",
            self.root / "strict",
            "--fail-on",
            "regression",
            "--fail-on",
            "first-observed-conflict",
        )
        self.assertEqual(strict.returncode, 1, strict.stderr)

    def test_reports_distinguish_unassessable_claims_from_zero_conflicts(self):
        path = self.root / "none.json"
        path.write_text(
            '[{"case_id":"x","success":false},{"case_id":"y","success":false,"claim":"unknown"}]'
        )
        for args in [
            ("check", path, path),
            ("check", path, path, "--markdown"),
            ("diff", path, path, "--out", self.out),
        ]:
            result = self.invoke(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Claim coverage 0/2 → 0/2 · Both 0/2", result.stdout)
            self.assertIn("not assessable", result.stdout)
            self.assertNotIn("0 new conflicts", result.stdout)
        self.assertIn("not assessable", (self.out / "report.md").read_text())

    def test_first_observation_and_loss_are_explained_before_truncation(self):
        a, b = self.root / "a.json", self.root / "b.json"
        old = [{"case_id": str(i), "success": False} for i in range(12)]
        a.write_text(json.dumps(old + [{"case_id": "z", "success": False, "claim": "success"}]))
        b.write_text(
            json.dumps(
                [dict(row, success=True) for row in old] + [{"case_id": "z", "success": False}]
            )
        )
        for option in ([], ["--markdown"]):
            lost = self.invoke("check", a, b, *option)
            self.assertIn("1 claim loss", lost.stdout)
            self.assertIn("b.json[12]", lost.stdout)
        b.write_text('[{"case_id":"z","success":false}]')
        a.write_text('[{"case_id":"z","success":false,"claim":"success"}]')
        for option in ([], ["--markdown"]):
            seen = self.invoke("check", b, a, *option)
            self.assertIn("1 first observed conflict", seen.stdout)
            self.assertIn("baseline claim unavailable", seen.stdout)
            self.assertIn("Claim coverage 0/1 → 1/1 · Both 0/1", seen.stdout)

    def test_missing_claim_cannot_display_as_a_resolved_conflict(self):
        a, b = self.root / "a.json", self.root / "b.json"
        a.write_text('[{"case_id":"tower","success":false,"claim":"success"}]')
        b.write_text('[{"case_id":"tower","success":false,"claim":"unknown"}]')
        md = self.invoke("check", a, b, "--markdown")
        self.assertIn("1 → unavailable", md.stdout)
        self.assertIn("claim loss", md.stdout)
        b.write_text('[{"case_id":"tower","claim":"success"}]')
        invalid = self.invoke("check", a, b, "--markdown")
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("missing evaluator outcome", invalid.stdout)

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

    def test_check_repeats_without_writing_and_explains_flat_scores(self):
        a, b = self.root / "a.jsonl", self.root / "b.jsonl"
        for path, wins in [(a, "pick"), (b, "place")]:
            path.write_text(
                "\n".join(
                    json.dumps({"case_id": k, "success": k == wins}) for k in ("place", "pick")
                )
            )
        for _ in range(2):
            p = self.invoke("check", a, b)
            self.assertEqual(p.returncode, 1, p.stderr)
            self.assertIn("2 paired", p.stdout)
            self.assertIn("1 regression ·", p.stdout)
            self.assertIn("1 gain ·", p.stdout)
            self.assertIn("pick", p.stdout)
            self.assertIn("b.jsonl:2", p.stdout)
            self.assertIn("conditions", p.stdout)
        self.assertEqual(self.invoke("check", a, a).returncode, 0)
        self.assertEqual(set(self.root.iterdir()), {a, b})

    def test_summary_priority(self):
        a, b = self.root / "a.json", self.root / "b.json"
        rows = [{"case_id": str(i), "success": False, "claim": "failure"} for i in range(12)]
        a.write_text(json.dumps(rows))
        b.write_text(
            json.dumps(
                [dict(r, success=True) for r in rows[:-1]] + [dict(rows[-1], claim="success")]
            )
        )
        p = self.invoke("check", a, b, "--markdown")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("failed · claim success", p.stdout)
        self.assertIn("Showing 10 of 12", p.stdout)
        self.assertNotIn("report.json", p.stdout)
        a.write_text(json.dumps(rows[1:]))
        p = self.invoke("check", a, b, "--markdown")
        self.assertEqual(p.returncode, 2)
        self.assertIn("only in candidate", p.stdout)
        self.assertNotIn("report.md", p.stderr)
        p = self.invoke("check", a, b)
        self.assertIn("only in candidate", p.stdout)

    def test_anonymous_lerobot(self):
        a, b = self.root / "a.json", self.root / "b.json"
        episode = {"episode_ix": 0, "seed": 1000, "success": True}
        a.write_text(json.dumps({"per_episode": [episode]}))
        b.write_text(json.dumps({"per_episode": [dict(episode, seed=100000)]}))
        self.assertIn("--task", self.invoke("check", a, b).stderr)
        p = self.invoke("check", a, b, "--task", "pusht")
        self.assertEqual(p.returncode, 2)
        self.assertIn("no shared case IDs", p.stderr)
        self.assertIn("seed", p.stderr)
        self.assertIn("100000", p.stderr)
        b.write_text(json.dumps({"per_episode": [dict(episode, success=False)]}))
        p = self.invoke("check", a, b, "--task", "pusht")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("pusht", p.stdout)
        self.assertIn("b.json:per_episode[0]", p.stdout)

    def test_expected_count(self):
        path = self.root / "one.json"
        path.write_text('[{"case_id":"a","success":true}]')
        p = self.invoke("check", path, path, "--expect", "2", "--markdown")
        self.assertEqual(p.returncode, 2)
        self.assertIn("expected 2", p.stdout)
        self.assertIn("1 paired", p.stdout)
        self.assertEqual(self.invoke("check", path, path, "--expect", "1").returncode, 0)
        self.assertIn("expected 2", self.invoke("check", path, path, "--expect", "2").stderr)

    def test_invalid_markdown(self):
        path = self.root / "bad.json"
        path.write_text('[{"case_id":"<b>","success":true},{"case_id":"<b>","success":true}]')
        p = self.invoke("check", path, path, "--markdown")
        self.assertEqual(p.returncode, 2)
        self.assertIn("duplicate", p.stdout)
        self.assertNotIn("<b>", p.stdout)
        self.assertIn("duplicate", p.stderr)

    def test_missing_claim_visibility(self):
        a, b = self.root / "one.json", self.root / "two.json"
        a.write_text('[{"case_id":"a","success":true,"claim":"success"}]')
        b.write_text('[{"case_id":"a","success":false}]')
        p = self.invoke("check", a, b)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("Explicit claims 1 → 0", p.stdout)
        self.assertIn("1 regression ·", p.stdout)
        self.assertIn("No recorded conditions", p.stdout)
        self.assertIn("1 regression ·", self.invoke("check", a, b, "--markdown").stdout)
