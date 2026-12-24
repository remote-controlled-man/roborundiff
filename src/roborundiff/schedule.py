"""Expand outcome-independent schedules without evaluating user expressions."""

import json
import math
import re
from itertools import product

from .native import _integer, _key, _object, _text

_LIMIT = 100_000


def _grid(*axes):
    if math.prod(map(len, axes)) > _LIMIT:
        raise ValueError(f"matrix exceeds {_LIMIT} cases")
    return product(*axes)


def _pattern(params):
    pattern = _text(params.pop("pattern", None), "pattern")
    token = re.compile(r"\{([a-zA-Z_]\w*)\}")
    literal = token.sub("", pattern)
    if (
        not params
        or set(token.findall(pattern)) != params.keys()
        or "{" in literal
        or "}" in literal
    ):
        raise ValueError("matrix axes must match simple {name} placeholders")
    for axis in params.values():
        if (
            not isinstance(axis, list)
            or not axis
            or any(type(x) is not int and not (isinstance(x, str) and x.strip()) for x in axis)
        ):
            raise ValueError("matrix axes need nonempty lists of strings or integers")
    for values in _grid(*params.values()):
        yield pattern.format_map(dict(zip(params, values, strict=True)))


def transition_id(suite, task, episode, seed):
    return json.dumps([suite, task, episode, seed], ensure_ascii=False, separators=(",", ":"))


def expand(matrix):
    params = _object(matrix, "matrix").copy()
    kind = params.pop("kind", "pattern")
    if kind == "pattern":
        return list(_pattern(params))

    def one(name, parse=_text):
        return parse(params.pop(name, None), name)

    def many(name, parse=_text):
        values = params.pop(name, None)
        if not isinstance(values, list) or not values:
            raise ValueError(f"expected matrix {name} list")
        return [parse(v, name) for v in values]

    def trials(name):
        count = one(name, _integer)
        if not 0 < count <= _LIMIT:
            raise ValueError(f"expected 1..{_LIMIT} {name}")
        return range(count)

    if kind == "lerobot":
        if "task" in params:
            scopes = [(one("task"),)]
        else:
            group = one("task_group")
            scopes = [(group, i) for i in many("task_ids", _integer)]
        start = one("start_seed", _integer)
        ids = [_key(kind, *scope, i, start + i) for scope, i in _grid(scopes, trials("n_episodes"))]
    elif kind == "robotuse":
        env, robot = one("environment"), one("robot_profile")
        ids = [
            _key(kind, env, robot, task, seed)
            for task, seed in _grid(many("tasks"), many("seeds", _integer))
        ]
    elif kind in ("openpi", "transitions"):
        suite, seed = one("suite"), one("seed", _integer)
        if kind == "openpi":
            ids = [
                _key(kind, suite, task, i, seed)
                for task, i in _grid(many("tasks"), trials("num_trials_per_task"))
            ]
        else:
            ids = [
                transition_id(suite, task, i, seed)
                for task, i in _grid(many("task_ids", _integer), trials("n_episodes_per_task"))
            ]
    else:
        raise ValueError(f"unknown matrix kind {kind!r}")
    if params:
        raise ValueError(f"unused matrix options: {list(params)}")
    return ids
