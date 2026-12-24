import json
import subprocess
import sys

import pytest

from roborundiff import assert_audit


def test_robotuse_direct(tmp_path):
    d = tmp_path / "run" / "episode"
    d.mkdir(parents=True)
    row = {
        "environment": "lab",
        "robot_profile": "arm",
        "task": "lift",
        "seed": 0,
        "verifier_evaluated": True,
        "task_success": False,
    }
    (d / "summary.json").write_text(json.dumps(row))
    (d / "verifier.json").write_text('{"evaluated":true,"task_success":false}')
    plan = {
        "version": 1,
        "matrix": {
            "kind": "robotuse",
            "environment": "lab",
            "robot_profile": "arm",
            "tasks": ["lift"],
            "seeds": [0],
        },
    }
    assert assert_audit(tmp_path, format="robotuse", plan=plan)["episodes"] == 1
    row.update(orchestrator_result={"status": "completed"})
    (d / "summary.json").write_text(json.dumps(row))
    with pytest.raises(AssertionError, match="conflict"):
        assert_audit(tmp_path, format="robotuse")


def test_openpi_client(tmp_path):
    log = tmp_path / "client.log"
    lines = "Task suite: libero\nTask: lift\nStarting episode 1...\nSuccess: False\nTotal success rate: 0.0\nTotal episodes: 1"
    log.write_text(lines)
    plan = {
        "version": 1,
        "matrix": {
            "kind": "openpi",
            "suite": "libero",
            "tasks": ["lift"],
            "num_trials_per_task": 1,
            "seed": 0,
        },
    }
    assert assert_audit(log, format="openpi", seed=0, plan=plan)["status"] == "pass"
    for options in ({"format": "openpi"}, {"format": "robotuse", "seed": 1}, {"seed": 1}):
        with pytest.raises(AssertionError, match="seed"):
            assert_audit(log, **options)
    log.write_text(lines.replace("0.0", "1.0"))
    with pytest.raises(AssertionError, match="rate"):
        assert_audit(log, format="openpi", seed=7)


def test_robomimic_rollouts(tmp_path):
    rows = {"training/terminal": {"Horizon": 2.0, "Success_Rate": 1.0, "Return": -3}}
    plan = {"version": 1, "require": ["steps", "metrics.reward"]}
    assert assert_audit(rows, format="robomimic", plan=plan)["status"] == "pass"
    p = tmp_path / "rollouts.json"
    p.write_text(json.dumps(rows))
    cmd = [sys.executable, "-m", "roborundiff", "audit", str(p), "--format", "robomimic", "--json"]
    assert json.loads(subprocess.check_output(cmd))["episodes"] == 1
    for bad in (0.5, True, float("nan")):
        rows["training/terminal"]["Success_Rate"] = bad
        with pytest.raises(AssertionError, match="Success_Rate"):
            assert_audit(rows, format="robomimic")


def test_maniskill_sidecar_and_column_loss(tmp_path):
    h5py = pytest.importorskip("h5py")
    p = tmp_path / "run.h5"
    rows = [
        {"episode_id": i, "episode_seed": i, "success": True, "elapsed_steps": 1} for i in range(2)
    ]
    p.with_suffix(".json").write_text(json.dumps({"env_info": {"env_id": "arm"}, "episodes": rows}))
    assert assert_audit(p.with_suffix(".json"), format="maniskill")["episodes"] == 2
    with h5py.File(p, "w") as f:
        for i in range(2):
            f[f"traj_{i}/actions"] = [[0]]
            f[f"traj_{i}/success"] = [True]
        f["traj_0/rewards"] = [0.0]
    with pytest.raises(AssertionError, match="inconsistent_column.*arm/1"):
        assert_audit(p, format="maniskill")
    with h5py.File(p, "a") as f:
        f["traj_1/rewards"] = [1.0]
    assert (
        assert_audit(p, format="maniskill", plan={"version": 1, "require": ["reward"]})["status"]
        == "pass"
    )
    with h5py.File(p, "a") as f:
        f["traj_1/success"][0] = False
    with pytest.raises(AssertionError, match="success"):
        assert_audit(p, format="maniskill")


def test_lerobot_plan(tmp_path):
    p = tmp_path / "eval.json"
    p.write_text('{"per_episode":[{"episode_ix":0,"seed":42,"success":true}]}')
    matrix = {"kind": "lerobot", "task": "push", "n_episodes": 1, "start_seed": 42}
    assert assert_audit(p, plan={"version": 1, "matrix": matrix})["status"] == "pass"


def test_deleting_every_reward_cannot_repair_a_mixed_column(tmp_path):
    h5py = pytest.importorskip("h5py")
    rows = [
        {"episode_id": i, "episode_seed": i, "success": False, "elapsed_steps": 1} for i in range(2)
    ]
    for name in ("parent", "current"):
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"env_info": {"env_id": "arm"}, "episodes": rows})
        )
        with h5py.File(tmp_path / f"{name}.h5", "w") as f:
            for i in (0, 1):
                f[f"traj_{i}/actions"] = [[0]]
            if name == "parent":
                f["traj_0/rewards"] = [0.0]
    report = assert_audit(
        tmp_path / "current.h5", format="maniskill", baseline=tmp_path / "parent.h5"
    )
    assert report["resolved"] == 0
