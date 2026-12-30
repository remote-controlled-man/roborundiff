import json
import subprocess
import sys

from roborundiff import assert_audit


def cli(exit_code, *args):
    p = subprocess.run(
        [sys.executable, "-m", "roborundiff", "audit", *args],
        check=False,
        capture_output=True,
        text=True,
    )
    assert p.returncode == exit_code, p.stderr + p.stdout[:450]
    return json.loads(p.stdout) if "--json" in args else p.stdout


def test_no_overlap_is_visible_even_if_candidate_satisfies_plan(tmp_path):
    a, b, plan = (tmp_path / n for n in ("a.csv", "b.csv", "plan.csv"))
    a.write_text("seed,success\n1,1\n")
    b.write_text("seed,success\n2,0\n")
    plan.write_text("seed\n2\n")
    args = [b, "--baseline", a, "--id", "seed", "--plan", plan]
    r = cli(0, *args, "--json")
    assert r["status"] == "warn" and [x["code"] for x in r["findings"]] == ["no_comparable_pairs"]
    assert r["scope"]["outcome_pairs"] == 0
    assert "No outcomes compared" in cli(0, *args, "--markdown")


def test_explicit_protocol_skips_changed_trial_but_finds_other_regression(tmp_path):
    a, b = (tmp_path / n for n in ("before.csv", "after.csv"))
    a.write_text("id,kind,start,success\n1,delay,A,1\n2,push,B,1\n")
    b.write_text("id,kind,start,success\n2,push,B,0\n1,push,A,0\n")
    args = [b, "--baseline", a, "--id", "id", "--scenario", "start"]
    r = cli(1, *args, "--protocol", "kind", "--min-pair-coverage", "100", "--json")
    assert {(f["code"], f["case_id"]) for f in r["findings"]} == {
        ("protocol_changed", "1"),
        ("regression", "2"),
        ("low_pair_coverage", ""),
    }
    assert r["scope"]["outcome_pairs"] == r["pair_coverage"]["verified"] == 1
    assert r["scope"]["protocol_fields"] == ["kind"]
    mismatch = next(f for f in r["findings"] if f["code"] == "protocol_changed")
    assert mismatch["field"] == "kind" and mismatch["baseline_source"] == "before.csv:2"
    assert mismatch["source"] == "after.csv:3"
    assert "kind" in cli(1, *args, "--protocol", "kind", "--markdown")
    assert [f["code"] for f in cli(1, *args, "--json")["findings"]] == ["regression", "regression"]


def test_header_config_is_opt_in_and_unambiguous(tmp_path):
    import pytest

    a, b = (tmp_path / n for n in ("early.csv", "late.csv"))
    header = '# {"config":{"flow":{"steps":9999}}}\nid,success\n1,1\n'
    a.write_text(header)
    b.write_text(header.replace("9999", "10000"))
    opts = {"columns": {"id": ["id"]}, "baseline": a}
    assert assert_audit(b, **opts)["scope"]["outcome_pairs"] == 1
    field = "@config.flow.steps"
    result = cli(1, b, "--baseline", a, "--id", "id", "--protocol", field, "--json")
    assert result["scope"]["outcome_pairs"] == 0
    assert result["findings"][0]["code"] == "protocol_changed"
    assert "9999" not in json.dumps(result)
    for invalid in (
        "id,success\n1,1\n",
        "# {}\n" + header,
        header.replace("9999", "null"),
        header.replace("9999", '9999,"steps":9'),
    ):
        b.write_text(invalid)
        with pytest.raises(AssertionError, match="Invalid audit"):
            assert_audit(b, protocol=[field], **opts)
    b.write_text(header)
    for bad in (["id", "id"], [], ["success"], [""]):
        with pytest.raises(AssertionError, match="Invalid audit"):
            assert_audit(b, protocol=bad, **opts)


def test_nested_trial_conditions_are_typed(tmp_path):
    a, b = (tmp_path / n for n in ("early.jsonl", "late.jsonl"))
    a.write_text('{"id":0,"success":true,"protocol":{"wait":1}}\n')
    b.write_text(a.read_text().replace("1", "true"))
    r = cli(1, b, "--baseline", a, "--id", "id", "--protocol", "protocol.wait", "--json")
    assert r["findings"][0]["code"] == "protocol_changed"


def test_protocol_change_cannot_resolve_a_prior_conflict(tmp_path):
    a, b = (tmp_path / n for n in ("before.csv", "after.csv"))
    a.write_text("id,kind,claim,success\n1,delay,success,0\n")
    b.write_text("id,kind,claim,success\n1,push,success,1\n")
    opts = [b, "--baseline", a, "--id", "id", "--protocol", "kind"]
    r = cli(1, *opts, "--json")
    assert r["resolved"] == 0 and r["scope"]["run"] == "after.csv"
    assert r["scope"]["protocol_skipped"] == 1
    assert "after.csv" in cli(1, *opts)


def test_require_pairs_only_for_explicit_reproductions(tmp_path):
    a, b, plan = (tmp_path / n for n in ("a.csv", "b.csv", "plan.csv"))
    a.write_text("id,kind,success\n1,delay,1\n")
    b.write_text("id,kind,success\n2,delay,0\n")
    plan.write_text("id\n2\n")
    opts = [b, "--baseline", a, "--plan", plan, "--id", "id", "--protocol", "kind"]
    assert cli(1, *opts, "--json")["findings"][0]["code"] == "no_comparable_pairs"
    cli(2, b, "--id", "id", "--protocol", "kind")


def test_matching_labels_can_be_excluded_from_outcome_coverage(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text("trial,pose,mode,success\n1,A,x,1\n2,B,x,1\n")
    b.write_text("trial,pose,mode,success\n1,A,x,1\n2,B,y,0\n")
    r = cli(
        1,
        b,
        "--baseline",
        a,
        "--id",
        "trial",
        "--scenario",
        "pose",
        "--protocol",
        "mode",
        "--min-pair-coverage",
        "95",
        "--markdown",
    )
    assert "- Matching start labels · 2/2" in r
    assert "Pair coverage · 50%" in r
    assert "1 matching pair excluded from outcome comparison" in r


def test_initial_state_protocol_column_does_not_select_a_native_scenario(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text("trial,initial_state,success\n0,A,1\n")
    b.write_text("trial,initial_state,success\n0,B,0\n")
    args = ["--id", "trial", "--baseline", a, "--protocol", "initial_state", "--json"]
    same = cli(0, a, *args)
    assert same["scenarios"]["unique"] is None and same["scope"]["outcome_pairs"] == 1
    changed = cli(1, b, *args)
    assert [f["code"] for f in changed["findings"]] == ["protocol_changed"]
    selected = cli(0, a, *args, "--scenario", "initial_state")
    assert selected["scenarios"]["matching_pairs"] == 1
