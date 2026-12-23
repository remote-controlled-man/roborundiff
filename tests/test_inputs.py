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

    def test_parallel_lerobot_tasks(self):
        path = self.root / "eval_info.json"
        (self.root / "task_descriptions.json").write_text('{"libero_10_1":"put apples"}')

        def task(i, ok):
            return {
                "task_group": "libero_10",
                "task_id": i,
                "metrics": {
                    "successes": [ok],
                    "per_episode": [{"episode_ix": 0, "seed": 7, "success": ok}],
                },
                "n_episodes": 1,
                "n_success": int(ok),
            }

        def run(tasks):
            path.write_text(
                json.dumps({"per_task": tasks, "overall": {"n_episodes": 2, "n_success": 1}})
            )
            return list(read_run(self.root))

        a = run([task(0, True), task(1, False)])
        b = run([task(1, True), task(0, False)])
        review = compare(a, b)
        self.assertEqual(review["summary"]["regressions"], 1)
        self.assertEqual(review["summary"]["gains"], 1)
        # Only task 1 has a recorded instruction on both sides.
        self.assertEqual(review["summary"]["same_conditions"], 1)
        self.assertEqual(review["summary"]["unknown_conditions"], 1)
        self.assertEqual(b[0].conditions, {"instruction": "put apples"})
        self.assertIn(
            "per_task[1].metrics.per_episode[0]", review["pairs"][0]["candidate"]["source"]
        )

    def test_missing_or_inconsistent_lerobot_evidence(self):
        path = self.root / "eval_info.json"
        ep = {"episode_ix": 0, "seed": 7, "success": True}
        metrics = {"successes": [True], "per_episode": [ep]}
        task = {"task_group": "libero_10", "task_id": 1, "metrics": metrics}
        for entry, reason in [
            (dict(task, metrics={"successes": [True]}), "per_episode"),
            (dict(task, metrics={"per_episode": [dict(ep, seed=None)]}), "seed"),
            (dict(task, metrics={"per_episode": [ep, dict(ep, seed=8)]}), "episode_ix"),
            (dict(task, metrics=dict(metrics, successes=[False])), "successes"),
            (dict(task, n_success=0), "n_success"),
            (dict(task, n_episodes=2), "n_episodes"),
            (dict(task, task_group=""), "task_group"),
            (dict(task, metrics=None), "metrics"),
            (dict(task, task_id=True), "task_id"),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                path.write_text(json.dumps({"per_task": [entry]}))
                list(read_run(path))
        path.write_text(json.dumps({"per_task": [task], "overall": {"n_episodes": 12}}))
        with self.assertRaisesRegex(ValueError, "n_episodes"):
            list(read_run(path))

    def test_task_descriptions(self):
        metrics = {"per_episode": [{"seed": 1, "episode_ix": 0, "success": True}]}
        run = {"per_task": [{"task_group": "libero_object", "task_id": 0, "metrics": metrics}]}
        (self.root / "eval_info.json").write_text(json.dumps(run))
        sidecar = self.root / "task_descriptions.json"
        sidecar.write_text('{"libero_object_0":"move left"}')
        base = list(read_run(self.root))
        sidecar.write_text('{"libero_object_0":"move right"}')
        review = compare(base, read_run(self.root))
        self.assertEqual(review["pairs"][0]["different_fields"], ["instruction"])
        self.assertEqual(review["summary"]["same_conditions"], 0)
