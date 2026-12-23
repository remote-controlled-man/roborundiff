import json
import tempfile
import unittest
from pathlib import Path

from roborundiff.compare import compare
from roborundiff.read import read_run


class RunTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_directory_and_jsonl_use_explicit_identity(self):
        a = {"case_id": "s3", "success": True, "conditions": {"light": "dim"}}
        (self.root / "b.json").write_text(json.dumps([a]))
        path = self.root / "a.jsonl"
        path.write_text(
            "\n" + json.dumps({"case_id": "s2", "success": False, "claim": "success"}) + "\n"
        )
        entries = list(read_run(self.root))
        self.assertEqual([r.case_id for r in entries], ["s2", "s3"])
        self.assertEqual(entries[0].source, "a.jsonl:2")
        self.assertTrue(entries[0].conflict)
        for bad in (
            dict(a, success="false"),
            dict(a, steps=-1),
            dict(a, claim="yes"),
            dict(a, case_id=""),
            dict(a, conditions={"secret": []}),
            {"success": True},
        ):
            path.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError, "a.jsonl:1"):
                list(read_run(path))

    def test_native_keys_preserve_policy_seed_and_drift(self):
        path = self.root / "episodes.jsonl"
        trials = [
            {
                "suite": "libero_10",
                "trial": 10,
                "task_id": t,
                "instruction": "lift",
                "success": True,
                "model_calls": 7,
            }
            for t in [0, 3]
        ]
        path.write_text("\n".join(map(json.dumps, trials)))
        (self.root / "summary.json").write_text(json.dumps({"checkpoint": "c1"}))
        runs = list(read_run(self.root))
        self.assertEqual(runs[1].conditions["checkpoint"], "c1")
        self.assertEqual(compare(runs, runs)["summary"]["same_conditions"], 1)
        data = {
            "policy": "p",
            "suite": "libero_object",
            "task_id": 3,
            "init_state": 1,
            "seed": 42,
            "env_mode": "fresh",
            "reseeded": True,
            "success": True,
            "steps": 33,
        }
        path.write_text(
            "\n".join(map(json.dumps, [data, dict(data, policy="q"), dict(data, seed=45)]))
        )
        runs = list(read_run(path))
        self.assertEqual(compare(runs, runs)["summary"]["matched"], 3)
        self.assertEqual(runs[0].conditions["env_mode"], "fresh")

    def test_parquet_native_receipt_and_generic_rows(self):
        try:
            import duckdb
        except ImportError:
            self.skipTest("install parquet extra")
        with duckdb.connect() as con:
            path = self.root / "suite.parquet"
            con.execute(
                "copy (select 'a' as case_id, true as success) to ? (format parquet)", [str(path)]
            )
            self.assertTrue(next(iter(read_run(path))).success)
            path = self.root / "robot.parquet"
            trace = {
                "tool": "assess",
                "step": 15,
                "arguments_json": json.dumps({"observation_id": "o2", "outcome": "success"}),
                "output": "Output:\n"
                + json.dumps(
                    {
                        "ok": True,
                        "observation_id": "o2",
                        "agent_claim": "success",
                        "independent_verdict": "pending",
                    }
                ),
            }
            row = {
                "model": "agent",
                "episode_id": "r1",
                "episode": "a",
                "seed": 100,
                "task_config": "clean",
                "task": "sort",
                "init_index": 1,
                "score": 0,
                "step_limit": 400,
                "protocol": "v1",
                "instruction": "x",
                "task_note": "n",
                "traces": [trace],
                "official": {"end_reason": "agent_end", "steps_used": 22},
                "eval_rules": {"context_cap_tokens": 500, "image_cap": 2},
            }
            con.execute("create table tmp as select unnest(?)", [row])
            con.execute("copy tmp to ? (format parquet)", [str(path)])
        with self.assertRaisesRegex(ValueError, "model"):
            list(read_run(path))
        (episode,) = read_run(path, "agent")
        self.assertTrue(episode.conflict)
        self.assertIn("o2", episode.source)
        self.assertIn("15", episode.source)
        self.assertEqual(episode.conditions["image_cap"], 2)

    def test_invalid_tool_receipts_never_invent_conflicts_or_escape_as_tracebacks(self):
        try:
            import duckdb
        except ImportError:
            self.skipTest("install parquet extra")
        with duckdb.connect() as con:
            path = self.root / "broken.parquet"
            con.execute(
                """copy (select 'm' as model,'e' as episode,'t' as task,'c' as task_config,1 as init_index,2 as seed,
                'r' as episode_id,20 as step_limit,'move' as instruction,'n' as task_note,'v' as protocol,0 as score,
                {'steps_used':8,'end_reason':'agent_end'} as official, {'context_cap_tokens':1,'image_cap':2} as eval_rules,
                [{'tool':'assess','output':'no receipt'}] as traces) to ? (format parquet)""",
                [str(path)],
            )
        with self.assertRaisesRegex(ValueError, "broken.parquet"):
            list(read_run(path, "m"))
