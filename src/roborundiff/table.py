"""Explicit row identity and verdicts for flat evaluator outputs."""

import csv
import json
from itertools import chain
from pathlib import Path

from .native import SCOPE
from .read import _canonical


def _unique(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate JSON key")
    return row


def _records(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix == ".jsonl":
            for n, line in enumerate(stream, 1):
                if line.strip():
                    try:
                        yield f"{path.name}:{n}", json.loads(line, object_pairs_hook=_unique)
                    except ValueError as e:
                        raise ValueError(f"{path.name}:{n}: {e}") from e
        elif path.suffix == ".csv":
            for offset, line in enumerate(stream):
                if line.strip() and not line.startswith("#"):
                    break
            else:
                return
            reader = csv.reader(chain([line], stream), strict=True)
            try:
                header = next(reader)
                if len(set(header)) != len(header) or any(not col.strip() for col in header):
                    raise ValueError("blank or duplicate CSV column")
                for row in reader:
                    if not row:
                        continue
                    source = f"{path.name}:{offset + reader.line_num}"
                    yield source, dict(zip(header, row, strict=True))
            except (csv.Error, ValueError) as e:
                raise ValueError(f"{path.name}:{offset + reader.line_num}: {e}") from e
        else:
            raise ValueError("column mapping requires CSV or JSONL")


def _verdict(value):
    match str(value).lower():
        case "true" | "1":
            return True
        case "false" | "0":
            return False
        case _:
            raise ValueError("expected true/false or 1/0")


def _value(row, name):
    value = row[name]
    if type(value) not in (str, int) or not str(value).strip():
        raise ValueError(f"expected a nonempty string or integer in {name}")
    return str(value)


def _outcome(row, name):
    for flag in ("evaluated", "valid", "aborted", "skipped", "timeout", "timed_out"):
        if flag in row and _verdict(row[flag]) != (flag in ("evaluated", "valid")):
            raise ValueError(f"unscored episode ({flag}={row[flag]})")
    incomplete = {
        "skipped",
        "timeout",
        "timed_out",
        "invalid",
        "aborted",
        "error",
        "pending",
        "unscored",
        "cancelled",
        "canceled",
        "incomplete",
    }
    for field in ("status", "end_reason"):
        if str(row.get(field, "")).strip().lower() in incomplete:
            raise ValueError(f"unscored episode ({field}={row[field]})")
    return _verdict(row[name])


def table_paths(run):
    root = Path(run)
    files = (
        sorted(p for p in root.iterdir() if p.suffix in (".csv", ".jsonl"))
        if root.is_dir()
        else [root]
    )
    if not files:
        raise ValueError("no CSV or JSONL files")
    return files


def _read_table(run):
    for path in table_paths(run):
        seen = False
        for record in _records(path):
            seen = True
            yield record
        if not seen:
            raise ValueError(f"{path.name}: no rows")


def _identified(run, columns):
    groups = columns.get("group_by", [])
    ids = [name for name in columns["id"] if name not in groups]
    for source, raw in _read_table(run):
        try:
            group = [_value(raw, name) for name in groups]
            if group:
                raw[SCOPE] = tuple(group)
            values = group + [_value(raw, name) for name in ids]
            key = values[0] if len(values) == 1 else json.dumps(values, separators=(",", ":"))
            yield source, raw, key
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"{source}: {e}") from e


def table_ids(path, columns):
    """Keep the supplied combinations. An identity list has no outcome contract."""
    seen = {}
    for source, _, key in _identified(path, columns):
        if key in seen:
            raise ValueError(f"duplicate plan case {key!r} at {seen[key]} and {source}")
        seen[key] = source
    return list(seen)


def table_rows(run, columns):
    for source, raw, key in _identified(run, columns):
        try:
            ok = _outcome(raw, columns.get("success", "success"))
            claim = raw.get("claim")
            row = {"case_id": key, "success": ok, "claim": None if claim == "" else claim}
            yield _canonical(row, source), raw
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"{source}: {e}") from e
