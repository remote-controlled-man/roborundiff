import json
import subprocess
import sys

import pytest

from roborundiff import assert_audit


def cli(code, *args, command="audit"):
    proc = subprocess.run(
        [sys.executable, "-m", "roborundiff", command, *args],
        check=False,
        capture_output=True,
        text=True,
    )
    assert "Traceback" not in proc.stderr
    assert proc.returncode == code, proc.stderr + proc.stdout[:300]
    return json.loads(proc.stdout) if "--json" in args else proc.stdout


def test_audit_compares_compound_keys_across_table_formats(tmp_path):
    base = tmp_path / "base.jsonl"
    base.write_text('{"task":"a,b","trial":0,"won":true}\n{"task":"a","trial":0,"won":0}\n')
    current = tmp_path / "run.csv"
    current.write_text('# {"experiment":"A"}\ntask,trial,won\na,0,1\n"a,b",0,False\n')
    result = cli(1, current, "--id", "task,trial", "--success", "won", "--baseline", base, "--json")
    assert result["paired"] == 2
    assert [(f["code"], f["source"]) for f in result["findings"]] == [("regression", "run.csv:4")]
    assert json.loads(result["findings"][0]["case_id"]) == ["a,b", "0"]


@pytest.mark.parametrize(
    "line",
    [
        '{"seed":null,"success":true}',
        '{"seed":[],"success":false}',
        '{"seed":false,"success":true}',
        '{"seed":1,"seed":2,"success":true}',
        '{"seed":1,"success":null}',
        '{"seed":1,"success":"timeout"}',
        '{"seed":1,"success":false,"valid":false}',
        '{"seed":1,"success":false,"evaluated":false}',
        '{"seed":1,"success":false,"aborted":true}',
        '{"seed":1,"success":false,"status":"skipped"}',
        '{"seed":1,"success":false,"timeout":true}',
    ],
)
def test_do_not_score_ambiguous_rows(tmp_path, line):
    path = tmp_path / "episodes.jsonl"
    path.write_text("\n" + line + "\n")
    with pytest.raises(AssertionError, match="episodes.jsonl:2"):
        assert_audit(path, plan={"version": 1, "input": {"id": ["seed"]}})


