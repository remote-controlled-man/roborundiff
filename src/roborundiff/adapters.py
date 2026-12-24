"""Explicit, offline adapters for evaluator-native output."""

import json
import math
import re
import sys
from numbers import Real
from pathlib import Path

from .native import _integer, _object, _text
from .native import _key as case_id

COLUMNS = object()
FORMATS = ("openpi", "robotuse", "maniskill", "robomimic", "transitions")


def openpi(path, seed):
    """Read the default LIBERO client logger, including its split Task lines."""
    suite = task = episode = None
    counts = {}
    wins = total = 0
    rate = None
    complete = False
    with path.open(encoding="utf-8") as log:
        for n, raw in enumerate(log, 1):
            ref = f"{path.name}:{n}"
            line = raw.rpartition("INFO:root:")[2].strip()
            if "Caught exception:" in line or "Traceback (most recent call last)" in line:
                raise ValueError(f"{ref}: evaluator exception")
            if line.startswith("Total success rate:"):
                if rate is not None:
                    raise ValueError(f"{ref}: repeated success rate")
                rate = float(line.split(":", 1)[1])
                continue
            if not line.startswith(
                ("Task suite:", "Task:", "Starting episode ", "Success:", "Total episodes:")
            ):
                continue
            if complete:
                raise ValueError(f"{ref}: more than one run")
            if line.startswith("Task suite: ") and suite is None:
                suite = line[12:].strip()
            elif line.startswith("Task: ") and suite and task is None:
                task = line[6:].strip()
            elif (
                task
                and episode is None
                and (match := re.fullmatch(r"Starting episode (\d+)\.\.\.", line))
            ):
                episode = int(match[1]) - 1
                if episode != counts.get(task, 0):
                    raise ValueError(f"{ref}: missing or repeated episode for task")
            elif episode is not None and line in ("Success: True", "Success: False"):
                yield {
                    "case_id": case_id("openpi", suite, task, episode, seed),
                    "success": line == "Success: True",
                    "source_ref": ref,
                }
                counts[task] = episode + 1
                total += 1
                wins += line == "Success: True"
                task = episode = None
            elif task is None and total and line == f"Total episodes: {total}":
                complete = True
            else:
                raise ValueError(f"{ref}: incomplete or out-of-order OpenPI evaluation")
    if not complete:
        raise ValueError(f"{path.name}: missing final Total episodes")
    if rate is not None and not math.isclose(rate, wins / total, abs_tol=1e-6):
        raise ValueError(f"{path.name}: Total success rate disagrees with episodes")


def robotuse(path):
    def run_dir(d):
        return d / "episode" if (d / "episode").is_dir() else d

    one = run_dir(path)
    runs = (
        [one]
        if (one / "summary.json").is_file()
        else [run_dir(d) for d in sorted(path.iterdir()) if d.is_dir()]
    )
    for folder in runs:
        summary = _json(folder / "summary.json")
        verdict = _json(folder / "verifier.json")
        if (
            verdict.get("evaluated") is not True
            or type(verdict.get("task_success")) is not bool
            or summary.get("verifier_evaluated") is not True
            or summary.get("task_success") is not verdict["task_success"]
            or verdict.get("error")
            or summary.get("verifier_error")
            or summary.get("error")
        ):
            raise ValueError(f"{folder}: missing, errored or inconsistent verifier evidence")
        if any(
            summary.get(k, False) is not False
            for k in ("plan_only", "first_grasp_only", "fresh_attempt_required")
        ):
            raise ValueError(f"{folder}: expected a full task attempt")
        if type(summary.get("seed")) is not int or any(
            not isinstance(summary.get(k), str) or not summary[k].strip()
            for k in ("environment", "robot_profile", "task")
        ):
            raise ValueError(f"{folder}: invalid scenario identity")
        result = summary.get("orchestrator_result")
        if result is not None and not isinstance(result, dict):
            raise ValueError(f"{folder}: invalid orchestrator result")
        status = (result or {}).get("status")
        claims = {"completed": "success", "failed": "failure", "unknown": "unknown"}
        if status is not None and (not isinstance(status, str) or status not in claims):
            raise ValueError(f"{folder}: unsupported finish status")
        conditions = {
            k: summary[k]
            for k in ("motion_speed_scale", "task_runner", "multiview", "model", "provider")
            if summary.get(k) is not None
        }
        manipulation = summary.get("manipulation")
        if manipulation is not None:
            if not isinstance(manipulation, dict):
                raise ValueError(f"{folder}: invalid manipulation")
            book = manipulation.get("playbook")
            if book is not None:
                if not isinstance(book, dict):
                    raise ValueError(f"{folder}: invalid playbook")
                for key in ("sha256", "version"):
                    if book.get(key) is not None:
                        conditions["playbook_" + key] = book[key]
        if any(not isinstance(v, (str, int, float)) for v in conditions.values()):
            raise ValueError(f"{folder}: invalid evaluation conditions")
        yield {
            "case_id": case_id(
                "robotuse",
                summary["environment"],
                summary["robot_profile"],
                summary["task"],
                summary["seed"],
            ),
            "success": verdict["task_success"],
            "claim": claims.get(status),
            "end_reason": summary.get("orchestrator_status"),
            "conditions": conditions,
            "source_ref": (folder / "verifier.json").relative_to(path).as_posix()
            + " + summary.json",
        }


