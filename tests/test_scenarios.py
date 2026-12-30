import json
import subprocess
import sys

from roborundiff import assert_audit


def cli(code, *args):
    result = subprocess.run(
        [sys.executable, "-m", "roborundiff", "audit", *args],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == code, result.stderr + result.stdout[:400]
    return json.loads(result.stdout) if "--json" in args else result.stdout


def test_trial_identity_and_scenario_labels_are_separate(tmp_path):
    path = tmp_path / "episodes.csv"
    path.write_text("arm,trial,task,start,success\na,0,p,7,1\na,1,p,7,0\nb,0,p,7,1\nb,1,q,7,1\n")
    args = [path, "--group-by", "arm", "--id", "trial", "--scenario", "task,start"]
    report = cli(0, *args, "--json")
    assert report["status"] == "pass" and report["coverage"]["unique"] == 4
    s = report["scenarios"]
    assert (s["unique"], s["repeats"], s["unknown"]) == (3, 1, 0)
    assert s["fields"] == ["task", "start"]
    assert "3 distinct" in cli(0, *args, "--markdown")


def test_baseline_reports_overlap_but_does_not_compare_unrelated_outcomes(tmp_path):
    base, result = tmp_path / "old.csv", tmp_path / "new.csv"
    base.write_text("i,start,success\n0,11,1\n1,22,1\n")
    result.write_text("i,start,success\n0,11,1\n1,33,0\n")
    args = [result, "--baseline", base, "--id", "i", "--scenario", "start"]
    data = cli(0, *args, "--json")
    s = data["scenarios"]
    assert (s["baseline_unique"], s["shared"], s["baseline_only"], s["candidate_only"]) == (
        2,
        1,
        1,
        1,
    )
    assert data["scope"]["outcome_pairs"] == 1 and s["mismatched_pairs"] == 1
    assert [x["code"] for x in data["findings"]] == ["scenario_changed"]
    assert "1 shared" in cli(0, *args)


def test_lerobot_observes_reported_start_without_promoting_seeds(tmp_path):
    path = tmp_path / "eval_info.json"

    def save(ids):
        episodes = [
            {
                "episode_ix": i,
                "seed": 100 + i,
                "success": True,
                "metrics": {} if v is None else {"init_state_id": v},
            }
            for i, v in enumerate(ids)
        ]
        path.write_text(json.dumps({"per_episode": episodes}))

    save([0, 0, 2])
    report = assert_audit(path, task="libero")
    assert report["scenarios"]["unique"] == 2
    assert report["scenarios"]["repeats"] == 1
    assert report["scenarios"]["fields"] == ["metrics.init_state_id"]
    save([None, None, None])
    assert assert_audit(path, task="libero")["scenarios"]["unique"] is None
    assert "unknown" in cli(0, path, "--task", "libero")


def test_lost_start_label_blocks_even_if_coverage_minimum_is_met(tmp_path):
    base, result = tmp_path / "a.json", tmp_path / "b.json"
    records = [
        {"episode_ix": i, "seed": i, "success": True, "metrics": {"init_state_id": i}}
        for i in range(38)
    ]
    base.write_text(json.dumps({"per_episode": records}))
    records[0].update(success=False, metrics={})
    result.write_text(json.dumps({"per_episode": records}))
    args = [result, "--task", "test", "--baseline", base]
    report = cli(1, *args, "--json")
    assert report["scenarios"]["unknown"] == 1
    assert report["scenarios"]["shared"] is None and report["scenarios"]["baseline_only"] is None
    assert report["scenarios"]["mismatched_pairs"] == 0
    assert report["scope"]["outcome_pairs"] == 37
    assert [f["code"] for f in report["findings"]] == ["scenario_label_lost"]
    assert report["findings"][0]["baseline_scenario"] == 0
    assert report["findings"][0]["candidate_scenario"] is None
    gated = cli(1, *args, "--min-pair-coverage", "95", "--json")
    assert gated["pair_coverage"]["met"] and gated["blocking"] == 1
    assert "1 unverified" in cli(1, *args)
    import pytest

    with pytest.raises(AssertionError, match="scenario_label_lost") as exc:
        assert_audit(result, task="test", baseline=base, min_pair_coverage=95)
    assert "candidate has no usable start label" in str(exc.value)
    assert "Neither file" not in str(exc.value)
    gained = cli(0, base, "--task", "test", "--baseline", result, "--json")
    assert [f["code"] for f in gained["findings"]] == ["scenario_unverified"]
    records[0].update(success=True, metrics={"init_state_id": 0.5})
    result.write_text(json.dumps({"per_episode": records}))
    assert "scenario_label_lost" in cli(1, *args)


def test_count_protocol_applies_to_observed_starts_only(tmp_path):
    path = tmp_path / "rollouts.csv"
    path.write_text("i,pose,success\n0,a,0\n1,a,1\n2,b,1\n3,b,0\n")
    args = [path, "--id", "i", "--scenario", "pose", "--repeats"]
    assert cli(0, *args, "2", "--json")["scenarios"]["repeats"] == 2
    data = cli(1, *args, "1", "--json")
    assert [x["code"] for x in data["findings"]] == ["scenario_count"] * 2
    assert data["scenarios"]["expected_repeats"] == 1
    assert data["scenarios"]["unique"] == 2 and data["coverage"]["expected"] is None
    cli(2, *args, "0")
    cli(2, path, "--id", "i", "--repeats", "2")


def test_scenario_plan_checks_membership_and_multiplicity_without_replica_column(tmp_path):
    plan, path = tmp_path / "starts.csv", tmp_path / "trial.csv"
    plan.write_text("arm,pose\na,1\na,2\na,2\nb,1\n")
    path.write_text("arm,i,pose,success\na,0,1,1\na,1,1,1\nb,0,1,0\nb,1,9,0\n")
    args = [path, "--id", "i", "--group-by", "arm", "--scenario", "pose", "--scenario-plan"]
    report = cli(1, *args, plan, "--json")
    assert report["coverage"]["expected"] is None
    assert sorted(x["code"] for x in report["findings"]) == [
        "missing_scenario",
        "scenario_count",
        "unexpected_scenario",
    ]
    assert "2/3" in cli(1, *args, plan)
    path.write_text("arm,i,pose,success\na,0,2,1\na,1,1,1\nb,0,1,0\na,2,2,1\n")
    assert cli(0, *args, plan, "--json")["scenarios"]["plan"]["missing"] == 0
    cli(2, *args, path)
    cli(2, *args, plan, "--repeats", "2")


def test_libero_reseeded_trials_are_scoped_by_task_and_policy(tmp_path):
    p = tmp_path / "run.json"
    p.write_text(
        json.dumps(
            [
                {
                    "policy": policy,
                    "suite": "object",
                    "task_id": task,
                    "init_state": 7,
                    "seed": seed,
                    "env_mode": "fresh",
                    "reseeded": True,
                    "success": False,
                }
                for policy in ("a", "b")
                for task in (0, 1)
                for seed in range(3)
            ]
        )
    )
    s = assert_audit(p, repeats=3)["scenarios"]
    assert (s["unique"], s["repeats"]) == (4, 8)


def test_legacy_lerobot_episode_index_needs_no_renaming_but_conflicts_are_invalid(tmp_path):
    p = tmp_path / "eval_info.json"
    episode = {"episode_index": 0, "seed": 4, "success": True}
    p.write_text(json.dumps({"per_episode": [episode]}))
    report = assert_audit(p, task="push")
    assert report["scenarios"]["unknown"] == 1
    assert "episode_index" in cli(0, p, "--task", "push")
    episode["episode_ix"] = 1
    p.write_text(json.dumps({"per_episode": [episode]}))
    cli(2, p, "--task", "push")


def test_float32_lerobot_metrics_are_scoped_and_bad_values_do_not_become_ids(tmp_path):
    p = tmp_path / "eval_info.json"

    def task(i, labels):
        return {
            "task_id": i,
            "task_group": "libero",
            "metrics": {
                "per_episode": [
                    {"episode_ix": j, "seed": j, "metrics": {"init_state_id": v}, "success": True}
                    for j, v in enumerate(labels)
                ]
            },
        }

    p.write_text(json.dumps({"per_task": [task(0, [1.0, 1]), task(1, [1.0, True, 1.5, -1.0])]}))
    s = assert_audit(p)["scenarios"]
    assert (s["unique"], s["repeats"], s["unknown"]) == (2, 1, 3)
    cli(2, p, "--repeats", "1")


def test_overlap_is_separate_from_trial_pairing_and_has_diagnostics(tmp_path):
    old, new = tmp_path / "base.csv", tmp_path / "current.csv"
    old.write_text("slot,pose,success\n0,a,1\n1,b,1\n2,c,1\n")
    new.write_text("slot,pose,success\n0,b,0\n1,a,0\n2,c,0\n")
    args = [new, "--baseline", old, "--id", "slot", "--scenario", "pose"]
    report = cli(1, *args, "--json")
    assert report["scenarios"]["shared"] == 3 and report["scenarios"]["mismatched_pairs"] == 2
    assert report["scope"]["outcome_pairs"] == 1
    assert [f["case_id"] for f in report["findings"] if f["code"] == "regression"] == ["2"]
    detail = next(f for f in report["findings"] if f["case_id"] == "0")
    assert detail["baseline_scenario"] == ["a"] and detail["candidate_scenario"] == ["b"]
    text = cli(1, *args, "--markdown")
    assert "2 changed" in text and "3 baseline" in text


def test_flat_seed_key_identifies_recorded_values_only(tmp_path):
    log = tmp_path / "log.csv"
    log.write_text("t,env_seed,success\n0,0,0\n1,0,1\n")
    text = cli(0, log, "--id", "t", "--scenario", "env_seed")
    assert "1 distinct" in text and "physical" in text
    assert "trial" in text.lower()
    for invalid in ("", "env_seed,env_seed", "success", "missing"):
        cli(2, log, "--id", "t", "--scenario", invalid, "--json")


def test_matching_labels_can_hide_a_deficit_on_one_and_a_surplus_on_another(tmp_path):
    plan, log = tmp_path / "plan.csv", tmp_path / "log.csv"
    plan.write_text("pose\na\na\nb\nb\n")
    log.write_text("i,pose,success\n0,a,1\n1,a,0\n2,a,1\n3,b,0\n")
    args = [log, "--id", "i", "--scenario", "pose", "--scenario-plan", plan]
    info = cli(1, *args, "--json")["scenarios"]["plan"]
    assert info["matched"] == 2 and info["missing"] == info["unexpected"] == 0
    assert info["missing_trials"] == info["extra_trials"] == 1
    assert "1 short · 1 extra" in cli(1, *args, "--markdown")


def test_existing_scenario_violations_still_block_without_becoming_new(tmp_path):
    base, result, plan = tmp_path / "old.csv", tmp_path / "new.csv", tmp_path / "plan.csv"
    plan.write_text("pose\na\nb\n")
    base.write_text("i,pose,success\n0,a,1\n1,a,1\n")
    result.write_text(base.read_text())
    args = [result, "--baseline", base, "--id", "i", "--scenario", "pose", "--json"]
    report = cli(1, *args, "--scenario-plan", plan)
    assert report["blocking"] == report["inherited"] == 2 and report["new"] == 0
    assert report["scope"]["scenario_plan"] == plan.name
    assert cli(1, *args, "--repeats", "1")["inherited"] == 1
    result.write_text("i,pose,success\n0,a,1\n1,b,1\n")
    repaired = cli(0, *args, "--scenario-plan", plan)
    assert {f["code"] for f in repaired["resolved_findings"]} == {
        "scenario_count",
        "missing_scenario",
    }
    result.write_text("i,pose,success\n0,a,1\n1,a,1\n2,a,1\n")
    worse = cli(1, *args, "--repeats", "1")
    assert not next(f for f in worse["findings"] if f["code"] == "scenario_count")["inherited"]
    assert worse["resolved"] == 0


def test_zero_comparable_pairs_call_out_the_limit_and_suggest_a_stable_id(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text("trial,pose,success\n0,A,1\n1,B,0\n")
    b.write_text("trial,pose,success\n0,B,0\n1,A,1\n")
    args = [b, "--baseline", a, "--scenario", "pose"]
    summary = cli(0, *args, "--id", "trial", "--markdown")
    assert "No outcomes compared" in summary and "--id" in summary
    assert "No outcomes compared" not in cli(0, *args, "--id", "pose")


def test_pair_threshold_blocks_inadequate_evidence_without_creating_regressions(tmp_path):
    base, run = tmp_path / "base.csv", tmp_path / "run.csv"
    base.write_text("slot,pose,success\n0,a,1\n1,b,1\n2,c,1\n3,d,1\n")
    run.write_text("slot,pose,success\n0,a,1\n1,b,1\n2,c,1\n3,e,0\n")
    args = [run, "--baseline", base, "--id", "slot", "--scenario", "pose"]
    assert cli(0, *args, "--json")["status"] == "warn"
    data = cli(1, *args, "--min-pair-coverage", "95", "--json")
    assert data["pair_coverage"] == {
        "verified": 3,
        "baseline_trials": 4,
        "minimum_percent": 95,
        "required_pairs": 4,
        "met": False,
    }
    assert [f["code"] for f in data["findings"]] == ["low_pair_coverage", "scenario_changed"]
    assert cli(0, *args, "--min-pair-coverage", "75", "--json")["pair_coverage"]["met"]
    text = cli(1, *args, "--min-pair-coverage", "95", "--markdown")
    assert "3/4" in text and "95%" in text and "matching scenario labels" in text


def test_pair_minimum_validates_baseline_and_percent_before_reading(tmp_path):
    p = tmp_path / "run.csv"
    p.write_text("slot,pose,success\n1,9,1\n")
    args = [p, "--id", "slot", "--scenario", "pose", "--min-pair-coverage"]
    assert "--baseline" in cli(2, *args, "95", "--json")["error"]
    for invalid in ("0", "-1", "101", "95.5", "nan"):
        cli(2, *args, invalid, "--baseline", p)
    data = cli(0, *args, "100", "--baseline", p, "--json")
    assert data["pair_coverage"]["met"] and data["blocking"] == 0


def test_leaving_out_labels_does_not_turn_trial_matching_into_verified_starts(tmp_path):
    p = tmp_path / "eval_info.json"
    episodes = [{"episode_ix": i, "seed": i, "success": True} for i in range(4)]
    p.write_text(json.dumps({"per_episode": episodes}))
    args = [p, "--baseline", p, "--task", "push"]
    assert cli(0, *args, "--json")["status"] == "pass"
    data = cli(1, *args, "--min-pair-coverage", "1", "--json")
    assert data["scope"]["outcome_pairs"] == 4 and data["scenarios"]["unique"] is None
    assert data["pair_coverage"]["verified"] == 0
    assert "Unverified start labels" in cli(1, *args, "--min-pair-coverage", "95")
    for i, ep in enumerate(episodes):
        if i < 3:
            ep["metrics"] = {"init_state_id": i}
    episodes[0]["seed"] = None
    p.write_text(json.dumps({"per_episode": episodes}))
    data = cli(1, *args, "--min-pair-coverage", "51", "--json")
    assert data["pair_coverage"]["verified"] == 2
    assert data["pair_coverage"]["baseline_trials"] == 4
    assert data["scope"]["outcome_pairs"] == 3
    message = cli(0, *args, "--min-pair-coverage", "50")
    assert "Candidate pairs · 3/4" in message and "Matching start labels · 2/3" in message
    assert "Unverified start labels · 1/3" in message and "Pair coverage · 50%" in message
    assert cli(0, *args, "--min-pair-coverage", "50", "--json")["pair_coverage"]["met"]


def test_assertion_uses_all_baseline_trials_and_keeps_ordinary_findings(tmp_path):
    import pytest

    base, run = tmp_path / "a.csv", tmp_path / "b.csv"
    base.write_text("arm,i,pose,success\na,1,A,1\na,2,B,1\n")
    run.write_text("arm,i,pose,success\na,1,A,0\nb,3,C,1\n")
    opts = {"baseline": base, "columns": {"id": ["i"], "group_by": ["arm"]}, "scenario": ["pose"]}
    with pytest.raises(AssertionError) as exc:
        assert_audit(run, **opts, min_pair_coverage=95)
    message = str(exc.value)
    assert "1/2 baseline trials" in message and "low_pair_coverage" in message
    assert "regression" in message and "missing_case" in message
    for value in (True, 95.0, "95", 0):
        with pytest.raises(AssertionError, match="integer percentage"):
            assert_audit(base, **opts, min_pair_coverage=value)
    run.write_text(base.read_text() + "b,3,C,1\n")
    data = assert_audit(run, **opts, min_pair_coverage=100)
    assert data["pair_coverage"]["met"] and data["pair_coverage"]["verified"] == 2


def test_percentage_never_rounds_up_to_the_minimum(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    header = "slot,pose,success\n"
    a.write_text(header + "".join(f"{i},{i},1\n" for i in range(38)))
    b.write_text(header + "".join(f"{i},{1 - i if i < 2 else i},1\n" for i in range(38)))
    args = [b, "--baseline", a, "--id", "slot", "--scenario", "pose", "--min-pair-coverage"]
    summary = cli(1, *args, "95")
    assert "Pair coverage · 94.73%" in summary
    assert "36/38" in summary and "37 required" in summary
    assert "low_pair_coverage" not in cli(0, *args, "94")
    data = cli(
        0,
        b,
        "--baseline",
        a,
        "--id",
        "pose",
        "--scenario",
        "pose",
        "--min-pair-coverage",
        "100",
        "--json",
    )
    assert data["pair_coverage"]["verified"] == 38


def test_smoke_or_duplicate_records_do_not_supply_verified_pairs(tmp_path):
    p = tmp_path / "eval_info.json"
    p.write_text(
        json.dumps(
            {
                "per_episode": [
                    {"episode_ix": 0, "seed": 0, "metrics": {"init_state_id": 0}, "success": True}
                ]
            }
        )
    )
    (tmp_path / "metrics.json").write_text('{"smoke":true,"max_episode_steps":10}')
    smoke = cli(1, p, "--baseline", p, "--task", "test", "--min-pair-coverage", "1", "--json")
    assert smoke["scenarios"]["shared"] == 1 and smoke["pair_coverage"]["verified"] == 0
    base, current = tmp_path / "base.csv", tmp_path / "bad.csv"
    base.write_text("i,pose,success\n0,a,1\n1,b,1\n")
    current.write_text(base.read_text() + "0,a,1\n")
    bad = cli(
        2,
        current,
        "--baseline",
        base,
        "--id",
        "i",
        "--scenario",
        "pose",
        "--min-pair-coverage",
        "95",
        "--json",
    )
    assert bad["status"] == "invalid" and bad["pair_coverage"]["verified"] == 1


def test_eight_matching_episode_ids_leave_all_starts_unknown(tmp_path):
    a, b = tmp_path / "before.json", tmp_path / "after.json"
    episodes = [{"episode_ix": i, "seed": i, "success": i % 2 == 0} for i in range(8)]
    for path in (a, b):
        path.write_text(json.dumps({"per_episode": episodes}))
    args = [b, "--baseline", a, "--task", "push", "--min-pair-coverage", "95"]
    for flags in ([], ["--markdown"]):
        report = cli(1, *args, *flags)
        assert "Candidate pairs · 8/8 baseline trials" in report
        assert "Matching start labels · 0/8" in report
        assert "Changed start labels · 0/8" in report
        assert "Unverified start labels · 8/8" in report
        assert "Pair coverage · 0% · minimum 95% (8 required)" in report
        assert "Neither file provides usable start labels." in report
        assert "Episode IDs and seeds alone" in report
        assert "0/8 verified" not in report

    for i, ep in enumerate(episodes):
        ep["metrics"] = {"init_state_id": i}
    a.write_text(json.dumps({"per_episode": episodes}))
    episodes[7]["metrics"]["init_state_id"] = 99
    b.write_text(json.dumps({"per_episode": episodes}))
    for flags in ([], ["--markdown"]):
        report = cli(1, *args, *flags)
        assert "7/8 matching labels (87.5%)" in report
        assert "Changed start labels · 1/8" in report
        assert "Unverified start labels · 0/8" in report
        assert "do not verify physical starts" in report
        assert "Neither file" not in report
    data = cli(1, *args, "--json")
    assert data["scenarios"]["matching_pairs"] == 7
    assert "verified" not in data["findings"][0]["field"]


def test_swapped_slots_can_hide_a_loss_even_above_95_percent(tmp_path):
    base, run = tmp_path / "base.csv", tmp_path / "run.csv"
    header = "slot,pose,success\n"
    unchanged = "".join(f"{i},{i},1\n" for i in range(2, 100))
    base.write_text(header + "0,A,1\n1,B,0\n" + unchanged)
    run.write_text(header + "0,B,0\n1,A,0\n" + unchanged)
    args = [run, "--baseline", base, "--scenario", "pose", "--id"]
    warn = cli(0, *args, "slot", "--min-pair-coverage", "95")
    assert "Pair coverage · 98%" in warn
    assert "Skipped outcomes can hide regressions" in warn and "--id" in warn
    strict = cli(1, *args, "slot", "--min-pair-coverage", "100", "--json")
    assert {f["code"] for f in strict["findings"]} == {"scenario_changed", "low_pair_coverage"}
    stable = cli(1, *args, "pose", "--min-pair-coverage", "100", "--json")
    assert stable["pair_coverage"]["verified"] == 100
    assert [(f["code"], f["case_id"]) for f in stable["findings"]] == [("regression", "A")]
