"""Experimental portable JSONL exporters for existing evaluation artifacts."""

import argparse
import json
import re
from pathlib import Path


def case_id(kind, *fields):
    return kind + "/" + json.dumps(fields, ensure_ascii=False, separators=(",", ":"))


def openpi(path, seed):
    """Read the default LIBERO client logger, including its split Task lines."""
    suite = task = episode = None
    counts = {}
    total = 0
    complete = False
    with path.open(encoding="utf-8") as log:
        for n, raw in enumerate(log, 1):
            ref = f"{path.name}:{n}"
            line = raw.rpartition("INFO:root:")[2].strip()
            if "Caught exception:" in line or "Traceback (most recent call last)" in line:
                raise ValueError(f"{ref}: evaluator exception")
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
                task = episode = None
            elif task is None and total and line == f"Total episodes: {total}":
                complete = True
            else:
                raise ValueError(f"{ref}: incomplete or out-of-order OpenPI evaluation")
    if not complete:
        raise ValueError(f"{path.name}: missing final Total episodes")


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
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        verdict = json.loads((folder / "verifier.json").read_text(encoding="utf-8"))
        if not isinstance(summary, dict) or not isinstance(verdict, dict):
            raise TypeError(f"{folder}: expected two JSON objects")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("openpi", "robotuse"))
    parser.add_argument("input", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, help="Actual OpenPI client seed (required for logs)")
    args = parser.parse_args()
    try:
        if args.kind == "openpi":
            if args.seed is None or args.seed < 0:
                parser.error("OpenPI requires --seed from the client configuration")
            rows = list(openpi(args.input, args.seed))
        else:
            if args.seed is not None:
                parser.error("RobotUse already records its seed")
            rows = list(robotuse(args.input))
        if not rows or len({r["case_id"] for r in rows}) != len(rows):
            raise ValueError("empty run or duplicate case IDs")
        with args.out.open("x", encoding="utf-8") as stream:
            for row in rows:
                print(json.dumps(row, ensure_ascii=False), file=stream)
    except (TypeError, ValueError, OSError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
