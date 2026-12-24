"""Apply the same plan to current and parent evidence before deciding CI status."""

import math
from collections import Counter
from pathlib import Path

from .adapters import COLUMNS, adapted
from .compare import _index, changed_conditions
from .native import RAW, SCOPE, UNPAIRED
from .plan import artifact_issues, load_plan
from .read import _canonical, read_run
from .report import _code


def _has_field(ep, raw, field):
    if field == "claim":
        return ep.has_claim
    head, *rest = field.split(".")
    value = getattr(ep, head) if head in ep.__dataclass_fields__ else raw.get(RAW, raw).get(head)
    for key in rest:
        if not isinstance(value, dict):
            return False
        value = value.get(key)
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple)):
        return bool(value)
    return value is not None and (not isinstance(value, float) or math.isfinite(value))


def _collect(run, rules, model, task, meta, format, seed):
    if isinstance(run, dict) and (
        format != "robomimic" or rules.keys() & {"files", "npz", "directories"}
    ):
        raise ValueError("expected a run path for this format or plan")
    issues = {} if isinstance(run, dict) else {issue: "" for issue in artifact_issues(run, rules)}
    unpaired = Counter()
    missing_counts = Counter()
    scopes = {}
    smoke = False
    present = set()

    def evidence():
        if format is None:
            yield from read_run(run, model, task=task, meta=meta, with_evidence=True)
        else:
            for raw in adapted(run, format, seed):
                yield _canonical(raw, raw.get("source_ref", format)), raw

    def episodes():
        nonlocal smoke
        for ep, raw in evidence():
            if COLUMNS in raw:
                columns, absent = raw[COLUMNS]
                present.update(columns)
                for column in absent:
                    issues["inconsistent_column", ep.case_id, column] = ep.source
            smoke |= ep.smoke_limit is not None
            if UNPAIRED in raw:
                unpaired[raw[UNPAIRED], raw[SCOPE]] += 1
                for field in rules.get("require", []):
                    if not _has_field(ep, raw, field):
                        identity = ("missing_unpaired_field", raw[SCOPE], field)
                        missing_counts[identity] += 1
                        issues.setdefault(identity, ep.source)
                continue
            scopes[ep.case_id] = raw.get(SCOPE)
            if ep.conflict:
                issues["conflict", ep.case_id, "claim"] = ep.source
            for field in rules.get("require", []):
                if not _has_field(ep, raw, field):
                    issues["missing_field", ep.case_id, field] = ep.source
            yield ep

    rows = _index(episodes(), "audit")
    if not rows and not unpaired:
        raise ValueError("no episodes to audit")
    if smoke:
        issues["smoke_only", "", ""] = ""
    for (reason, group), count in unpaired.items():
        issues[reason, group, str(count)] = ""
    return rows, issues, unpaired, scopes, missing_counts, present