def _json(path):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError(f"{path.name}: duplicate JSON key")
        return data

    return _object(
        json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique), path.name
    )


def _rollouts(rows):
    for key, value in rows.items():
        stats = _object(value, key)
        row = {"case_id": _text(key, "rollout ID")}
        for field in ("Success_Rate", "Horizon", "Return"):
            if field not in stats and field != "Success_Rate":
                continue
            n = stats.get(field)
            if (
                isinstance(n, bool)
                or not isinstance(n, Real)
                or abs(n) > sys.float_info.max
                or not math.isfinite(n)
            ):
                raise ValueError(f"{key}: invalid {field}")
            if field == "Success_Rate":
                if n not in (0, 1):
                    raise ValueError(f"{key}: expected per-rollout Success_Rate")
                row["success"] = bool(n)
            elif field == "Horizon":
                if int(n) != n or n < 0:
                    raise ValueError(f"{key}: invalid Horizon")
                row["steps"] = int(n)
            else:
                row["metrics"] = {"reward": float(n)}
        yield row


def _trajectories(path):
    data = _json(path.with_suffix(".json"))
    env = _text(_object(data.get("env_info"), "env_info").get("env_id"), "env_id")
    episodes = data.get("episodes")
    if not episodes or not isinstance(episodes, list):
        raise ValueError("expected episodes list")
    rows = {}
    for item in episodes:
        ep = _object(item, "episode")
        name = "traj_" + str(_integer(ep.get("episode_id"), "episode_id"))
        if name in rows:
            raise ValueError(f"duplicate {name}")
        seed = _integer(ep.get("episode_seed"), "episode_seed")
        rows[name] = {
            "case_id": f"{env}/{seed}",
            "success": ep.get("success"),
            "steps": _integer(ep.get("elapsed_steps"), "elapsed_steps"),
            "source_ref": name,
        }
        if "fail" in ep:
            if type(ep["fail"]) is not bool:
                raise ValueError(f"{name}: expected boolean fail")
            rows[name]["fail"] = ep["fail"]
    if path.suffix == ".json":
        return rows.values()
    if path.suffix != ".h5":
        raise ValueError("expected ManiSkill .h5 or .json")
    try:
        import h5py
    except ImportError as exc:
        raise ValueError("install roborundiff[maniskill] to read .h5") from exc

    def local(group, name, kind):
        if name not in group or not isinstance(group.get(name, getlink=True), h5py.HardLink):
            raise ValueError(f"missing or linked {name}")
        item = group[name]
        if item is None or not isinstance(item, kind):
            raise ValueError(f"unexpected type for {name}")
        return item

    columns = ("success", "fail", "rewards")
    with h5py.File(path, "r") as f:
        if set(f) != rows.keys():
            raise ValueError("trajectory groups disagree with metadata")
        groups = {name: local(f, name, h5py.Group) for name in rows}
        present = {k for k in columns if any(k in g for g in groups.values())}
        for name, row in rows.items():
            g = groups[name]
            row[COLUMNS] = (present, present.difference(g.keys()))
            for key in ("actions", *columns):
                if key not in g and key != "actions":
                    continue
                ds = local(g, key, h5py.Dataset)
                if ds.is_virtual or ds.external or not ds.shape or ds.shape[0] != row["steps"]:
                    raise ValueError(f"{name}: invalid {key} dataset or length")
                if key == "actions":
                    continue
                if (
                    not row["steps"]
                    or ds.shape[1:] not in ((), (1,))
                    or ds.dtype.kind not in ("fiu" if key == "rewards" else "b")
                ):
                    raise ValueError(f"{name}: invalid {key} data")
                value = ds[-1].item()
                if key == "rewards":
                    if not math.isfinite(value):
                        raise ValueError(f"{name}: invalid reward")
                    row["reward"] = value
                elif key in row and row[key] is not value:
                    raise ValueError(f"{name}: {key} disagrees with metadata")
    return rows.values()


def adapted(run, format, seed):
    if format == "robomimic":
        return _rollouts(run if isinstance(run, dict) else _json(Path(run)))
    path = Path(run)
    if format == "robotuse":
        return robotuse(path)
    if format == "openpi":
        return openpi(path, _integer(seed, "--seed"))
    if format == "maniskill":
        try:
            return _trajectories(path)
        except (RuntimeError, KeyError) as exc:
            raise ValueError(f"invalid trajectory: {exc}") from exc
    if format == "transitions":
        from .transitions import transitions

        return transitions(path)
    raise ValueError(f"unknown format {format!r}")
