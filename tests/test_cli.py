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

    def test_single_run_detects_conflicts_without_inventing_a_baseline(self):
        path = self.root / "one.jsonl"
        path.write_text(
            '{"case_id":"x","success":false,"claim":"success"}\n'
            '{"case_id":"y","success":true,"claim":"unknown"}\n'
        )
        for option in ([], ["--markdown"]):
            one = self.invoke("check", path, "--expect", "2", *option)
            self.assertEqual(one.returncode, 1, one.stderr)
            for text in (
                "2 episodes",
                "1 claim conflict",
                "Claim coverage 1/2",
                "1 unknown",
                "one.jsonl:1",
            ):
                self.assertIn(text, one.stdout)
            self.assertNotIn("paired", one.stdout)
        self.assertEqual(self.invoke("check", path, "--expect", "3").returncode, 2)
        path.write_text('{"case_id":"x","success":false}\n')
        valid = self.invoke("check", path)
        self.assertEqual(valid.returncode, 0)
        self.assertIn("not assessable", valid.stdout)
        path.write_text(path.read_text() * 2)
        self.assertEqual(self.invoke("check", path).returncode, 2)
        path.write_text("")
        self.assertEqual(self.invoke("check", path).returncode, 2)
        self.assertEqual(self.invoke("diff", path).returncode, 2)

    def test_integrity_classifies_losses_without_hiding_them(self):
        a, b = self.root / "a.json", self.root / "b.json"
        base = [{"case_id": k, "success": False, "claim": "failure"} for k in "abc"]
        candidate = [
            {"case_id": "a", "success": True, "end_reason": "success", "ended_by": "benchmark_end"},
            {"case_id": "b", "success": False, "end_reason": "step_limit"},
            {"case_id": "c", "success": False, "end_reason": "context_cap"},
        ]
        a.write_text(json.dumps(base))
        b.write_text(json.dumps(candidate))
        self.assertEqual(self.invoke("check", a, b).returncode, 1)
        res = self.invoke("check", a, b, "--integrity", "--markdown")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("3 claim losses", res.stdout)
        self.assertIn("1 benchmark success", res.stdout)
        self.assertIn("1 context cap", res.stdout)
        self.assertIn("1 step limit", res.stdout)
        self.assertEqual(
            self.invoke("diff", a, b, "--out", self.out, "--fail-on", "claim-loss").returncode, 1
        )
        report = json.loads((self.out / "report.json").read_text())
        self.assertEqual(report["summary"]["unexplained_claim_losses"], 0)
        self.assertEqual(
            {p["claim_loss_reason"] for p in report["pairs"]},
            {"benchmark_success", "step_limit", "context_cap"},
        )
        for changes in (
            {"ended_by": None},
            {"ended_by": "agent_end"},
            {"claim": "unknown"},
            {"success": False},
        ):
            b.write_text(json.dumps([dict(candidate[0], **changes), *candidate[1:]]))
            self.assertEqual(self.invoke("check", a, b, "--integrity").returncode, 1)
        a.write_text(json.dumps([base[0], dict(base[1], success=True), base[2]]))
        b.write_text(json.dumps(candidate))
        self.assertEqual(self.invoke("check", a, b, "--integrity").returncode, 1)

    def test_lerobot_ci_directory_distinguishes_smoke_from_policy_runs(self):
        dirs = [self.root / "smoke", self.root / "full"]
        for i, folder in enumerate(dirs):
            folder.mkdir()
            (folder / "eval_info.json").write_text(
                json.dumps(
                    {
                        "per_task": [
                            {
                                "task_group": "libero_10",
                                "task_id": 1,
                                "metrics": {
                                    "per_episode": [{"seed": 3, "episode_ix": 0, "success": True}]
                                },
                            }
                        ]
                    }
                )
            )
            (folder / "task_descriptions.json").write_text('{"libero_10_1":"place"}')
            (folder / "metrics.json").write_text(
                json.dumps(
                    {
                        "smoke": i == 0,
                        "n_episodes": 1,
                        "pc_success": 100.0,
                        "max_episode_steps": 10 if not i else None,
                        "policy_revision": "abc",
                        "commit": "def",
                        "sim_tag": "test",
                        "task_descriptions": {"libero_10_1": "place"},
                    }
                )
            )
        one = self.invoke("check", dirs[0])
        self.assertEqual(one.returncode, 0, one.stderr)
        self.assertIn("smoke", one.stdout)
        self.assertNotIn("1 successes", one.stdout)
        self.assertIn("10", one.stdout)
        pair = self.invoke("check", *dirs)
        self.assertEqual(pair.returncode, 2)
        self.assertIn("smoke", pair.stderr)
        good = self.invoke("diff", dirs[1], dirs[1], "--out", self.out)
        self.assertEqual(good.returncode, 0, good.stderr)
        conditions = json.loads((self.out / "report.json").read_text())["pairs"][0]["candidate"][
            "conditions"
        ]
        self.assertEqual(conditions["policy_revision"], "abc")
        self.assertEqual(conditions["instruction"], "place")
        self.assertEqual(conditions["sim_tag"], "test")
        self.assertEqual(conditions["commit"], "def")

    def test_lerobot_companion_metadata_cannot_silently_disagree(self):
        path = self.root / "eval_info.json"
        path.write_text('{"per_episode":[{"episode_ix":0,"seed":100,"success":true}]}')
        metrics = self.root / "metrics.json"
        default = {
            "smoke": False,
            "n_episodes": 1,
            "pc_success": 100.0,
            "task": "pusht",
            "task_descriptions": {"a": "pick"},
        }
        (self.root / "task_descriptions.json").write_text('{"a":"pick"}')
        metrics.write_text(json.dumps(default))
        self.assertEqual(self.invoke("check", self.root).returncode, 0)
        self.assertEqual(self.invoke("check", path, "--task", "other").returncode, 2)
        for change in (
            {"smoke": "false"},
            {"smoke": True},
            {"n_episodes": 0},
            {"pc_success": 0},
            {"max_episode_steps": 10},
            {"sim_tag": {}},
            {"task_descriptions": {"a": "other"}},
        ):
            metrics.write_text(json.dumps(dict(default, **change)))
            result = self.invoke("check", path, "--task", "pusht")
            self.assertEqual(result.returncode, 2, change)
            self.assertIn("metrics.json", result.stderr)
        metrics.write_text(json.dumps(dict(default, smoke=True, max_episode_steps=12)))
        self.assertEqual(
            self.invoke("diff", path, path, "--task", "pusht", "--out", self.out).returncode, 2
        )
        self.assertFalse(self.out.exists())

    def test_single_review_calls_out_absent_starts_limits_and_invalid_outcomes(self):
        path = self.root / "one.jsonl"
        items = [
            {"case_id": "a", "success": False, "end_reason": "step_limit"},
            {"case_id": "b", "success": False, "end_reason": "context_cap"},
            {"case_id": "c", "success": True, "conditions": {"initial_state": 7}},
        ]
        path.write_text("".join(json.dumps(i) + "\n" for i in items))
        out = self.invoke("check", path, "--markdown")
        self.assertIn("Initial state recorded 1/3", out.stdout)
        self.assertIn("1 context cap", out.stdout)
        self.assertIn("1 step limit", out.stdout)
        path.write_text(json.dumps(dict(items[0], evaluated=False)))
        invalid = self.invoke("check", path)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("evaluator", invalid.stderr)

    def test_portable_eval_info_remains_a_valid_input(self):
        path = self.root / "eval_info.json"
        path.write_text('[{"case_id":"a","success":true}]')
        self.assertEqual(self.invoke("check", path, path).returncode, 0)
        path.write_text('{"per_episode":[{"episode_ix":0,"seed":1,"success":true}]}')
        (self.root / "metrics.json").write_text('{"smoke":false,"task":"push"}')
        self.assertEqual(self.invoke("check", self.root, "--expect", "1").returncode, 0)

    def test_unexplained_gate_and_single_receipt_visibility(self):
        a, b = self.root / "a.json", self.root / "b.json"
        a.write_text('[{"case_id":"s","success":false,"claim":"failure"}]')
        b.write_text('[{"case_id":"s","success":false,"end_reason":"context_cap"}]')
        self.assertEqual(
            self.invoke(
                "diff", a, b, "--out", self.out, "--fail-on", "unexplained-claim-loss"
            ).returncode,
            0,
        )
        b.write_text(
            '[{"case_id":"s","success":false,"end_reason":"context_cap","claim":"unknown"}]'
        )
        self.assertEqual(
            self.invoke(
                "diff", a, b, "--out", self.root / "other", "--fail-on", "unexplained-claim-loss"
            ).returncode,
            1,
        )
        b.write_text(
            json.dumps(
                [{"case_id": str(k), "success": False, "claim": "success"} for k in range(12)]
            )
        )
        out = self.invoke("check", b)
        self.assertIn("Showing 10 of 12", out.stdout)
        self.assertEqual(out.returncode, 1)

    def test_portable_condition_named_smoke_cannot_set_run_mode(self):
        p = self.root / "portable.json"
        p.write_text(
            '[{"case_id":"one","success":true,"conditions":{"smoke":true,"max_episode_steps":"<b>untrusted</b>"}}]'
        )
        check = self.invoke("check", p, "--markdown")
        self.assertNotIn("<b>", check.stdout)
        self.assertNotIn("LeRobot smoke", check.stdout)
        self.assertEqual(self.invoke("check", p, p).returncode, 0)

    def test_record_replay_known_failure_and_changed_claim(self):
        path = self.root / "robot"
        path.mkdir()
        data = path / "episodes.jsonl"
        data.write_text('{"case_id":"shake","success":false,"claim":"success"}\n')
        snap = self.root / "robot.rrd.json"
        saved = self.invoke("record", path)
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertNotIn(str(self.root), snap.read_text())
        self.assertEqual(self.invoke("replay", path).returncode, 0)
        data.write_text('{"case_id":"shake","success":false}\n')
        self.assertEqual(self.invoke("record", path).returncode, 2)
        result = self.invoke("replay", path, "--markdown")
        self.assertEqual(result.returncode, 1, result.stderr)
        for text in ("shake", "episodes.jsonl:1", "claim", "success → missing"):
            self.assertIn(text, result.stdout)

    def test_replay_validates_snapshot_and_complete_identity(self):
        path = self.root / "run.jsonl"
        path.write_text('{"case_id":"a","success":true,"conditions":{"id":true}}\n')
        snap = self.root / "run.jsonl.rrd.json"
        self.assertEqual(self.invoke("record", path).returncode, 0)
        self.assertEqual(self.invoke("check", self.root).returncode, 0)
        saved = json.loads(snap.read_text())
        path.write_text('{"case_id":"a","success":true,"conditions":{"id":1}}\n')
        self.assertEqual(self.invoke("replay", path).returncode, 1)
        path.write_text('{"case_id":"b","success":true}\n')
        mismatch = self.invoke("replay", path)
        self.assertEqual(mismatch.returncode, 2)
        self.assertIn("missing 'a'", mismatch.stderr)
        self.assertIn("unexpected 'b'", mismatch.stderr)
        path.write_text('{"case_id":"a","success":true}\n')
        for bad in [
            [],
            {},
            {**saved, "version": True},
            {**saved, "cases": {"a": {}}},
            {**saved, "needs_meta": True},
            {**saved, "model": []},
        ]:
            snap.write_text(json.dumps(bad))
            result = self.invoke("replay", path, "--markdown")
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertIn("snapshot", result.stdout)
        snap.write_text(json.dumps(saved).replace('"success": true', '"success": 1'))
        self.assertEqual(self.invoke("replay", path).returncode, 2)
        snap.write_text(json.dumps(saved).replace('"version": 1', '"version": 2, "version": 1'))
        self.assertEqual(self.invoke("replay", path).returncode, 2)

    def test_directory_cannot_hide_episodes_behind_a_snapshot_suffix(self):
        (self.root / "a.jsonl").write_text('{"case_id":"a","success":true}\n')
        extra = self.root / "old.rrd.json"
        extra.write_text('[{"case_id":"b","success":false,"claim":"success"}]')
        self.assertEqual(self.invoke("check", self.root).returncode, 1)
        extra.write_text("broken")
        self.assertEqual(self.invoke("check", self.root).returncode, 2)

    def test_record_current_directory_creates_a_collectable_sibling(self):
        folder = self.root / "run"
        folder.mkdir()
        (folder / "a.jsonl").write_text('{"case_id":"a","success":true}\n')
        subprocess.run([sys.executable, "-m", "roborundiff", "record", "."], cwd=folder, check=True)
        self.assertTrue((self.root / "run.rrd.json").is_file())
        self.assertEqual(self.invoke("replay", folder).returncode, 0)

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
