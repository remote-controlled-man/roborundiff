import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class AuditTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.plan = self.root / "roborundiff.toml"
        self.base = self.root / "base.json"
        self.current = self.root / "current.json"

    def invoke(self, code, *args):
        result = subprocess.run(
            [sys.executable, "-m", "roborundiff", *args],
            cwd=self.root,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, code, result.stderr + result.stdout[:400])
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def audit(self, code, *args):
        return json.loads(
            self.invoke(code, "audit", self.current, "--plan", self.plan, "--json", *args)
        )

    def test_plan_identity(self):
        a = {"case_id": 'arm/"7"雪', "success": True}
        b = {"case_id": "b", "success": False}
        self.base.write_text(json.dumps([a, b]))
        self.invoke(0, "plan", self.base)
        self.invoke(2, "plan", self.base)
        self.assertNotIn("success", self.plan.read_text())
        self.current.write_text(json.dumps([b, {**a, "success": False}]))
        self.assertEqual(self.audit(0)["status"], "pass")
        self.current.write_text(json.dumps([b, {**a, "case_id": "other"}]))
        report = self.audit(1)
        self.assertEqual(
            {x["code"] for x in report["findings"]}, {"missing_case", "unexpected_case"}
        )
        self.assertEqual(report["status"], "block")
        for text in (
            "version = 5",
            'version=1\ncases=["a","a"]',
            "version=1\ncase=[]",
            "version=1\ncases=[]",
        ):
            self.plan.write_text(text)
            self.invoke(2, "audit", self.current, "--plan", self.plan)

    def test_parent_and_conditions(self):
        old = [
            {"case_id": "a", "success": False, "claim": "success"},
            {"case_id": "b", "success": True, "claim": "success", "conditions": {"model": "A"}},
        ]
        self.base.write_text(json.dumps(old))
        self.invoke(0, "plan", self.base)
        self.current.write_text(json.dumps([old[0], {**old[1], "conditions": {"model": "B"}}]))
        args = ["--baseline", self.base]
        r = self.audit(0, *args)
        self.assertEqual(r["status"], "warn")
        self.assertEqual({f["code"] for f in r["findings"]}, {"conflict", "condition_changed"})
        self.assertEqual(r["inherited"], 1)
        self.assertIn("model", str(r["findings"]))
        self.current.write_text(
            json.dumps([{**old[0], "claim": "failure"}, {**old[1], "success": False}])
        )
        r = self.audit(1, *args)
        self.assertEqual({f["code"] for f in r["findings"]}, {"conflict", "regression"})
        self.assertEqual(r["inherited"], 0)
        self.assertEqual(r["resolved"], 1)
        self.current.write_text(json.dumps([old[0], {**old[1], "claim": None}]))
        self.assertIn("claim_loss", str(self.audit(1, *args)))
        self.base.write_text("[]")
        self.assertEqual(self.audit(2, *args)["status"], "invalid")

    def test_required_fields(self):
        self.plan.write_text('version=1\nrequire=["metrics.probe", "steps"]\n')
        a = {"case_id": "a", "success": False, "steps": 0, "metrics": {"probe": False}}
        b = {**a, "case_id": "b", "metrics": {}}
        self.base.write_text(json.dumps([a, b]))
        self.current.write_text(json.dumps([a, b]))
        args = ["--baseline", self.base]
        r = self.audit(0, *args)
        self.assertEqual((r["status"], r["inherited"]), ("warn", 1))
        self.current.write_text(
            json.dumps([{**a, "metrics": {"probe": None}}, {**b, "metrics": {"probe": 0}}])
        )
        r = self.audit(1, *args)
        self.assertEqual((r["inherited"], r["resolved"]), (0, 1))
        self.assertEqual(r["findings"][0]["field"], "metrics.probe")
        self.assertEqual(r["findings"][0]["case_id"], "a")
        self.plan.write_text('version=1\nrequire=["metrics..probe"]')
        self.assertEqual(self.audit(2)["status"], "invalid")

    def test_unpaired(self):
        self.plan.write_text('version=1\ntask="push"\nrequire=["metrics.probe"]')
        ep = {"episode_ix": 0, "seed": 1, "success": True, "metrics": {"probe": 0}}
        self.current.write_text(json.dumps({"per_episode": [ep]}))
        self.assertEqual(self.audit(0)["status"], "pass")
        self.base.write_text(self.current.read_text())
        self.current.write_text(json.dumps({"per_episode": [{**ep, "seed": None}]}))
        self.assertEqual(self.audit(0)["unpaired"], 1)
        self.assertIn("missing_case", str(self.audit(1, "--baseline", self.base)))
        self.invoke(2, "check", self.current, "--task", "push")
        self.base.write_text(
            json.dumps(
                {
                    "per_task": [
                        {"task_group": "push", "task_id": 0, "metrics": {"successes": [True]}}
                    ]
                }
            )
        )
        self.current.write_text(self.base.read_text())
        r = self.audit(0, "--baseline", self.base)
        self.assertEqual((r["status"], r["episodes"], r["inherited"]), ("warn", 1, 2))
        self.assertIn("missing_unpaired_field", str(r))
        self.assertIn("missing_per_episode", str(r))
        self.current.write_text(
            json.dumps(
                {
                    "per_task": [
                        {"task_group": "push", "task_id": 0, "metrics": {"per_episode": [ep]}}
                    ]
                }
            )
        )
        self.assertEqual(self.audit(0, "--baseline", self.base)["resolved"], 2)
        for malformed in (
            {"per_episode": [{**ep, "seed": "1"}]},
            {"successes": [1]},
            {"per_episode": None, "successes": [True]},
        ):
            self.current.write_text(json.dumps(malformed))
            self.assertEqual(self.audit(2)["status"], "invalid")

    def test_artifacts(self):
        import zipfile

        self.plan.write_text(
            'version=1\nfiles=["rec/a/info.json"]\n[directories]\nrec=["a"]\n[npz]\ntraj=["gate","score"]'
        )
        self.current.write_text('[{"case_id":"a","success":true}]')
        (self.root / "rec/a").mkdir(parents=True)
        (self.root / "rec/extra").mkdir()
        info = self.root / "rec/a/info.json"
        info.touch()
        (self.root / "traj").mkdir()
        f = self.root / "traj/1.npz"
        with zipfile.ZipFile(f, "w") as archive:
            archive.writestr("gate.npy", b"payload")
        r = self.audit(1)
        self.assertEqual(
            {f["code"] for f in r["findings"]},
            {"missing_file", "unexpected_directory", "missing_array"},
        )
        self.assertIn("score", str(r))
        info.write_text("{}")
        (self.root / "rec/extra").rmdir()
        with zipfile.ZipFile(f, "a") as archive:
            archive.writestr("score.npy", b"payload")
        self.assertEqual(self.audit(0)["status"], "pass")
        f.write_text("not an archive")
        self.assertEqual(self.audit(2)["status"], "invalid")
        f.unlink()
        self.assertIn("missing_npz", str(self.audit(1)))
        for unsafe in ("../run", "/run", "rec/../run", "rec//a"):
            self.plan.write_text(f'version=1\nfiles=["{unsafe}"]')
            self.assertEqual(self.audit(2)["status"], "invalid")
        self.plan.write_text('version=1\nfiles=["link/a"]')
        (self.root / "link").symlink_to(self.root / "rec")
        self.assertEqual(self.audit(2)["status"], "invalid")

    def test_assertion(self):
        from roborundiff import assert_audit

        self.current.write_text('[{"case_id":"bad","success":false,"claim":"success"}]')
        with self.assertRaisesRegex(AssertionError, "conflict"):
            assert_audit(self.current)
        with self.assertWarnsRegex(UserWarning, "inherited"):
            self.assertEqual(assert_audit(self.current, baseline=self.current)["status"], "warn")
        with self.assertRaisesRegex(AssertionError, "Invalid"):
            assert_audit(self.current, plan=self.plan)

    def test_partial_evidence(self):
        self.plan.write_text('version=1\ntask="push"\nrequire=["metrics.probe"]')
        ep = {"episode_ix": 0, "seed": None, "success": False}
        self.current.write_text(json.dumps({"per_episode": [ep]}))
        self.assertIn("missing_unpaired_field", str(self.audit(1)))
        self.plan.write_text('version=1\ntask="push"\nrequire=["success"]')
        self.base.write_text(json.dumps({"successes": [True, False]}))
        self.current.write_text(json.dumps({"per_episode": [{**ep, "seed": 0}]}))
        self.assertIn("coverage_loss", str(self.audit(1, "--baseline", self.base)))
        self.invoke(0, "plan", self.current, "--task", "push", "--out", "suite.toml")
        self.current.write_text(
            json.dumps({"per_episode": [{**ep, "seed": 0}, {**ep, "episode_ix": 1}]})
        )
        self.assertIn(
            "unplanned_unpaired", self.invoke(1, "audit", self.current, "--plan", "suite.toml")
        )
        self.assertIn(
            "differs",
            self.invoke(
                2, "audit", self.current, "--plan", "suite.toml", "--task", "other", "--json"
            ),
        )

    def test_review_context(self):
        self.plan.write_text('version=1\ncases=["a"]')
        old = {"case_id": "a", "success": False}
        self.base.write_text(json.dumps([old]))
        self.current.write_text(json.dumps([{**old, "claim": "success"}]))
        args = ["--baseline", self.base]
        r = self.audit(0, *args)
        self.assertEqual([x["code"] for x in r["findings"]], ["first_observed_conflict"])
        self.assertIn("1 paired", self.invoke(0, "audit", self.current, *args, "--markdown"))
        self.base.write_text(self.current.read_text())
        self.current.write_text('[{"case_id":"b","success":false}]')
        self.assertEqual(self.audit(1, *args)["resolved"], 0)
        self.current.write_text('[{"case_id":"a","success":false,"conditions":{"model":"X"}}]')
        self.plan.write_text('version=1\nrequire=["claim"]')
        self.assertEqual(self.audit(1, *args)["blocking"], 1)
        self.current.write_text(json.dumps([old, old]))
        self.assertEqual(self.audit(2, *args)["status"], "invalid")

    def test_unpaired_field_growth(self):
        self.plan.write_text('version=1\ntask="push"\nrequire=["metrics.probe"]')
        ep = {"episode_ix": 0, "seed": None, "success": True}
        other = {**ep, "episode_ix": 1}
        one = {"per_episode": [ep, {**other, "metrics": {"probe": 0}}]}
        two = {"per_episode": [ep, other]}
        self.base.write_text(json.dumps(one))
        self.current.write_text(json.dumps(two))
        r = self.audit(1, "--baseline", self.base)
        self.assertEqual(r["blocking"], 1)
        self.assertEqual(r["findings"][0]["code"], "missing_unpaired_field")
        self.assertEqual(r["findings"][0]["affected"], 2)
        self.assertEqual(r["paired"], 0)
        self.base.write_text(json.dumps(two))
        self.current.write_text(json.dumps(one))
        self.assertEqual(self.audit(0, "--baseline", self.base)["blocking"], 0)

    def test_lost_evidence_is_not_a_fix(self):
        self.base.write_text('[{"case_id":"a","success":false,"claim":"success"}]')
        self.current.write_text('[{"case_id":"a","success":false}]')
        self.plan.write_text('version=1\ncases=["a"]')
        self.assertEqual(self.audit(1, "--baseline", self.base)["resolved"], 0)
        self.current.write_text('[{"case_id":"a","success":false,"claim":"failure"}]')
        self.assertEqual(self.audit(0, "--baseline", self.base)["resolved"], 1)

    def test_independent_schedule_and_repair(self):
        import tomllib

        config = self.root / "eval.toml"
        config.write_text(
            'version=1\nrequire=["steps"]\n[matrix]\npattern="{goal}/{episode}"\ngoal=["g"]\nepisode=[0,1,2]\n[directories]\nout=["g"]'
        )
        (self.root / "out" / "g").mkdir(parents=True)
        self.invoke(0, "plan", "--config", config)
        self.invoke(2, "plan", "--config", config)
        plan = tomllib.loads(self.plan.read_text())
        self.assertEqual(
            plan,
            {
                "version": 1,
                "cases": ["g/0", "g/1", "g/2"],
                "require": ["steps"],
                "directories": {"out": ["g"]},
            },
        )
        rows = [{"case_id": f"g/{i}", "success": False, "steps": 2} for i in range(3)]
        self.base.write_text(json.dumps(rows[:2]))
        self.current.write_text(json.dumps(rows[1:2]))
        report = self.audit(1, "--baseline", self.base)
        self.assertEqual((report["blocking"], report["new"], report["inherited"]), (2, 1, 1))
        self.assertIn(
            "block · inherited · missing_case",
            self.invoke(
                1, "audit", self.current, "--baseline", self.base, "--plan", config, "--markdown"
            ),
        )
        self.current.write_text(json.dumps(rows))
        repaired = self.audit(0, "--baseline", self.base)
        self.assertEqual([x["case_id"] for x in repaired["resolved_findings"]], ["g/2"])
        self.assertIn(
            "g/2", self.invoke(0, "audit", self.current, "--baseline", self.base, "--plan", config)
        )

    def test_schedule_validation(self):
        from roborundiff import assert_audit

        self.current.write_text('[{"case_id":"a","success":true}]')
        for matrix in (
            {"pattern": "{x}", "x": [True]},
            {"pattern": "{x}", "x": [1, "1"]},
            {"pattern": "{x.name}", "x": [1]},
            {"pattern": "{x}", "x": [1], "y": [2]},
            {"kind": "lerobot", "task": "x", "n_episodes": 10**12, "start_seed": 1},
        ):
            with self.assertRaisesRegex(AssertionError, "Invalid audit"):
                assert_audit(self.current, plan={"version": 1, "matrix": matrix})
        plan = {"version": 1, "matrix": {"pattern": "{task}", "task": ["a"]}}
        self.assertEqual(assert_audit(self.current, plan=plan)["status"], "pass")
        self.assertIn("matrix", plan)

    def test_deleted_archive_is_not_repaired(self):
        import zipfile

        folder = self.root / "base" / "shards"
        folder.mkdir(parents=True)
        (folder.parent / "rows.json").write_text('[{"case_id":"a","success":true}]')
        self.current.write_bytes((folder.parent / "rows.json").read_bytes())
        with zipfile.ZipFile(folder / "one.npz", "w") as z:
            z.writestr("other.npy", "x")
        self.plan.write_text('version=1\n[npz]\nshards=["obs"]')
        r = self.audit(1, "--baseline", folder.parent / "rows.json")
        self.assertEqual(r["resolved"], 0)

    def test_legacy_unidentified_results_do_not_invent_new_losses(self):
        self.plan.write_text('version=1\ntask="push"\ncases=["a","b"]')
        self.current.write_text('{"successes":[true,false]}')
        self.base.write_bytes(self.current.read_bytes())
        r = self.audit(1, "--baseline", self.base)
        self.assertEqual((r["blocking"], r["new"], r["inherited"]), (1, 0, 2))
        self.assertEqual(r["findings"][0]["unverified_ids"], ["a", "b"])
        self.assertNotIn("missing_case", str(r))