def audit(
    run, *, plan=None, baseline=None, task=None, model=None, meta=None, format=None, seed=None
):
    rules = load_plan(plan)
    for name, value in (("model", model), ("task", task)):
        if value is not None and name in rules and rules[name] != value:
            raise ValueError(f"{name} differs from plan")
    selectors = (model or rules.get("model"), task or rules.get("task"), meta)
    if seed is not None and format != "openpi":
        raise ValueError("--seed requires --format openpi")
    if format is not None and any(x is not None for x in selectors):
        raise ValueError("explicit format cannot be combined with model, task or meta")
    selectors += (format, seed)
    rows, issues, unpaired, scopes, missing_counts, present = _collect(run, rules, *selectors)
    parent, previous, prior_unpaired, _, prior_counts, _ = (
        ({}, {}, {}, {}, Counter(), set())
        if baseline is None
        else _collect(baseline, rules, *selectors)
    )
    findings = []
    repaired = []
    comparable_plan = (
        baseline is not None and "cases" in rules and not prior_unpaired and not unpaired
    )

    def add(code, case, field="", severity="block", source="", inherited=False):
        findings.append(
            {
                "code": code,
                "case_id": case,
                "field": field,
                "severity": severity,
                "source": source,
                "inherited": inherited,
            }
        )

    # A reviewed case list takes precedence over both observed sets.
    if "cases" in rules or baseline is not None:
        expected = set(rules["cases"]) if "cases" in rules else set(parent)
        absent = sorted(expected - rows.keys())
        if "cases" in rules and unpaired:
            # Anonymous rows cannot tell us which planned cases actually went missing.
            known = unpaired == prior_unpaired and rows.keys() == parent.keys()
            add("unplanned_unpaired", "", str(sum(unpaired.values())), inherited=known)
            findings[-1]["unverified_ids"] = absent
        else:
            for key in absent:
                add("missing_case", key, inherited=comparable_plan and key not in parent)
        if comparable_plan:
            repaired.extend(
                ("missing_case", key, "") for key in (expected & rows.keys()) - parent.keys()
            )
            repaired.extend(
                ("unexpected_case", key, "") for key in parent.keys() - expected - rows.keys()
            )
        # Restored identities can fill previously unidentifiable slots in the same task.
        slots = Counter()
        if "cases" not in rules:
            for (_, group), count in prior_unpaired.items():
                slots[group] += count
            for (_, group), count in unpaired.items():
                slots[group] -= count
        for key in sorted(rows.keys() - expected):
            if slots[scopes[key]] > 0:
                slots[scopes[key]] -= 1
                continue
            add(
                "unexpected_case",
                key,
                source=rows[key].source,
                inherited=comparable_plan and key in parent,
            )
        for group, count in sorted(slots.items()):
            if count > 0:
                add("coverage_loss", group, str(count))
    for identity, source in sorted(issues.items()):
        code, key, field = identity
        known = identity in previous and missing_counts[identity] <= prior_counts[identity]
        if code in {"unseeded", "missing_per_episode", "smoke_only"}:
            add(code, key, field, "warn", source, known)
        elif (
            code == "conflict"
            and key in parent
            and not parent[key].success
            and not parent[key].has_claim
        ):
            add("first_observed_conflict", key, field, "warn", source)
        else:
            add(code, key, field, "warn" if known else "block", source, known)
        if identity in missing_counts:
            findings[-1]["affected"] = missing_counts[identity]
    for key in sorted(parent.keys() & rows.keys()):
        a, b = parent[key], rows[key]
        for field in changed_conditions(a, b):
            add("condition_changed", key, field, "warn", b.source)
        if a.success and not b.success and a.smoke_limit is None and b.smoke_limit is None:
            add("regression", key, "success", source=b.source)
        if a.has_claim and not b.has_claim and "claim" not in rules.get("require", []):
            add("claim_loss", key, "claim", source=b.source)
    if ("smoke_only", "", "") in previous and ("smoke_only", "", "") not in issues:
        add("smoke_baseline", "", "", "warn")
    findings.sort(key=lambda item: item["severity"])
    blocks = sum(f["severity"] == "block" for f in findings)

    def verified_resolution(identity):
        code, key, field = identity
        if code == "inconsistent_column":
            return key in rows and field in present
        if code == "missing_array":
            root = Path(run)
            return ((root if root.is_dir() else root.parent) / key).is_file()
        if code == "conflict":
            return key in rows and rows[key].has_claim
        if code == "missing_field":
            return key in rows
        if code in {"unseeded", "missing_per_episode", "missing_unpaired_field"}:
            return key in observed_groups and (code, key) not in unpaired
        return True

    observed_groups = set(scopes.values()) | {group for _, group in unpaired}
    repaired.extend(
        identity for identity in previous.keys() - issues.keys() if verified_resolution(identity)
    )
    inherited = sum(f["inherited"] for f in findings)
    return {
        "status": "block" if blocks else "warn" if findings else "pass",
        "episodes": len(rows) + sum(unpaired.values()),
        "unpaired": sum(unpaired.values()),
        "paired": len(parent.keys() & rows.keys()) if baseline is not None else None,
        "blocking": blocks,
        "warnings": len(findings) - blocks,
        "inherited": inherited,
        "new": len(findings) - inherited if baseline is not None else None,
        "resolved": len(repaired),
        "resolved_findings": [
            {"code": code, "case_id": case, "field": field}
            for code, case, field in sorted(repaired)
        ],
        "findings": findings,
    }


def summary(result, markdown=False):
    def count(name, noun):
        n = result[name]
        return f"{n} {noun}" + ("" if n == 1 else "s")

    title = f"RoboRunDiff audit · {result['status'].upper()} · " + count("episodes", "episode")
    if result["paired"] is not None:
        title += f" · {result['paired']} paired"
    lines = [
        ("### " if markdown else "") + title,
        (
            f"{result['blocking']} blocking · {count('warnings', 'warning')} · "
            f"{result['inherited']} inherited · {result['resolved']} resolved"
        ),
    ]
    if result["new"] is not None:
        lines[1] += f" · {result['new']} new"
    if result["unpaired"]:
        lines.append(
            f"{result['unpaired']} without a stable identity. Outcome comparison skipped for those rows."
        )
    if len(result["findings"]) > 20:
        counts = Counter(item["code"] for item in result["findings"])
        lines.append(" · ".join(f"{n} {code}" for code, n in counts.items()))
    for item in result["findings"][:20]:
        detail = " · ".join(_code(item[k]) for k in ("case_id", "field", "source") if item[k])
        if "unverified_ids" in item:
            detail += f" · {len(item['unverified_ids'])} planned IDs unverified"
        if "affected" in item:
            detail += f" · {item['affected']} affected"
        label = item["severity"]
        if result["new"] is not None:
            label += " · inherited" if item["inherited"] else " · new"
        lines.append(f"- {label} · {item['code']} · {detail}")
    if len(result["findings"]) > 20:
        lines.append("Showing the first 20 findings. Use --json for all findings.")
    for item in result["resolved_findings"][:10]:
        detail = " · ".join(_code(item[k]) for k in ("case_id", "field") if item[k])
        lines.append(f"- resolved · {item['code']} · {detail}")
    if result["resolved"] > 10:
        lines.append("Showing the first 10 resolutions. Use --json for all resolutions.")
    return "\n".join(lines)
