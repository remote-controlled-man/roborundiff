"""Translate evaluator evidence to portable rows. Never infer an ID from file order."""

import json
import math
from pathlib import Path

# Object keys keep reader annotations distinct from any user-provided JSON key.
SCOPE = object()
UNPAIRED = object()
RAW = object()


def _key(prefix, *parts):
    return prefix + "/" + json.dumps(parts, ensure_ascii=False, separators=(",", ":"))


def _integer(value, field):
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} must be a nonnegative integer")
    return value


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value


def _object(value, field):
    if isinstance(value, dict):
        return value
    raise ValueError(f"{field} must be an object")


def _counts(summary, source, total, wins):
    for k, n in (("n_episodes", total), ("n_success", wins)):
        if k in summary and (type(summary[k]) is not int or summary[k] != n):
            raise ValueError(f"{source}: {k} disagrees with per_episode")


class LeRobotChecks:
    """Record only fields checked in validated LeRobot files during an audit."""

    def __init__(self, run):
        self.sharded = isinstance(run, (str, Path)) and Path(run).is_dir()
        self.files = []
        self.checked = set()
        self.rates = {}
        self.unverified = []

    def __call__(self, path, info, metrics, task_name):
        self.files.append(path.name)
        prefix = (path.name,) if self.sharded else ()
        for key in ("n_episodes", "n_success", "pc_success"):
            if key in metrics:
                self.checked.add("metrics.json." + key)
        if "per_task" not in info:
            episodes = info.get("per_episode", [])
            self._summary(
                _key("lerobot", *prefix, task_name),
                path.name,
                "aggregated",
                info.get("aggregated", {}),
                sum(ep["success"] for ep in episodes),
                len(episodes),
            )
        else:
            groups = {}
            for index, task in enumerate(info["per_task"]):
                episodes = task["metrics"].get("per_episode", [])
                n = len(episodes)
                k = sum(ep["success"] for ep in episodes)
                groups.setdefault(task["task_group"], []).append((k, n))
                self._summary(
                    _key("lerobot", *prefix, task["task_group"], task["task_id"]),
                    f"{path.name}:per_task[{index}]",
                    "per_task[]",
                    task,
                    k,
                    n,
                )
            summaries = info.get("per_group")
            if isinstance(summaries, dict):
                for group, summary in summaries.items():
                    if isinstance(summary, dict):
                        self._aggregate(
                            _key("lerobot", *prefix, group),
                            path.name,
                            "per_group[]",
                            summary,
                            groups.get(group, []),
                        )
            self._aggregate(
                path.name if self.sharded else "",
                path.name,
                "overall",
                info.get("overall", {}),
                [pair for items in groups.values() for pair in items],
            )

    def _aggregate(self, case, source, name, summary, pairs):
        total = sum(n for _, n in pairs)
        declared = summary.get("n_episodes", total)
        if not all(n for _, n in pairs) or type(declared) is not int or declared != total:
            total = 0
        self._summary(case, source, name, summary, sum(k for k, _ in pairs), total)

    def _summary(self, case, source, name, summary, wins, total):
        for key in ("n_episodes", "n_success"):
            if key in summary and name != "per_group[]":
                self.checked.add(name + "." + key)
        if "pc_success" not in summary:
            return
        field = name + ".pc_success"
        if not total:
            self.unverified.append(f"{source} {field} {case}".strip())
            return
        self.checked.add(field)
        pc = summary["pc_success"]
        expected = 100 * wins / total
        if type(pc) not in (int, float) or not 0 <= pc <= 100:
            self.rates[case, field] = {
                "source": source,
                "code": "invalid_pc_success",
                "computed": expected,
            }
            return
        # JSON numeric values lose trailing zeroes. Accept either rounding direction at ties.
        places = next((i for i in range(10) if round(pc, i) == pc), 10)
        gap = abs(pc - expected)
        self.rates[case, field] = (
            None
            if gap <= 0.5 * 10**-places + 1e-12
            else {
                "source": source,
                "code": "pc_success_mismatch",
                "reported": pc,
                "computed": expected,
                "difference_pp": gap,
            }
        )


def lerobot(data, name, task, descriptions, *, audit=False):
    if "per_task" not in data:
        if not task or not task.strip():
            raise ValueError(
                f"{name}: supply --task for both single-task LeRobot files after confirming the same task"
            )
        yield from _episodes(
            data,
            name + ":",
            (task,),
            _object(data.get("aggregated", {}), name + ":aggregated"),
            audit=audit,
        )
        return
    if not isinstance(data["per_task"], list) or not data["per_task"]:
        raise ValueError(f"{name}: expected nonempty per_task")
    total = wins = 0
    seen = set()
    for i, item in enumerate(data["per_task"]):
        source = f"{name}:per_task[{i}]"
        entry = _object(item, source)
        scope = (
            _text(entry.get("task_group"), source + " task_group"),
            _integer(entry.get("task_id"), source + " task_id"),
        )
        if scope in seen:
            raise ValueError(f"{source}: duplicate task")
        seen.add(scope)
        metrics = _object(entry.get("metrics"), source + ".metrics")
        description = f"{scope[0]}_{scope[1]}"
        for locator, row in _episodes(metrics, source + ".metrics.", scope, entry, audit=audit):
            if description in descriptions:
                row["conditions"] = {
                    "instruction": _text(
                        descriptions[description], "task_descriptions.json " + description
                    )
                }
            yield locator, row
            total += 1
            wins += row["success"]
    _counts(_object(data.get("overall", {}), name + ":overall"), name, total, wins)


