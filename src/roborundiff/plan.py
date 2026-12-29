"""Reviewed evaluation plans hold identities and evidence rules, never outcomes."""

import json
import tomllib
import zipfile
from pathlib import Path

from .compare import _index
from .replay import _cases
from .schedule import expand
from .table import table_ids, table_rows


def _names(values, label):
    if (
        not isinstance(values, list)
        or not values
        or any(not isinstance(x, str) or not x.strip() for x in values)
        or len(set(values)) != len(values)
    ):
        raise ValueError(f"plan {label} must be a nonempty list of unique names")
    return values


def is_id_table(path):
    return isinstance(path, (str, Path)) and Path(path).suffix in (".csv", ".jsonl")


def load_plan(path, *, columns=None):
    if path is None:
        return {}
    if is_id_table(path):
        if not Path(path).is_file():
            raise ValueError("expected a CSV or JSONL plan file")
        if not columns:
            raise ValueError("an identity table requires --id")
        validate_input(columns)
        return {"version": 1, "cases": table_ids(path, columns)}
    if isinstance(path, dict):
        plan = path.copy()
    else:
        with Path(path).open("rb") as stream:
            plan = tomllib.load(stream)
    if "matrix" in plan:
        if "cases" in plan:
            raise ValueError("choose cases or matrix")
        matrix = plan.pop("matrix")
        plan["cases"] = expand(matrix)
        if (
            matrix.get("kind") == "lerobot"
            and "task" in matrix
            and plan.setdefault("task", matrix["task"]) != matrix["task"]
        ):
            raise ValueError("task differs from matrix")
    if type(plan.get("version")) is not int or plan["version"] != 1:
        raise ValueError("expected plan version = 1")
    checks = {"cases", "require", "files", "directories", "npz", "input"}
    unknown = plan.keys() - checks - {"version", "model", "task"}
    if unknown:
        raise ValueError(f"unknown plan keys: {sorted(unknown)}")
    for name in ("task", "model"):
        if name in plan and (not isinstance(plan[name], str) or not plan[name].strip()):
            raise ValueError(f"invalid plan {name}")
    if "cases" in plan:
        _names(plan["cases"], "cases")
    if "input" in plan:
        validate_input(plan["input"])
        if "model" in plan or "task" in plan:
            raise ValueError("input cannot be combined with model or task")
    if "require" in plan:
        for field in _names(plan["require"], "require"):
            if any(not part.strip() for part in field.split(".")):
                raise ValueError(f"invalid evidence field {field!r}")
    if "files" in plan:
        for name in _names(plan["files"], "files"):
            _validate_path(name)
    for kind in ("directories", "npz"):
        if kind not in plan:
            continue
        if not isinstance(plan[kind], dict) or not plan[kind]:
            raise ValueError(f"expected a nonempty {kind} table")
        for folder, names in plan[kind].items():
            _validate_path(folder)
            for name in _names(names, kind):
                _validate_path(name)
                if "/" in name:
                    raise ValueError(f"expected a single name in {kind}")
    if not plan.keys() & checks:
        raise ValueError("empty plan")
    return plan


def identity_columns(columns):
    return list(dict.fromkeys(columns.get("group_by", []) + columns["id"]))


def validate_input(columns):
    if not isinstance(columns, dict) or columns.keys() - {"id", "success", "group_by"}:
        raise ValueError("invalid input mapping")
    ids = _names(columns.get("id"), "input.id")
    if "group_by" in columns:
        groups = _names(columns["group_by"], "input.group_by")
        ids = groups + ids
    outcome = columns.get("success", "success")
    if not isinstance(outcome, str) or not outcome.strip() or outcome in ids:
        raise ValueError("expected a separate success column")


def _string(value):
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def write_plan(
    run, out, *, task=None, model=None, meta=None, config=None, columns=None, from_ids=None
):
    if columns and any(x is not None for x in (task, model, meta, config)):
        raise ValueError("input columns cannot be combined with config or selectors")
    description = ""
    if from_ids is not None:
        if not columns or run is not None or config is not None:
            raise ValueError("--from-ids requires --id and a separate identity list")
        validate_input(columns)
        rules = {"input": columns}
        cases = table_ids(from_ids, columns)
        names = identity_columns(columns)
        description = f" from {from_ids} by row ({', '.join(names)})"
    elif config is not None:
        if any(x is not None for x in (run, task, model, meta)):
            raise ValueError("--config cannot be combined with a run or selectors")
        rules = load_plan(config)
        if "cases" not in rules:
            raise ValueError("expected matrix or cases in config")
        cases = rules["cases"]
        task, model = rules.get("task"), rules.get("model")
    elif columns:
        validate_input(columns)
        rules = {"input": columns}
        cases = _index((ep for ep, _ in table_rows(run, columns)), "plan")
    else:
        rules = {}
        cases = _cases(run, model, task, meta)
    lines = ["version = 1"]
    for key, value in (("task", task), ("model", model)):
        if value is not None:
            if not value.strip():
                raise ValueError(f"empty {key} selector")
            lines.append(f"{key} = {_string(value)}")
    lines.append("cases = [")
    lines.extend(f"  {_string(key)}," for key in sorted(cases))
    lines.append("]")
    for key in ("require", "files"):
        if key in rules:
            lines.append(f"{key} = {_string(rules[key])}")
    for key in ("directories", "npz", "input"):
        if key in rules:
            lines.append(f"[{key}]")
            for name, values in rules[key].items():
                lines.append(f"{_string(name)} = {_string(values)}")
    with Path(out).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")
    return f"Planned {len(cases)} cases{description} in {out}. Review IDs before committing."


def _validate_path(name):
    if (
        "\\" in name
        or ":" in name
        or "\x00" in name
        or any(part in {"", ".", ".."} for part in name.split("/"))
    ):
        raise ValueError(f"unsafe artifact path: {name!r}")


def _local(root, relative):
    for part in relative.split("/"):
        root = root / part
        if root.is_symlink():
            raise ValueError(f"artifact is a symlink: {relative!r}")
    return root


def artifact_issues(run, rules):
    root = Path(run)
    if not root.is_dir():
        root = root.parent
    for name in rules.get("files", []):
        path = _local(root, name)
        if not path.is_file() or not path.stat().st_size:
            yield "missing_file", name, ""
    for folder, names in rules.get("directories", {}).items():
        path = _local(root, folder)
        observed = set()
        if path.is_dir():
            for child in path.iterdir():
                if _local(path, child.name).is_dir():
                    observed.add(child.name)
        for name in set(names) - observed:
            yield "missing_directory", folder, name
        for name in observed - set(names):
            yield "unexpected_directory", folder, name
    for folder, names in rules.get("npz", {}).items():
        path = _local(root, folder)
        archives = [p for p in path.iterdir() if p.suffix == ".npz"] if path.is_dir() else []
        if not archives:
            yield "missing_npz", folder, ""
        for archive in archives:
            relative = f"{folder}/{archive.name}"
            try:
                with zipfile.ZipFile(_local(path, archive.name)) as z:
                    members = z.namelist()
                    if len(set(members)) != len(members):
                        raise ValueError(f"duplicate NPZ member in {relative}")
                    for name in names:
                        if name + ".npy" not in members or not z.getinfo(name + ".npy").file_size:
                            yield "missing_array", relative, name
            except zipfile.BadZipFile as error:
                raise ValueError(f"invalid NPZ archive: {relative}") from error
