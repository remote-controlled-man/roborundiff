"""Check paired ablation reports against role-labelled episode evidence."""

import csv
import math
from collections import Counter, defaultdict
from pathlib import Path

from .plan import _local, load_plan
from .report import _code
from .transitions import ROLES, transitions


def _counts(outcomes):
    n = sum(outcomes.values())
    both = outcomes[True, True]
    a, b = outcomes[True, False], outcomes[False, True]
    return {
        "episodes": n,
        "baseline_success": both + a,
        "world_model_success": both + b,
        "both_success": both,
        "baseline_only": a,
        "world_model_only": b,
        "both_failure": outcomes[False, False],
        "delta_pp": 100 * (b - a) / n,
    }


def _read(path, keys, fields):
    data = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        names = rows.fieldnames or []
        if len(names) != len(set(names)) or not (set(keys) | fields) <= set(names):
            raise ValueError(f"{path.name}: missing or duplicate columns")
        for row in rows:
            if None in row or None in row.values():
                raise ValueError(f"{path.name}: malformed row")
            key = tuple(row[k] for k in keys)
            if key in data or any(not k.strip() for k in key):
                raise ValueError(f"{path.name}: duplicate or empty key {key}")
            values = {}
            for k in fields:
                if k in ("delta_pp", "success_rate"):
                    value = float(row[k])
                    if not math.isfinite(value):
                        raise ValueError(f"{path.name}: nonfinite {k}")
                else:
                    value = int(row[k])
                values[k] = value
            data[key] = values
    if not data:
        raise ValueError(f"{path.name}: no results")
    return data


def reconcile(run, *, plan=None):
    root = Path(run)
    rules = load_plan(plan)
    if rules.keys() - {"version", "cases"}:
        raise ValueError("reconcile accepts only case IDs or a matrix")
    roles = {}
    for role in ROLES:
        path = _local(root, "transitions/" + role)
        roles[role] = {row["case_id"]: row for row in transitions(path)}
    a, b = roles["baseline"], roles["world_model"]
    expected = set(rules.get("cases", a.keys() | b.keys()))
    findings = []

    def add(code, source, key, field="", want=None, got=None):
        findings.append(
            {
                "code": code,
                "source": source,
                "case_id": key,
                "field": field,
                "expected": want,
                "observed": got,
            }
        )

    for role, rows in roles.items():
        for key in sorted(expected - rows.keys()):
            add("missing_case", role, key)
        for key in sorted(rows.keys() - expected):
            add("unexpected_case", role, key)

    def compare(name, keys, table):
        try:
            data = _read(_local(root, name), keys, set(next(iter(table.values()))))
        except csv.Error as e:
            raise ValueError(f"{name}: {e}") from e
        for key in sorted(table.keys() | data.keys()):
            label = "/".join(key)
            if key not in data:
                add("missing_row", name, label)
            elif key not in table:
                add("unexpected_row", name, label)
            else:
                for field, want in table[key].items():
                    got = data[key][field]
                    if want != got and not (isinstance(want, float) and abs(want - got) <= 1e-6):
                        add("summary_mismatch", name, label, field, want, got)

    # Never validate a report on the intersection of two different populations.
    if a.keys() == b.keys():
        outcomes = defaultdict(Counter)
        for key, row in a.items():
            for suite in (row["suite"], "aggregate"):
                outcomes[suite][row["success"], b[key]["success"]] += 1
        totals = {(suite,): _counts(counts) for suite, counts in outcomes.items()}
        compare("paired_counts.csv", ("suite",), totals)
        if _local(root, "sr_summary.csv").exists():
            rates = {}
            for (suite,), counts in totals.items():
                if suite == "aggregate":
                    continue
                n = counts["episodes"]
                for role in ROLES:
                    rates[role, suite] = {
                        "episodes": n,
                        "success_rate": counts[role + "_success"] / n,
                    }
            compare("sr_summary.csv", ("controller", "suite"), rates)

    return {
        "status": "block" if findings else "pass",
        "paired": len(a.keys() & b.keys()),
        "reports_checked": a.keys() == b.keys(),
        "blocking": len(findings),
        "findings": findings,
    }


def reconciliation_summary(result, markdown=False):
    lines = [
        ("### " if markdown else "")
        + f"RoboRunDiff reconcile · {result['status'].upper()} · {result['paired']} paired · {result['blocking']} blocking"
    ]
    if not result["reports_checked"]:
        lines.append("Report checks skipped because controller case sets differ.")
    for item in result["findings"][:20]:
        detail = " · ".join(_code(item[k]) for k in ("source", "case_id", "field") if item[k])
        if item["expected"] is not None:
            detail += f" · expected {item['expected']}, observed {item['observed']}"
        lines.append(f"- {item['code']} · {detail}")
    if len(result["findings"]) > 20:
        lines.append("Showing the first 20 findings. Use --json for all findings.")
    return "\n".join(lines)
