"""Compare a current run with reviewed, inert expectations keyed by case ID."""

import json
from dataclasses import asdict
from pathlib import Path

from .compare import Episode, _index
from .read import SNAPSHOT_KEYS, SNAPSHOT_SUFFIX, _canonical, read_run
from .report import _code

FIELDS = set(Episode.__dataclass_fields__) - {"case_id", "source", "notes"}


def _cases(run, model, task, meta):
    rows = _index(read_run(run, model, task=task, meta=meta), "replay")
    if not rows:
        raise ValueError("no episodes to replay")
    return rows


def _facts(row):
    return {k: v for k, v in asdict(row).items() if k in FIELDS}


def _path(run, snapshot):
    if snapshot is not None:
        return Path(snapshot)
    path = Path(run)
    if path.name in ("", ".."):
        path = path.resolve()
    return path.with_name(path.name + SNAPSHOT_SUFFIX)


def record(run, snapshot=None, *, model=None, task=None, meta=None):
    rows = _cases(run, model, task, meta)
    target = _path(run, snapshot)
    data = {
        "version": 1,
        "model": model,
        "task": task,
        "needs_meta": meta is not None,
        "cases": {key: _facts(row) for key, row in rows.items()},
    }
    text = json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False)
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text + "\n")
    return f"Recorded {len(rows)} cases in {target}. Review before committing."


def _value(value):
    if value is None:
        return "missing"
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate snapshot key")
    return result


def _load(path, meta):
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if (
        not isinstance(data, dict)
        or data.keys() != SNAPSHOT_KEYS
        or type(data["version"]) is not int
        or data["version"] != 1
        or not isinstance(data["cases"], dict)
        or not data["cases"]
        or any(v is not None and not isinstance(v, str) for v in (data["model"], data["task"]))
    ):
        raise ValueError("invalid or unsupported replay snapshot")
    if data["needs_meta"] is not (meta is not None):
        raise ValueError("supply --meta only when the snapshot was recorded with --meta")
    for key, facts in data["cases"].items():
        if not isinstance(facts, dict) or set(facts) != FIELDS:
            raise ValueError(f"invalid snapshot fields for {key!r}")
        try:
            _canonical(dict(facts, case_id=key), str(path))
        except ValueError as error:
            raise ValueError(f"snapshot {key!r}: {error}") from error
        limit = facts["smoke_limit"]
        initial = facts["initial_state"]
        if (
            not isinstance(facts["conditions"], dict)
            or facts["receipt"] not in (None, "missing", "recovered")
            or (initial is not None and type(initial) not in (int, str))
            or (limit is not None and (type(limit) is not int or limit < 0))
        ):
            raise ValueError(f"invalid snapshot evidence for {key!r}")
    return data


def replay(run, snapshot=None, *, meta=None, markdown=False):
    saved = _load(_path(run, snapshot), meta)
    expected = saved["cases"]
    rows = _cases(run, saved["model"], saved["task"], meta)
    if rows.keys() != expected.keys():
        missing = [f"missing {k!r}" for k in sorted(expected.keys() - rows.keys())[:5]]
        extra = [f"unexpected {k!r}" for k in sorted(rows.keys() - expected.keys())[:5]]
        raise ValueError("Incomplete replay coverage. " + ", ".join(missing + extra))
    changes = []
    for key in sorted(expected):
        for field, actual in _facts(rows[key]).items():
            before = expected[key][field]
            if json.dumps(before, sort_keys=True) != json.dumps(actual, sort_keys=True):
                delta = f"{_value(before)} → {_value(actual)}"
                changes.append(
                    f"- {_code(key)} · {field} · {_code(delta)} · {_code(rows[key].source)}"
                )
    cases = "case" if len(rows) == 1 else "cases"
    noun = "change" if len(changes) == 1 else "changes"
    title = f"RoboRunDiff replay · {len(rows)} {cases} · {len(changes)} {noun}"
    lines = [("### " if markdown else "") + title, *changes[:20]]
    if len(changes) > 20:
        lines.append(f"… {len(changes) - 20} more changes")
    return bool(changes), "\n".join(lines)
