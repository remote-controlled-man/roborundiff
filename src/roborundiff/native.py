"""Translate evaluator evidence to portable rows. Never infer an ID from file order."""

import json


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


def lerobot(data, name, task, descriptions):
    if "per_task" not in data:
        if not task or not task.strip():
            raise ValueError(
                f"{name}: supply --task for both single-task LeRobot files after confirming the same task"
            )
        yield from _episodes(
            data, name + ":", (task,), _object(data.get("aggregated", {}), name + ":aggregated")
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
        for locator, row in _episodes(metrics, source + ".metrics.", scope, entry):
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


def _episodes(metrics, prefix, scope, summary):
    episodes = metrics.get("per_episode")
    if not isinstance(episodes, list) or not episodes:
        raise ValueError(f"{prefix}per_episode required with episode_ix, seed and success")
    outcomes = []
    seen = set()
    for i, item in enumerate(episodes):
        source = f"{prefix}per_episode[{i}]"
        ep = _object(item, source)
        ix = _integer(ep.get("episode_ix"), source + " episode_ix")
        if ix in seen or ix >= len(episodes):
            raise ValueError(f"{source}: duplicate or missing episode_ix")
        seen.add(ix)
        seed = _integer(ep.get("seed"), source + " seed")
        ok = ep.get("success")
        if type(ok) is not bool:
            raise ValueError(f"{source}: expected boolean success")
        outcomes.append(ok)
        yield source, {"case_id": _key("lerobot", *scope, ix, seed), "success": ok}
    if "successes" in metrics and (
        metrics["successes"] != outcomes or any(type(x) is not bool for x in metrics["successes"])
    ):
        raise ValueError(f"{prefix}successes disagrees with per_episode")
    _counts(summary, prefix, len(episodes), sum(outcomes))
