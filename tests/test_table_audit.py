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
