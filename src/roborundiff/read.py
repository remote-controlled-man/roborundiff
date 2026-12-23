"""Local file readers. Each row crosses the same validation path."""

import json
import math
from pathlib import Path

from .compare import Episode


def _json_rows(path):
    with path.open(encoding="utf-8") as stream:
        if path.suffix == ".jsonl":
            for n, line in enumerate(stream, 1):
                if line.strip():
                    try:
                        yield f"{path.name}:{n}", json.loads(line)
                    except json.JSONDecodeError as e:
                        raise ValueError(f"{path.name}:{n}: {e.msg}") from e
        else:
            data = json.load(stream)
            if not isinstance(data, list):
                raise ValueError(f"{path.name}: expected a JSON array")
            for i, row in enumerate(data):
                yield f"{path.name}[{i}]", row


def _canonical(row, source, notes=()):
    case = row["case_id"]
    if not isinstance(case, str) or not case.strip():
        raise ValueError("expected nonempty case_id")
    if type(row["success"]) is not bool:
        raise ValueError("success must be boolean")
    if row.get("claim") not in (None, "success", "failure", "unknown"):
        raise ValueError("invalid claim")
    if row.get("end_reason") is not None and not isinstance(row["end_reason"], str):
        raise ValueError("invalid end_reason")
    for name in ("steps", "model_calls"):
        if row.get(name) is not None and (type(row[name]) is not int or row[name] < 0):
            raise ValueError(f"invalid {name}")
    conditions = {} if row.get("conditions") is None else row["conditions"]
    if not isinstance(conditions, dict) or any(
        not isinstance(v, (str, int, float)) or (isinstance(v, float) and not math.isfinite(v))
        for v in conditions.values()
    ):
        raise ValueError("expected scalar conditions")
    return Episode(
        case,
        row["success"],
        source,
        row.get("claim"),
        row.get("end_reason"),
        row.get("steps"),
        row.get("model_calls"),
        conditions,
        notes,
    )


def _identity(row, fields):
    values = [row[k] for k in fields.split()]
    if any(type(v) not in (int, str) or (isinstance(v, str) and not v.strip()) for v in values):
        raise ValueError("missing or invalid episode identity")
    return json.dumps(values, ensure_ascii=False, separators=(",", ":"))


def _episode(row, source, metadata):
    if "case_id" in row:
        return _canonical(row, source)
    notes = ()
    if "last_event" in row:
        key = "robotwin/" + _identity(row, "episode task task_config init_index seed")
        conditions = {
            k: row[k]
            for k in (
                "step_limit",
                "protocol",
                "instruction",
                "task_note",
                "context_cap",
                "image_cap",
            )
        }
    elif "init_state" in row:
        key = "libero/" + _identity(row, "policy suite task_id init_state seed")
        conditions = {k: row[k] for k in ("env_mode", "reseeded")}
    elif "trial" in row:
        key = "inkling/" + _identity(row, "suite task_id trial")
        conditions = {"instruction": row["instruction"], **metadata}
        if (row["suite"], row["task_id"]) in {
            ("libero_10", 3),
            ("libero_10", 8),
            ("libero_10", 9),
            ("libero_spatial", 4),
        }:
            notes = ("Fixture placement can depend on simulator reset history.",)
    else:
        raise ValueError("expected case_id or recognized native schema")
    return _canonical(dict(row, case_id=key, conditions=conditions), source, notes)


def read_run(path, model=None):
    path = Path(path)
    files = (
        sorted(f for f in path.iterdir() if f.suffix in {".json", ".jsonl", ".parquet"})
        if path.is_dir()
        else [path]
    )
    metadata = {}
    if path.is_dir() and path / "episodes.jsonl" in files and path / "summary.json" in files:
        files.remove(path / "summary.json")
        info = json.loads((path / "summary.json").read_text(encoding="utf-8"))
        if not isinstance(info, dict) or "checkpoint" not in info:
            raise ValueError("summary.json: missing checkpoint")
        metadata["checkpoint"] = info["checkpoint"]
    if not files:
        raise ValueError(f"no input files at {path}")
    for file in files:
        if file.suffix == ".parquet":
            from .parquet import parquet_rows

            rows = parquet_rows(file, model)
        elif model:
            raise ValueError("model filters require RoboTwin Parquet files")
        elif file.suffix in {".json", ".jsonl"}:
            rows = _json_rows(file)
        else:
            raise ValueError(f"unsupported file: {file}")
        for source, row in rows:
            try:
                if not isinstance(row, dict):
                    raise TypeError("expected object")
                yield _episode(row, source, metadata)
            except (KeyError, ValueError, TypeError) as e:
                raise ValueError(f"{source}: {e}") from e
