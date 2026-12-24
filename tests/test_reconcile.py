import json
import subprocess
import sys

import pytest

np = pytest.importorskip("numpy")

PAIRED = """suite,episodes,baseline_success,world_model_success,delta_pp,both_success,baseline_only,world_model_only,both_failure,mcnemar_exact_p
arm,2,1,0,-50.0,0,1,0,1,1.0
aggregate,2,1,0,-50.0,0,1,0,1,1.0
"""
SUMMARY = """controller,suite,episodes,success_rate
baseline,arm,2,0.5
world_model,arm,2,0
"""


@pytest.fixture
def exp(tmp_path):
    for controller in ["baseline", "world_model"]:
        root = tmp_path / "transitions" / controller
        root.mkdir(parents=True)
        for i in (0, 1):
            np.savez(
                root / f"{i}.npz",
                controller=controller,
                suite="arm",
                task_id=1,
                episode_idx=i,
                seed=7,
                episode_success=controller == "baseline" and i == 0,
            )
    (tmp_path / "paired_counts.csv").write_text(PAIRED)
    (tmp_path / "sr_summary.csv").write_text(SUMMARY)
    return tmp_path


def check(exp, code):
    r = subprocess.run(
        [sys.executable, "-m", "roborundiff", "reconcile", exp, "--json"],
        check=False,
        text=True,
        capture_output=True,
    )
    assert (r.returncode, "Traceback" in r.stderr) == (code, False), r.stderr
    return json.loads(r.stdout)


def test_reversed_and_miscalculated(exp):
    from roborundiff import assert_audit, assert_reconcile

    plan = {
        "version": 1,
        "matrix": {
            "kind": "transitions",
            "suite": "arm",
            "task_ids": [1],
            "n_episodes_per_task": 2,
            "seed": 7,
        },
    }
    assert (
        assert_audit(exp / "transitions/baseline", format="transitions", plan=plan)["episodes"] == 2
    )
    assert assert_reconcile(exp, plan=plan)["paired"] == 2
    (exp / "paired_counts.csv").write_text(PAIRED.replace("-50.0", "50.0"))
    result = check(exp, 1)
    assert result["blocking"] == 2
    assert result["findings"][0]["expected"] == -50
    with pytest.raises(AssertionError, match="delta_pp"):
        assert_reconcile(exp)
    (exp / "paired_counts.csv").write_text(
        PAIRED.replace("arm,2", "arm,3").replace("0,1,0,1,1.0", "0,0,1,1,1.0")
    )
    (exp / "sr_summary.csv").write_text(SUMMARY.replace("0.5", "0.0"))
    assert {x["field"] for x in check(exp, 1)["findings"]} == {
        "baseline_only",
        "world_model_only",
        "episodes",
        "success_rate",
    }


def test_missing_pair_never_intersect_silently(exp):
    from roborundiff import assert_reconcile

    (exp / "transitions/baseline/0.npz").unlink()
    assert check(exp, 1)["findings"][0]["code"] == "missing_case"
    (exp / "transitions/world_model/0.npz").unlink()
    (exp / "paired_counts.csv").write_text(PAIRED.replace("2,1,0,-50.0,0,1", "1,0,0,0.0,0,0"))
    (exp / "sr_summary.csv").unlink()
    assert check(exp, 0)["paired"] == 1
    with pytest.raises(AssertionError, match="missing_case"):
        assert_reconcile(exp, plan={"version": 1, "cases": ['["arm",1,0,7]', '["arm",1,1,7]']})


def test_reject_ambiguous_inputs(exp):
    f = exp / "paired_counts.csv"
    for text in [
        PAIRED + PAIRED.splitlines(True)[1],
        PAIRED.replace("-50.0", "nan"),
        PAIRED.replace("both_success", "episodes"),
    ]:
        f.write_text(text)
        assert check(exp, 2)["status"] == "invalid"
    f.write_text(PAIRED)
    p = exp / "transitions/baseline/0.npz"
    with np.load(p) as z:
        data = dict(z)
    for change in (
        {"controller": "world_model"},
        {"episode_success": 1},
        {"seed": [7]},
        {"episode_idx": 1},
        {"suite": np.array({}, dtype=object)},
    ):
        np.savez(p, **(data | change))
        assert check(exp, 2)["status"] == "invalid"


def test_action_summary_and_multiple_suites(exp):
    import os
    from pathlib import Path

    for role in ("baseline", "world_model"):
        np.savez(
            exp / f"transitions/{role}/other.npz",
            controller=role,
            suite="other",
            task_id=1,
            episode_idx=0,
            seed=7,
            episode_success=True,
        )
    p = exp / "paired_counts.csv"
    p.write_text(
        PAIRED.replace(
            "aggregate,2,1,0,-50.0,0,1,0,1,1.0",
            "other,1,1,1,0,1,0,0,0,1.0\naggregate,3,2,1,-33.333333,1,1,0,1,1.0",
        )
    )
    (exp / "sr_summary.csv").write_text(SUMMARY + "baseline,other,1,1\nworld_model,other,1,1\n")
    assert check(exp, 0)["paired"] == 3
    p.write_text(p.read_text().replace("-33.333333", "33.333333"))
    action = Path(__file__).resolve().parents[1] / "action.py"
    env = os.environ | {
        "RRD_RUN": str(exp),
        "RRD_MODE": "reconcile",
        "GITHUB_OUTPUT": str(exp / "out"),
        "GITHUB_STEP_SUMMARY": str(exp / "summary"),
    }
    r = subprocess.run([sys.executable, "-I", action], check=False, cwd=exp, env=env)
    assert r.returncode == 1
    assert "delta_pp" in (exp / "summary").read_text()
    assert (exp / "out").read_text() == "exit-code=1\n"


def test_corrupt_compressed_record_is_invalid(exp):
    import zipfile

    p = exp / "transitions/baseline/0.npz"
    with np.load(p) as data:
        row = dict(data)
    np.savez_compressed(p, **row)
    with zipfile.ZipFile(p) as archive:
        info = archive.getinfo("controller.npy")
    data = bytearray(p.read_bytes())
    start = info.header_offset
    name_and_extra = int.from_bytes(data[start + 26 : start + 28], "little") + int.from_bytes(
        data[start + 28 : start + 30], "little"
    )
    data[start + 30 + name_and_extra] = 0xFF
    p.write_bytes(data)
    assert check(exp, 2)["status"] == "invalid"
