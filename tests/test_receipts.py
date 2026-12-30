import gzip
import json
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from roborundiff.read import read_run


class ReceiptTest(unittest.TestCase):
    def setUp(self):
        try:
            import duckdb
        except ImportError:
            self.skipTest("install parquet extra")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.meta = self.root / "meta"
        self.meta.mkdir()
        self.path = self.root / "eval-0009.parquet"
        self.trace = {
            "step": 28,
            "tool": "assess",
            "arguments_json": json.dumps({"observation_id": "o16", "outcome": "success"}),
            "output": "",
            "ok": None,
        }
        self.row = {
            "episode_id": "run-a1",
            "model": "agent",
            "episode": "shake-013",
            "task": "shake",
            "task_config": "random",
            "init_index": 13,
            "seed": 100020,
            "attempt": 1,
            "protocol": "v1",
            "score": 0,
            "step_limit": 400,
            "instruction": "Shake",
            "task_note": "note",
            "official": {"steps_used": 24, "end_reason": "agent_end", "ended_by": "agent_end"},
            "eval_rules": {"context_cap_tokens": 500, "image_cap": 2},
            "traces": [self.trace],
        }
        with duckdb.connect() as db:
            db.execute("copy (select unnest(?)) to ? (format parquet)", [self.row, str(self.path)])
        self.receipt = {"ok": True, "agent_claim": "success", "observation_id": "o16"}
        self.record = {
            "episode_id": "run-a1",
            "episode": {
                "episode_name": "shake-013",
                "task": "shake",
                "seed": 100020,
                "attempt": 1,
                "episode_key": {"config": "random", "index": 13, "task": "shake"},
            },
            "official_result": {"evaluated": True, "success": False, "score": 0},
            "assessments": {"a": self.receipt},
            "native_tool_results": {"n": self.receipt},
            "policy_finished": {"ended_on_assess": True},
        }

    def test_audit_cross_checks_inline_receipts_and_separates_baseline(self):
        import duckdb

        from roborundiff.audit import audit

        self.load(self.record)
        prior = self.root / "prior"
        self.meta.rename(prior)
        self.meta.mkdir()
        live = self.root / "candidate.parquet"
        self.trace.update(output="Output:\n" + json.dumps(self.receipt), ok=True)
        with duckdb.connect() as db:
            db.execute("copy (select unnest(?)) to ? (format parquet)", [self.row, str(live)])
        opts = {"model": "agent", "meta": self.meta, "baseline": self.path, "baseline_meta": prior}
        r = audit(live, **opts)
        receipts = r["scope"]["receipts"]
        self.assertIn("incomplete_receipts", [f["code"] for f in r["findings"]])
        self.assertEqual(receipts["candidate"]["inline"], 1)
        self.assertEqual(receipts["baseline"]["recovered"], 1)
        self.assertIn("prior", receipts["baseline"]["meta"])
        self.assertNotIn(str(self.root), json.dumps(receipts))

        def save():
            with gzip.open(self.meta / "candidate.jsonl.gz", "wt") as h:
                print(json.dumps(self.record), file=h)

        save()
        r = audit(live, **opts)
        self.assertEqual(r["scope"]["receipts"]["candidate"]["confirmed"], 1)
        report = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "roborundiff",
                "audit",
                live,
                "--model",
                "agent",
                "--meta",
                self.meta,
                "--baseline",
                self.path,
                "--baseline-meta",
                prior,
                "--markdown",
            ],
            text=True,
        )
        self.assertIn("1 confirmed", report)
        self.assertIn("eval-0009.jsonl.gz:1", report)
        self.receipt["agent_claim"] = "failure"
        save()
        with self.assertRaisesRegex(ValueError, "contradictory"):
            audit(live, **opts)
        with self.assertRaisesRegex(ValueError, "baseline-meta"):
            audit(live, model="agent", baseline_meta=prior)

    def load(self, *records):
        with gzip.open(self.meta / "eval-0009.jsonl.gz", "wt") as stream:
            for record in records:
                print(json.dumps(record), file=stream)
        (row,) = read_run(self.path, "agent", meta=self.meta)
        return row

    @unittest.skipUnless(find_spec("pytest"), "requires the pytest extra")
    def test_pytest_replays_metadata_without_storing_local_paths(self):
        self.load(self.record)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "roborundiff",
                "record",
                self.path,
                "--model",
                "agent",
                "--meta",
                self.meta,
            ],
            check=True,
        )
        snap = self.path.with_name(self.path.name + ".rrd.json")
        self.assertNotIn(str(self.meta), snap.read_text())

        def replay(*args):
            return subprocess.run(
                [sys.executable, "-m", "pytest", "-q", snap, *args],
                cwd=self.root,
                text=True,
                check=False,
                capture_output=True,
            )

        self.assertEqual(replay().returncode, 1)
        result = replay("--roborundiff-meta", self.meta)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        (self.meta / "eval-0009.jsonl.gz").unlink()
        self.assertNotEqual(replay("--roborundiff-meta", self.meta).returncode, 0)

    def test_empty_tool_output_needs_an_independent_matching_receipt(self):
        (raw,) = read_run(self.path, "agent")
        self.assertIsNone(raw.claim)
        self.assertEqual(raw.receipt, "missing")
        recovered = self.load(self.record)
        self.assertTrue(recovered.conflict)
        self.assertEqual(recovered.receipt, "recovered")
        for needle in ("event 28", "o16", "eval-0009.jsonl.gz:1"):
            self.assertIn(needle, recovered.source)
        self.assertEqual(raw.case_id, recovered.case_id)

    def test_wrong_attempt_stale_receipts_and_conflicting_evaluators_are_invalid(self):
        for field, changes in (
            ("episode", {"seed": 1}),
            ("episode", {"attempt": 2}),
            ("official_result", {"success": True}),
            ("official_result", {"evaluated": False}),
            ("official_result", {"score": 1}),
            ("policy_finished", {"ended_on_assess": False}),
            ("assessments", {"b": self.receipt}),
            ("assessments", {"a": dict(self.receipt, ok=False)}),
            ("native_tool_results", {"n": dict(self.receipt, observation_id="other")}),
            ("native_tool_results", {"n": dict(self.receipt, agent_claim="failure")}),
        ):
            with (
                self.subTest(changes=changes),
                self.assertRaisesRegex(ValueError, "eval-0009.jsonl.gz:1"),
            ):
                self.load({**self.record, field: {**self.record[field], **changes}})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.load(self.record, self.record)
        self.assertIsNone(self.load(dict(self.record, episode_id="other")).claim)
        with self.assertRaisesRegex(ValueError, "metadata"):
            list(read_run(self.path, "agent", meta=self.root / "absent"))

    def test_check_and_diff_show_provenance_and_refuse_truncated_meta(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO

        from roborundiff.cli import main

        args = ["check", str(self.path), "--model", "agent"]
        summary = StringIO()
        with redirect_stdout(summary):
            self.assertEqual(main(args), 0)
        self.assertIn("1 unverified receipt", summary.getvalue())
        self.assertIn("Initial state recorded 1/1", summary.getvalue())
        self.load(self.record)
        summary = StringIO()
        opt = ["--meta", str(self.meta)]
        with redirect_stdout(summary):
            self.assertEqual(main(args + opt), 1)
            self.assertEqual(
                main(
                    [
                        "diff",
                        str(self.path),
                        str(self.path),
                        "--baseline-model",
                        "agent",
                        "--candidate-model",
                        "agent",
                        "--out",
                        str(self.root / "report"),
                        *opt,
                    ]
                ),
                0,
            )
        self.assertIn("1 recovered receipt", summary.getvalue())
        self.assertIn("o16", summary.getvalue())
        report = json.loads((self.root / "report/report.json").read_text())
        self.assertEqual(report["summary"]["candidate_recovered_receipts"], 1)
        self.assertIn("recovered", (self.root / "report/report.md").read_text())
        file = self.meta / "eval-0009.jsonl.gz"
        file.write_bytes(file.read_bytes()[:-5])
        with redirect_stderr(StringIO()):
            self.assertEqual(main(args + opt), 2)

    def test_rejected_tool_call_cannot_be_recovered_from_a_matching_sidecar(self):
        import duckdb

        self.trace["ok"] = False
        self.path = self.root / "rejected.parquet"
        with duckdb.connect() as db:
            db.execute("copy (select unnest(?)) to ? (format parquet)", [self.row, str(self.path)])
        with gzip.open(self.meta / "rejected.jsonl.gz", "wt") as stream:
            print(json.dumps(self.record), file=stream)
        with self.assertRaisesRegex(ValueError, "rejected"):
            list(read_run(self.path, "agent", meta=self.meta))

    def test_extra_assessment_in_same_attempt_cannot_prove_which_call_ended_it(self):
        self.record["assessments"]["more"] = dict(
            self.receipt, observation_id="o17", agent_claim="failure"
        )
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.load(self.record)

    def test_receipts_require_an_identifiable_attempt(self):
        import duckdb

        self.row["attempt"] = None
        self.record["episode"]["attempt"] = None
        self.path = self.root / "unknown.parquet"
        with duckdb.connect() as db:
            db.execute("copy (select unnest(?)) to ? (format parquet)", [self.row, str(self.path)])
        with gzip.open(self.meta / "unknown.jsonl.gz", "wt") as stream:
            print(json.dumps(self.record), file=stream)
        with self.assertRaisesRegex(ValueError, "identity"):
            list(read_run(self.path, "agent", meta=self.meta))