def test_plan_roundtrip_for_csv_shards_and_strict_verdicts(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    first = runs / "a.csv"
    first.write_text("seed,ok\n1,True\n")
    (runs / "b.csv").write_text("seed,ok\n2,0\n")
    plan = tmp_path / "cases.toml"
    cli(0, runs, "--id", "seed", "--success", "ok", "--out", plan, command="plan")
    assert assert_audit(runs, plan=plan)["episodes"] == 2
    first.write_text("seed,ok\n3,False\n")
    with pytest.raises(AssertionError, match="missing_case"):
        assert_audit(runs, plan=plan)
    for text in (
        "seed,ok,ok\n1,1,0\n",
        "seed,ok\n1,2\n",
        "seed,ok\n1, \n",
        "seed,ok\n1,0,1\n",
        "seed,ok\n1\n",
        "seed,ok\n",
        "seed,ok\n1,skipped\n",
    ):
        first.write_text(text)
        with pytest.raises(AssertionError, match="a.csv"):
            assert_audit(runs, plan=plan)


def test_duplicates_preserve_missing_cases_and_skip_ambiguous_outcomes(tmp_path):
    run = tmp_path / "results.jsonl"
    run.write_text(
        '{"case_id":"a","success":false}\n{"case_id":"b","success":true}\n'
        '{"case_id":"a","success":true}\n{"case_id":"a","success":false}\n'
    )
    plan = tmp_path / "test.toml"
    plan.write_text('version=1\ncases=["a","b","c"]\n')
    base = tmp_path / "ref.jsonl"
    base.write_text('{"case_id":"a","success":true}\n{"case_id":"b","success":true}\n')
    args = run, "--plan", plan, "--baseline", base
    data = cli(2, *args, "--json")
    assert data["status"] == "invalid" and data["paired"] == 1
    assert data["coverage"] == {
        "reference": "plan",
        "recorded": 4,
        "unique": 2,
        "duplicates": 2,
        "expected": 3,
        "matched": 2,
        "missing": 1,
        "unexpected": 0,
        "unverified": 0,
    }
    assert [f["code"] for f in data["findings"]] == ["duplicate_case"] * 2 + ["missing_case"]
    first = data["findings"][0]
    assert first["first_source"] == "results.jsonl:1" and first["source"] == "results.jsonl:3"
    assert data["findings"][-1]["case_id"] == "c"
    md = cli(2, *args, "--markdown")
    assert "results.jsonl:1" in md and "results.jsonl:3" in md and "2 duplicates" in md
    with pytest.raises(AssertionError, match="duplicate"):
        assert_audit(run, plan=plan)
    assert cli(2, base, "--baseline", run, "--json")["status"] == "invalid"


def test_group_expansion_only_relaxes_wholly_new_groups(tmp_path):
    base = tmp_path / "base.csv"
    header = "arm,task,init,success\n"
    base.write_text(header + "A,t,1,1\nA,t,2,0\nB,t,1,1\n")
    run = tmp_path / "current.csv"
    run.write_text(base.read_text() + "C,t,1,1\n")
    args = run, "--baseline", base
    assert cli(1, *args, "--id", "arm,task,init", "--json")["coverage"]["unexpected"] == 1
    grouped = *args, "--group-by", "arm", "--id", "task,init"
    data = cli(0, *grouped, "--json")
    assert data["paired"] == 3 and data["coverage"]["unexpected"] == 0
    assert data["groups"][-1] == {"values": ["C"], "kind": "new", "unique": 1, "baseline": 0}
    assert "New group" in cli(0, *grouped, "--markdown")
    run.write_text(header + "A,t,1,0\nA,t,3,1\nC,t,1,1\n")
    data = cli(1, *grouped, "--json")
    assert sorted(f["code"] for f in data["findings"]) == [
        "missing_case",
        "missing_case",
        "regression",
        "unexpected_case",
    ]
    assert data["groups"][1]["kind"] == "missing"
    run.write_text(base.read_text() + "C,t,1,1\nC,t,1,0\n")
    assert cli(2, *grouped, "--json")["coverage"]["duplicates"] == 1
    run.write_text(base.read_text() + "C,t,1,\n")
    assert "current.csv:5" in cli(2, *grouped, "--json")["error"]


def test_python_mapping_preserves_claims_and_required_columns_in_new_group(tmp_path):
    base = tmp_path / "base.csv"
    run = tmp_path / "run.csv"
    base.write_text("arm,trial,won,claim,steps\nA,1,1,success,10\n")
    run.write_text(base.read_text() + "B,1,0,success,9\n")
    columns = {"id": ["trial"], "group_by": ["arm"], "success": "won"}
    plan = {"version": 1, "require": ["steps"]}
    with pytest.raises(AssertionError, match="conflict"):
        assert_audit(run, baseline=base, plan=plan, columns=columns)
    run.write_text(base.read_text() + "B,1,0,failure,0\n")
    report = assert_audit(run, baseline=base, plan=plan, columns=columns)
    assert report["successes"] == 1
    run.write_text(base.read_text() + "B,1,0,failure,\n")
    with pytest.raises(AssertionError, match="missing_field"):
        assert_audit(run, baseline=base, plan=plan, columns=columns)


def test_group_mapping_does_not_override_a_reviewed_plan(tmp_path):
    run = tmp_path / "x.jsonl"
    run.write_text('{"name":"A","task":"lift","ok":true}\n')
    plan = tmp_path / "plan.toml"
    cli(
        0,
        run,
        "--id",
        "task",
        "--success",
        "ok",
        "--group-by",
        "name",
        "--out",
        plan,
        command="plan",
    )
    base = tmp_path / "base.jsonl"
    base.write_text(run.read_text())
    run.write_text(run.read_text() + '{"name":"B","task":"lift","ok":false}\n')
    assert cli(1, run, "--plan", plan, "--baseline", base, "--json")["coverage"]["unexpected"] == 1
    for opts in (("--format", "openpi"), ("--task", "x"), ("--id", "task"), ("--model", "a")):
        assert cli(2, run, "--plan", plan, *opts, "--json")["status"] == "invalid"
    for columns in (
        {},
        {"id": []},
        {"id": ["name", "name"]},
        {"id": ["name"], "success": "name"},
        {"id": ["task"], "group_by": "name"},
        {"id": ["task"], "unknown": 1},
    ):
        with pytest.raises(AssertionError):
            assert_audit(run, columns=columns)


def test_no_denominator_from_anonymous_rows_or_an_unplanned_run(tmp_path):
    run = tmp_path / "r.json"
    run.write_text('[{"case_id":"a","success":true}]')
    result = assert_audit(run)
    assert result["coverage"]["expected"] is None and result["coverage"]["missing"] is None
    run.write_text('{"per_episode":[{"episode_ix":0,"seed":null,"success":true}]}')
    plan = tmp_path / "plan.toml"
    plan.write_text('version=1\ntask="push"\ncases=["a"]')
    c = cli(1, run, "--plan", plan, "--json")["coverage"]
    assert c["missing"] is None and c["unverified"] == 1
    assert "Coverage unknown" in cli(0, run, "--task", "push", "--baseline", run)


@pytest.mark.parametrize(
    "extra",
    [
        '"status":"  TIMEOUT "',
        '"end_reason":"timeout"',
        '"status":"cancelled"',
        '"status":"unscored"',
        '"aborted":"False","skipped":true',
    ],
)
def test_non_decisions_are_never_decoded_as_losses(tmp_path, extra):
    run = tmp_path / "partial.jsonl"
    run.write_text('{"trial":0,"success":0,' + extra + "}\n")
    result = cli(2, run, "--id", "trial", "--json")
    assert "unscored" in result["error"]


def test_required_table_evidence_is_not_filled_by_internal_metadata(tmp_path):
    run = tmp_path / "rows.csv"
    plan = {"version": 1, "require": ["source"], "input": {"id": ["seed"]}}
    run.write_text("seed,success\n1,1\n")
    with pytest.raises(AssertionError, match="missing_field"):
        assert_audit(run, plan=plan)
    plan["require"] = ["source", "notes", "conditions", "steps"]
    run.write_text("seed,success,source,notes,conditions,steps\n1,1,cam-0,stable,dry,0\n")
    assert assert_audit(run, plan=plan)["episodes"] == 1


def test_csv_comments_precede_quoted_headers_only(tmp_path):
    run = tmp_path / "rows.csv"
    run.write_text('# metadata\n"#seed",success\n"#start",1\n"#start",0\n')
    data = cli(2, run, "--id", "#seed", "--json")
    assert data["findings"][0]["first_source"] == "rows.csv:3"
    assert data["findings"][0]["source"] == "rows.csv:4"


def test_id_table_plan_detects_joint_gaps_without_cartesian_product(tmp_path):
    ids = tmp_path / "starts.csv"
    ids.write_text('policy,pose\n"A,B",0\nZ,7\n')
    rows = tmp_path / "episodes.jsonl"
    rows.write_text('{"policy":"A,B","pose":0,"won":true}\n')
    args = rows, "--plan", ids, "--id", "policy,pose", "--success", "won"
    result = cli(1, *args, "--baseline", rows, "--json")
    assert result["coverage"]["expected"] == 2
    assert result["coverage"]["matched"] == 1
    assert result["findings"][0]["case_id"] == '["Z","7"]'
    assert result["findings"][0]["inherited"]
    rows.write_text(rows.read_text() + '{"policy":"Z","pose":7,"won":false}\n')
    assert cli(0, *args, "--json")["successes"] == 1
    rows.write_text('{"policy":"A,B","pose":0}\n')
    assert "won" in cli(2, *args, "--json")["error"]


def test_freeze_independent_rows_and_reject_bad_ids(tmp_path):
    ids = tmp_path / "ids.jsonl"
    ids.write_text('{"arm":"A","trial":"01"}\n{"arm":"B","trial":1}\n')
    plan = tmp_path / "cases.toml"
    args = "--from-ids", ids, "--id", "trial", "--group-by", "arm", "--success", "ok"
    preview = cli(0, *args, "--out", plan, command="plan")
    assert "2 cases" in preview and "ids.jsonl" in preview and "arm, trial" in preview
    current = tmp_path / "scores.csv"
    current.write_text("trial,arm,ok\n1,B,0\n01,A,1\n")
    assert assert_audit(current, plan=plan)["coverage"]["matched"] == 2
    cli(2, *args, "--out", plan, command="plan")
    cli(2, ids, "--id", "trial", "--out", tmp_path / "bad.toml", command="plan")
    ids.write_text('{"trial":1}\n{"trial":"1"}\n')
    with pytest.raises(AssertionError, match="duplicate plan case.*ids.jsonl:1.*ids.jsonl:2"):
        assert_audit(current, plan=ids, columns={"id": ["trial"], "success": "ok"})
    for text in ('{"trial":null}', '{"trial":" "}', "{}", ""):
        ids.write_text(text)
        cli(2, current, "--plan", ids, "--id", "trial", "--json")


def test_direct_plan_cannot_also_be_a_result_shard(tmp_path):
    rows = tmp_path / "scores.csv"
    rows.write_text("pose,success\n7,1\n")
    for candidate in (rows, tmp_path):
        error = cli(2, candidate, "--plan", rows, "--id", "pose", "--json")
        assert "separate" in error["error"]


def test_audit_shows_plan_and_limits_of_binary_pairing(tmp_path):
    rows = tmp_path / "scores.csv"
    old = tmp_path / "old.csv"
    ids = tmp_path / "list.csv"
    old.write_text("policy,trial,won,final_coverage\na,0,1,0.99\n")
    rows.write_text("policy,trial,won,final_coverage\na,0,1,0.6\nb,1,0,0.1\n")
    ids.write_text("policy,trial\na,0\nb,1\n")
    args = rows, "--baseline", old, "--id", "trial", "--group-by", "policy", "--success", "won"
    data = cli(0, *args, "--json")
    assert data["scope"]["outcome_pairs"] == 1
    assert data["scope"]["identity_columns"] == ["policy", "trial"]
    assert data["scope"]["success_field"] == "won"
    for mode in [(), ("--markdown",)]:
        summary = cli(0, *args, *mode)
        assert "New groups have no baseline" in summary
        assert "New group coverage is unknown" in summary
        assert "Continuous scores and rankings" in summary
        assert "shared omissions" in summary
    planned = cli(0, *args, "--plan", ids, "--markdown")
    assert "list.csv" in planned and "by row" in planned and "2/2" in planned
    assert "shared omissions" not in planned
    assert "New group coverage is unknown" not in planned


def test_lerobot_reveals_which_summary_fields_were_checked(tmp_path):
    run = tmp_path / "eval_info.json"
    entries = [
        {
            "task_group": "move",
            "task_id": t,
            "pc_success": 99.0,
            "metrics": {
                "per_episode": [
                    {"episode_ix": i, "seed": 10 + i, "success": i < 2} for i in range(4)
                ]
            },
        }
        for t in range(2)
    ]
    data = {"per_task": entries, "overall": {"n_success": 4, "pc_success": 99.0}}
    run.write_text(json.dumps(data))
    result = cli(0, run, "--json")
    assert result["successes"] == 4
    assert result["status"] == "warn" and result["warnings"] == 3
    assert result["scope"]["lerobot_checks"] == [
        "overall.n_success",
        "overall.pc_success",
        "per_task[].pc_success",
    ]
    assert {f["source"] for f in result["findings"] if f["field"] == "per_task[].pc_success"} == {
        "eval_info.json:per_task[0]",
        "eval_info.json:per_task[1]",
    }
    for mode in [(), ("--markdown",)]:
        text = cli(0, run, *mode)
        assert "overall.n_success" in text and "pc_success" in text
        assert "Coverage unknown" in text and "horizon" in text and "post-terminal" in text
        assert "4/8" in text and "episode_ix" in text
    sidecar = tmp_path / "metrics.json"
    sidecar.write_text('{"smoke":false,"pc_success":50}')
    with pytest.warns(UserWarning, match="pc_success_mismatch"):
        assert "metrics.json.pc_success" in assert_audit(run)["scope"]["lerobot_checks"]
    data["overall"]["n_success"] = 5
    run.write_text(json.dumps(data))
    assert "n_success disagrees" in cli(2, run, "--json")["error"]
    data["overall"]["n_success"] = 4
    entries[0]["metrics"]["per_episode"][1]["episode_ix"] = 0
    run.write_text(json.dumps(data))
    assert "episode_ix" in cli(2, run, "--json")["error"]


def test_report_preserves_unknown_identity_and_conflict_direction(tmp_path):
    parent = tmp_path / "old.json"
    run = tmp_path / "current.json"
    parent.write_text('{"per_episode":[{"episode_ix":0,"seed":1,"success":true}]}')
    run.write_text(parent.read_text().replace('"seed":1', '"seed":null'))
    args = run, "--task", "push", "--baseline", parent
    data = cli(1, *args, "--json")
    assert data["coverage"]["missing"] is None and data["coverage"]["unverified"] == 1
    assert data["findings"][0]["identity_unverified"]
    report = cli(1, *args)
    assert "1 unverified" in report and "missing_case" not in report
    run.write_text('[{"case_id":"b","claim":"success","success":false}]')
    assert "claim=success, evaluator=failure" in cli(1, run, "--markdown")
    plan = tmp_path / "files.toml"
    plan.write_text('version=1\nfiles=["current.json"]')
    summary = cli(1, run, "--plan", plan)
    assert "Artifact rules" in summary and "Supply --plan" not in summary
    assert "provenance" in summary and "replacement" in summary
    run.write_text('[{"case_id":"b","claim":"unknown","success":false}]')
    assert "no explicit verdict" in cli(0, run)
    assert cli(0, run, "--json")["scope"]["unknown_claims"] == 1


def test_summary_counts_unverified_ids_even_after_truncation(tmp_path):
    old = tmp_path / "old.json"
    current = tmp_path / "current.json"
    rows = [{"episode_ix": i, "seed": i, "success": True} for i in range(21)]
    old.write_text(json.dumps({"per_episode": rows}))
    current.write_text(json.dumps({"successes": [True] * 21}))
    summary = cli(1, current, "--task", "push", "--baseline", old)
    assert "21 unverified_identity" in summary and "missing_case" not in summary


def test_mixed_directory_does_not_attribute_other_rows_to_lerobot(tmp_path):
    (tmp_path / "eval_info.json").write_text(
        '{"per_episode":[{"episode_ix":0,"seed":1,"success":true}]}'
    )
    (tmp_path / "more.jsonl").write_text('{"case_id":"x","success":false}\n')
    summary = cli(0, tmp_path, "--task", "push")
    assert "Overall · 1/2 succeeded" in summary
    assert "LeRobot · episode_ix" in summary and "Video files not checked" in summary


def test_lerobot_inconsistent_overall_percentage_is_advisory(tmp_path):
    run = tmp_path / "eval_info.json"
    tasks = [
        {
            "task_group": "move",
            "task_id": t,
            "metrics": {
                "per_episode": [{"episode_ix": i, "seed": i, "success": i < 2} for i in range(4)]
            },
        }
        for t in range(2)
    ]
    run.write_text(json.dumps({"per_task": tasks, "overall": {"n_success": 4, "pc_success": 99}}))
    result = cli(0, run, "--json")
    assert result["status"] == "warn" and result["warnings"] == 1
    assert result["successes"] == 4 and result["blocking"] == 0
    (finding,) = result["findings"]
    assert finding["code"] == "pc_success_mismatch" and finding["field"] == "overall.pc_success"
    assert (finding["reported"], finding["computed"], finding["difference_pp"]) == (99, 50, 49)
    for mode in [(), ("--markdown",)]:
        summary = cli(0, run, *mode)
        assert "WARN" in summary and "4/8 succeeded" in summary
        assert "reported 99%" in summary and "computed 50%" in summary and "49 pp" in summary
    with pytest.warns(UserWarning, match="overall.pc_success"):
        assert assert_audit(run)["status"] == "warn"


@pytest.mark.parametrize("rate", [100 / 3, 33.33, 33.3, 33, 33.333333333333336])
def test_lerobot_accepts_rounded_success_rates(tmp_path, rate):
    run = tmp_path / "eval_info.json"
    episodes = [{"episode_ix": i, "seed": i, "success": i == 0} for i in range(3)]
    run.write_text(json.dumps({"per_episode": episodes, "aggregated": {"pc_success": rate}}))
    result = assert_audit(run, task="pick")
    assert result["status"] == "pass"
    assert result["scope"]["lerobot_checks"] == ["aggregated.pc_success"]


@pytest.mark.parametrize("value", [False, "50", None, [], float("nan"), float("inf"), -0.1, 101])
def test_invalid_rate_is_advisory_and_safe_to_serialize(tmp_path, value):
    run = tmp_path / "eval_info.json"
    run.write_text(
        json.dumps(
            {
                "per_episode": [{"episode_ix": 0, "seed": 1, "success": False}],
                "aggregated": {"pc_success": value},
            }
        )
    )
    result = cli(0, run, "--task", "pick", "--json")
    assert result["status"] == "warn" and result["findings"][0]["code"] == "invalid_pc_success"
    json.dumps(result, allow_nan=False)


def test_rate_uses_all_episodes_only_when_available(tmp_path):
    path = tmp_path / "eval_info.json"
    tasks = [
        {
            "task_group": "move",
            "task_id": task_id,
            "pc_success": 100 if success else 0,
            "metrics": {
                "per_episode": [{"episode_ix": i, "seed": i, "success": success} for i in range(n)]
            },
        }
        for task_id, n, success in [(0, 1, True), (1, 3, False)]
    ]
    data = {
        "per_task": tasks,
        "overall": {"pc_success": 25},
        "per_group": {"move": {"pc_success": 25}},
    }
    path.write_text(json.dumps(data))
    assert cli(0, path, "--json")["status"] == "pass"
    data["per_group"]["move"]["pc_success"] = 50
    path.write_text(json.dumps(data))
    result = cli(0, path, "--json")
    assert result["status"] == "warn"
    assert result["findings"][0]["computed"] == 25
    tasks[1]["metrics"] = {"successes": [False, False, False]}
    path.write_text(json.dumps(data))
    result = cli(0, path, "--json")
    assert len(result["scope"]["unverified_rates"]) == 3
    assert [f["code"] for f in result["findings"]] == ["missing_per_episode"]
    assert "unverified" in cli(0, path)


def test_success_rate_baseline_tracks_the_same_task_and_requires_a_recheck(tmp_path):
    old, run = tmp_path / "old.json", tmp_path / "new.json"
    rows = [{"episode_ix": 0, "success": True, "seed": 0}]

    def result(value):
        return json.dumps({"per_episode": rows, "aggregated": value})

    old.write_text(result({"pc_success": 0}))
    run.write_text(old.read_text())
    args = run, "--task", "push", "--baseline", old, "--json"
    assert cli(0, *args)["inherited"] == 1
    run.write_text(result({}))
    assert cli(0, *args)["resolved"] == 0
    run.write_text(result({"pc_success": 100}))
    assert cli(0, *args)["resolved"] == 1


def test_rate_omissions_and_unmatched_group_counts_are_explicit(tmp_path):
    run = tmp_path / "eval_info.json"
    task = {
        "task_group": "push",
        "task_id": 0,
        "metrics": {"per_episode": [{"episode_ix": 0, "success": True, "seed": 0}]},
    }
    run.write_text(json.dumps({"per_task": [task]}))
    assert "No supported embedded pc_success" in cli(0, run)
    group = {"push": {"pc_success": 0, "n_episodes": True}}
    run.write_text(json.dumps({"per_task": [task], "per_group": group}))
    report = cli(0, run, "--json")
    assert report["status"] == "pass" and len(report["scope"]["unverified_rates"]) == 1
    assert "per_group[].pc_success" not in report["scope"]["lerobot_checks"]
