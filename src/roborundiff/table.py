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


_HEADER = object()


def _records(path, *, header_config=False):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix == ".jsonl":
            if header_config:
                raise ValueError("@ paths require a CSV header")
            for n, line in enumerate(stream, 1):
                if line.strip():
                    try:
                        yield f"{path.name}:{n}", json.loads(line, object_pairs_hook=_unique)
                    except ValueError as e:
                        raise ValueError(f"{path.name}:{n}: {e}") from e
        elif path.suffix == ".csv":
            config = None
            for offset, line in enumerate(stream):
                if header_config and line.startswith("#") and line[1:].lstrip().startswith("{"):
                    if config is not None:
                        raise ValueError(f"{path.name}: ambiguous JSON header")
                    try:
                        config = json.loads(line[1:], object_pairs_hook=_unique)
                    except ValueError as e:
                        raise ValueError(f"{path.name}:{offset + 1}: {e}") from e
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
                    data = dict(zip(header, row, strict=True))
                    if header_config:
                        data[_HEADER] = config
                    yield source, data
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


def column_value(row, name):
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


def read_table(run, *, header_config=False):
    for path in table_paths(run):
        seen = False
        for record in _records(path, header_config=header_config):
            seen = True
            yield record
        if not seen:
            raise ValueError(f"{path.name}: no rows")


def _identified(run, columns, protocol=None):
    groups = columns.get("group_by", [])
    ids = [name for name in columns["id"] if name not in groups]
    config = any(f.startswith("@") for f in protocol or ())
    for source, raw in read_table(run, header_config=config):
        try:
            group = [column_value(raw, name) for name in groups]
            if group:
                raw[SCOPE] = tuple(group)
            values = group + [column_value(raw, name) for name in ids]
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


def _condition(raw, field):
    header = field.startswith("@")
    if not header and field in raw:
        if "." in field and field.split(".", 1)[0] in raw:
            raise ValueError(f"ambiguous protocol field {field!r}")
        return raw[field]
    value = raw.get(_HEADER) if header else raw
    for name in field.removeprefix("@").split("."):
        if not name or not isinstance(value, dict) or name not in value:
            raise ValueError(f"missing protocol field {field!r}")
        value = value[name]
    return value


def table_rows(run, columns, protocol=None):
    for source, raw, key in _identified(run, columns, protocol):
        try:
            ok = _outcome(raw, columns.get("success", "success"))
            claim = raw.get("claim")
            row = {"case_id": key, "success": ok, "claim": None if claim == "" else claim}
            if protocol:
                row["conditions"] = {field: _condition(raw, field) for field in protocol}
            yield _canonical(row, source), raw
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"{source}: {e}") from e