def _episodes(metrics, prefix, scope, summary, *, audit=False):
    if audit and "per_episode" not in metrics and "successes" in metrics:
        outcomes = metrics["successes"]
        if (
            not isinstance(outcomes, list)
            or not outcomes
            or any(type(x) is not bool for x in outcomes)
        ):
            raise ValueError(f"{prefix}invalid successes")
        _counts(summary, prefix, len(outcomes), sum(outcomes))
        group = _key("lerobot", *scope)
        for i, ok in enumerate(outcomes):
            yield (
                f"{prefix}successes[{i}]",
                {"case_id": group, "success": ok, SCOPE: group, UNPAIRED: "missing_per_episode"},
            )
        return
    episodes = metrics.get("per_episode")
    if not isinstance(episodes, list) or not episodes:
        raise ValueError(f"{prefix}per_episode required with episode_ix, seed and success")
    outcomes = []
    seen = set()
    for i, item in enumerate(episodes):
        source = f"{prefix}per_episode[{i}]"
        ep = _object(item, source)
        ix = _integer(ep.get("episode_ix", ep.get("episode_index")), source + " episode_ix")
        if "episode_index" in ep and _integer(ep["episode_index"], source + " episode_index") != ix:
            raise ValueError(f"{source}: episode_ix and episode_index disagree")
        if ix in seen or ix >= len(episodes):
            raise ValueError(f"{source}: duplicate or missing episode_ix")
        seen.add(ix)
        seed = ep.get("seed")
        unseeded = audit and "seed" in ep and seed is None
        if not unseeded:
            _integer(seed, source + " seed")
        ok = ep.get("success")
        if type(ok) is not bool:
            raise ValueError(f"{source}: expected boolean success")
        outcomes.append(ok)
        row = {"case_id": _key("lerobot", *scope, ix, seed), "success": ok}
        if audit:
            row[SCOPE] = _key("lerobot", *scope)
            row[RAW] = ep
            if unseeded:
                row[UNPAIRED] = "unseeded"
        yield source, row
    if "successes" in metrics and (
        metrics["successes"] != outcomes or any(type(x) is not bool for x in metrics["successes"])
    ):
        raise ValueError(f"{prefix}successes disagrees with per_episode")
    _counts(summary, prefix, len(episodes), sum(outcomes))


def lerobot_directory(info, path, task, *, audit=False, on_lerobot=None):
    metrics_path = path.with_name("metrics.json")
    desc_path = path.with_name("task_descriptions.json")
    metrics = (
        _object(json.loads(metrics_path.read_text(encoding="utf-8")), metrics_path.name)
        if metrics_path.exists()
        else {}
    )
    desc = (
        _object(json.loads(desc_path.read_text(encoding="utf-8")), desc_path.name)
        if desc_path.exists()
        else metrics.get("task_descriptions", {})
    )
    metadata = {
        k: metrics[k]
        for k in (
            "smoke",
            "max_episode_steps",
            "policy_revision",
            "sim_tag",
            "commit",
            "env",
            "policy",
            "task",
        )
        if metrics.get(k) is not None
    }
    if metrics_path.exists():
        cap = metrics.get("max_episode_steps")
        if (cap is not None and (type(cap) is not int or cap <= 0)) or metrics.get("smoke") is not (
            cap is not None
        ):
            raise ValueError("metrics.json: smoke and max_episode_steps disagree or are invalid")
        for k, v in metadata.items():
            if k not in ("smoke", "max_episode_steps"):
                _text(v, "metrics.json " + k)
        if (
            "task_descriptions" in metrics
            and _object(metrics["task_descriptions"], "metrics.json task_descriptions") != desc
        ):
            raise ValueError("metrics.json: inconsistent task descriptions")
        if "per_task" not in info and "task" in metadata:
            if task and task != metadata["task"]:
                raise ValueError("metrics.json: different task from --task")
            task = metadata["task"]
    total = wins = 0
    for source, row in lerobot(info, path.name, task, desc, audit=audit):
        total += 1
        wins += row["success"]
        row.setdefault("conditions", {}).update(metadata)
        yield source, row
    _counts(metrics, "metrics.json", total, wins)
    if "pc_success" in metrics:
        pc = metrics["pc_success"]
        if (
            type(pc) not in (int, float)
            or not 0 <= pc <= 100
            or not math.isclose(pc, 100 * wins / total, abs_tol=0.005)
        ):
            raise ValueError("metrics.json: pc_success disagrees with per_episode")
    if on_lerobot:
        on_lerobot(path, info, metrics, task)
