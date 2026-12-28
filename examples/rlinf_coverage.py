"""Check the recorded RLinf schedule replay independently with Python 3.11+."""

import argparse
import ast
import copy
import csv
import hashlib
import json
import logging
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

TRACE = Path(__file__).resolve().parents[1] / "docs" / "rlinf-trials.csv"
EXPECTED = {f"t{task}/i{trial}" for task in range(10) for trial in range(50)}
CONFIG = "libero_spatial_dreamzero_eval.yaml"
PINS = {
    "base.env.py": "6d2600034db377f327efa2b81e08c1dc6ac6cbf3012a59dcdb3b59b81cc5f43d",
    "fix.env.py": "d1fa5079d70569860c0b01dbed89d484fe2b7133fa2bee87bf8083bee72ba1df",
    "fix.utils.py": "1904525b3d890f542510b15403f610a4f7326eebd94eea56ab826de0f048f795",
    CONFIG: "121aab3547e86ac96a10234fdee7a60937551f1b6f2f970950cd837fa2ddc658",
}


def read_pinned(root):
    sources = {}
    for name, digest in PINS.items():
        data = (root / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"checksum mismatch for {name}")
        sources[name] = data.decode()
    return sources


def methods(sources, ver, np):
    # Execute only reviewed upstream scheduling functions. Keep the method bodies intact.
    targets = {
        "_compute_total_num_group_envs",
        "update_reset_state_ids",
        "_init_task_and_trial_ids",
        "_get_ordered_reset_state_ids",
        "_get_task_and_trial_ids_from_reset_state_ids",
        "get_reset_state_ids_all",
        "_handle_auto_reset",
    }
    targets.add(
        "_build_interleaved_eval_reset_state_ids" if ver == "base" else "_handle_eval_auto_reset"
    )
    tree = ast.parse(sources[ver + ".env.py"])
    klass = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == "LiberoEnv")
    picked = [x for x in klass.body if isinstance(x, ast.FunctionDef) and x.name in targets]

    helpers = []
    if ver == "fix":
        utils = ast.parse(sources["fix.utils.py"])
        helpers = [
            x
            for x in utils.body
            if isinstance(x, ast.FunctionDef)
            and x.name
            in (
                "build_interleaved_eval_reset_state_ids",
                "distribute_reset_state_ids_round_robin",
                "record_completed_episode_task_stats",
            )
        ]

    logger = logging.getLogger("probe")
    logger.disabled = True
    ctx = {
        "np": np,
        "copy": copy,
        "torch": SimpleNamespace(Tensor=type(None)),
        "get_logger": lambda: logger,
    }
    # Both files are SHA-256 pinned and read once. No module-level imports or user code.
    code = compile(ast.Module(body=helpers + picked, type_ignores=[]), ver, "exec")
    exec(code, ctx)  # noqa: S102
    return type("Schedule", (), {key: ctx[key] for key in targets})


