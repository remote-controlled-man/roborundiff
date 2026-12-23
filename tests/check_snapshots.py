"""Optional integration check against local copies of the pinned public data."""

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import TestCase


def check(root, output):
    manifest = Path(__file__).resolve().parents[1] / "docs/sources.tsv"
    test = TestCase()
    with manifest.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            file = root / row["path"]
            test.assertEqual(
                hashlib.sha256(file.read_bytes()).hexdigest(), row["sha256"], str(file)
            )

    def diff(name, left, right, *args):
        dest = output / name
        subprocess.run(
            [
                sys.executable,
                "-m",
                "roborundiff",
                "diff",
                root / left,
                root / right,
                *args,
                "--out",
                dest,
            ],
            check=True,
        )
        data = json.loads((dest / "report.json").read_text(encoding="utf-8"))
        test.assertEqual(data["only_baseline"] + data["only_candidate"], [])
        return data

    robot = diff(
        "robotwin",
        "robotwin",
        "robotwin",
        "--baseline-model",
        "Qwen3.8-Flash-Next",
        "--candidate-model",
        "AGP_Qwen3.6 (SFT)",
    )
    test.assertDictEqual(
        {
            k: robot["summary"][k]
            for k in (
                "matched",
                "same_conditions",
                "baseline_success",
                "candidate_success",
                "baseline_conflicts",
                "candidate_conflicts",
                "new_conflicts",
                "first_observed_conflicts",
                "baseline_claims",
                "candidate_claims",
                "both_claims",
                "claim_losses",
            )
        },
        {
            "matched": 300,
            "same_conditions": 115,
            "baseline_success": 144,
            "candidate_success": 187,
            "baseline_conflicts": 7,
            "candidate_conflicts": 6,
            "new_conflicts": 3,
            "first_observed_conflicts": 3,
            "baseline_claims": 47,
            "candidate_claims": 32,
            "both_claims": 9,
            "claim_losses": 38,
        },
    )
    test.assertEqual(
        robot["summary"]["claim_loss_reasons"],
        {"benchmark_success": 29, "step_limit": 2, "context_cap": 7, "unexplained": 0},
    )
    test.assertEqual(
        {
            json.loads(p["case_id"].split("/", 1)[1])[0]
            for p in robot["pairs"]
            if "missing_receipt" in p["flags"]
        },
        {"lift_pot-randomized-015", "stack_bowls_three-clean-015"},
    )
    test.assertEqual(
        {
            json.loads(p["case_id"].split("/", 1)[1])[0]
            for p in robot["pairs"]
            if "first_observed_conflict" in p["flags"]
        },
        {
            "open_microwave-randomized-016",
            "place_fan-randomized-016",
            "place_phone_stand-clean-016",
        },
    )
    same_failures = [
        p
        for p in robot["pairs"]
        if "new_conflict" in p["flags"]
        and not p["different_fields"]
        and p["baseline"]["end_reason"] == p["candidate"]["end_reason"]
    ]
    test.assertEqual(
        {json.loads(p["case_id"].split("/", 1)[1])[0] for p in same_failures},
        {"place_shoe-randomized-016", "place_dual_shoes-randomized-016"},
    )
    lib = diff("libero", "before", "after")["summary"]
    test.assertEqual(
        [
            lib[k]
            for k in ["matched", "regressions", "gains", "baseline_success", "candidate_success"]
        ],
        [900, 15, 8, 857, 850],
    )
    ink = diff("inkling", "run2", "run3", "--max-calls", "130")["summary"]
    test.assertEqual(
        [ink[k] for k in ["matched", "same_conditions", "baseline_success", "candidate_success"]],
        [2000, 1800, 1826, 1857],
    )
    test.assertEqual(ink["budget"], {"limit": 130, "baseline": 1826, "candidate": 1703})
    test.assertEqual(ink["same_budget"], {"baseline": 1679, "candidate": 1608})


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python tests/check_snapshots.py DATA_DIRECTORY")
    with tempfile.TemporaryDirectory() as folder:
        check(Path(sys.argv[1]), Path(folder))
    print("Verified 3,200 pairs against the frozen reference counts.")