def schedule(sources, ver, ranks, bit):
    import numpy as np

    yaml = sources[CONFIG]

    def value(k):
        return ast.literal_eval(re.search(r"^    " + k + r": (\w+)", yaml, re.MULTILINE)[1])

    n, rem = divmod(value("total_num_envs"), ranks)
    rounds, left = divmod(value("max_steps_per_rollout_epoch"), value("max_episode_steps"))
    if rem or left or rounds != 4 or n * ranks != 128:
        raise ValueError("unexpected replay dimensions")

    schedule_type = methods(sources, ver, np)
    rows = []
    for rank in range(ranks):
        obj = schedule_type()
        obj.cfg = SimpleNamespace(is_eval=True)
        obj.task_suite = SimpleNamespace(
            get_num_tasks=lambda: 10, get_task_init_states=lambda task: range(50)
        )
        obj.seed_offset, obj.total_num_processes = rank, ranks
        obj.num_envs = obj.num_group = n
        obj.group_size = value("group_size")
        obj.use_fixed_reset_state_ids = value("use_fixed_reset_state_ids")
        obj.task_id_filter = obj.specific_reset_id = None
        obj.start_idx = 0
        obj.is_eval = True
        obj._compute_total_num_group_envs()
        obj.reset_state_ids_all = obj.get_reset_state_ids_all()
        if ver == "fix":
            pool = obj.reset_state_ids_all[rank]
            obj._eval_reset_pool = pool[pool >= 0].copy()
            obj._eval_seen_trials = set()
            obj._task_success_stats = {}
        obj.update_reset_state_ids()
        obj._init_task_and_trial_ids()

        def reset(env_idx, reset_state_ids, obj=obj):
            obj.task_ids[env_idx], obj.trial_ids[env_idx] = (
                obj._get_task_and_trial_ids_from_reset_state_ids(reset_state_ids)
            )
            return None, {}

        obj.reset = reset
        for wave in range(rounds):
            tasks, trials = obj.task_ids.copy(), obj.trial_ids.copy()
            # Simulate simultaneous completions, preserving the scheduler's identities.
            payload = {"episode": {"success_once": np.full(n, bit, dtype=bool)}}
            result = obj._handle_auto_reset(np.ones(n, dtype=bool), None, payload)
            mask = result[1]["_final_info"]
            if ver == "fix" and not np.array_equal(mask, result[2]):
                raise ValueError("inconsistent counting mask")
            for slot in range(n):
                key = f"t{tasks[slot]}/i{trials[slot]}" if mask[slot] else "-"
                rows.append((wave, rank, slot, key))
    return [entry[-1] for entry in sorted(rows)]


def verify_replay(sources, events):
    for ranks in (1, 2, 4, 8):
        for version, tag in (("before", "base"), ("after", "fix")):
            column = f"{version}_{ranks}"
            expected = [e[column] for e in events]
            for bit in (False, True):
                if schedule(sources, tag, ranks, bit) != expected:
                    raise ValueError(f"replay differs for {column} with success={bit}")
    print("Verified all eight traces with both constant outcomes.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sources",
        type=Path,
        help="replay pinned RLinf methods and compare every slot (requires NumPy)",
    )
    parser.add_argument(
        "--out", type=Path, help="export a plan and controlled trials to a new directory"
    )
    args = parser.parse_args()
    with TRACE.open(encoding="utf-8", newline="") as stream:
        events = list(csv.DictReader(stream))
    if [(e["wave"], e["slot"]) for e in events] != [
        (str(i // 128), str(i % 128)) for i in range(512)
    ]:
        raise ValueError("expected four ordered waves of 128 slots")
    if args.sources:
        try:
            sources = read_pinned(args.sources)
            verify_replay(sources, events)
        except (OSError, ValueError, ImportError) as error:
            parser.error(str(error))
    if args.out:
        try:
            args.out.mkdir()
        except FileExistsError:
            parser.error("choose a new directory for --out")
        (args.out / "plan.toml").write_text(
            "version = 1\ncases = " + json.dumps(sorted(EXPECTED)) + "\n", encoding="utf-8"
        )
    print("ranks version recorded unique repeats missing unexpected")
    for ranks in (1, 2, 4, 8):
        for version in ("before", "after"):
            column = f"{version}_{ranks}"
            counted = [e for e in events if e[column] != "-"]
            counts = Counter(e[column] for e in counted)
            repeats = counts.total() - len(counts)
            missing = EXPECTED - counts.keys()
            extra = counts.keys() - EXPECTED
            print(ranks, version, counts.total(), len(counts), repeats, len(missing), len(extra))
            if args.out:
                with (args.out / f"{column}.jsonl").open("x", encoding="utf-8") as stream:
                    for event in counted:
                        ref = f"controlled outcome, wave={event['wave']}, slot={event['slot']}"
                        row = {"case_id": event[column], "success": False, "source_ref": ref}
                        print(json.dumps(row), file=stream)


if __name__ == "__main__":
    main()
