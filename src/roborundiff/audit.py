"""Apply the same plan to current and parent evidence before deciding CI status."""

import math
from collections import Counter
from pathlib import Path

from .adapters import COLUMNS, adapted
from .compare import _index, changed_conditions
from .native import RAW, SCOPE, UNPAIRED, LeRobotChecks
from .plan import artifact_issues, identity_columns, is_id_table, load_plan, validate_input
from .read import _canonical, read_run
from .report import _code
from .table import table_paths, table_rows


def _has_field(ep, raw, field, *, mapped=False):
    if field == "claim":
        return ep.has_claim
    head, *rest = field.split(".")
    if mapped and head not in ("case_id", "success"):
        value = raw.get(head)
    else:
        value = (
            getattr(ep, head) if head in ep.__dataclass_fields__ else raw.get(RAW, raw).get(head)
        )
    for key in rest:
        if not isinstance(value, dict):
            return False
        value = value.get(key)
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple)):
        return bool(value)
    return value is not None and (not isinstance(value, float) or math.isfinite(value))


def _collect(run, rules, model, task, meta, format, seed, *, duplicates=None, on_lerobot=None):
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
        if "input" in rules:
            yield from table_rows(run, rules["input"])
        elif format is None:
            yield from read_run(
                run, model, task=task, meta=meta, with_evidence=True, on_lerobot=on_lerobot
            )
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
                if not _has_field(ep, raw, field, mapped="input" in rules):
                    issues["missing_field", ep.case_id, field] = ep.source
            yield ep

    rows = _index(episodes(), "audit", duplicates=duplicates)
    if not rows and not unpaired:
        raise ValueError("no episodes to audit")
    if smoke:
        issues["smoke_only", "", ""] = ""
    for (reason, group), count in unpaired.items():
        issues[reason, group, str(count)] = ""
    return rows, issues, unpaired, scopes, missing_counts, present


def _source_name(value):
    if value is None:
        return None
    return "inline" if isinstance(value, dict) else Path(value).name or str(value)


def audit(
    run,
    *,
    plan=None,
    baseline=None,
    task=None,
    model=None,
    meta=None,
    format=None,
    seed=None,
    columns=None,
):
    rules = load_plan(plan, columns=columns)
    if columns is not None:
        validate_input(columns)
        if "input" in rules:
            raise ValueError("choose CLI columns or plan input")
        rules["input"] = columns
    for name, value in (("model", model), ("task", task)):
        if value is not None and name in rules and rules[name] != value:
            raise ValueError(f"{name} differs from plan")
    selectors = (model or rules.get("model"), task or rules.get("task"), meta)
    if "input" in rules and any(x is not None for x in (*selectors, format)):
        raise ValueError("input columns cannot be combined with format, model, task or meta")
    if seed is not None and format != "openpi":
        raise ValueError("--seed requires --format openpi")
    if format is not None and any(x is not None for x in selectors):
        raise ValueError("explicit format cannot be combined with model, task or meta")
    if is_id_table(plan):
        for candidate in (run, baseline):
            if isinstance(candidate, (str, Path)) and any(
                path.samefile(plan) for path in table_paths(candidate)
            ):
                raise ValueError("keep the identity plan separate from result files")
    selectors += (format, seed)
    current = LeRobotChecks(run)
    prior = LeRobotChecks(baseline)
    duplicates = []
    rows, issues, unpaired, scopes, missing_counts, present = _collect(
        run, rules, *selectors, duplicates=duplicates, on_lerobot=current
    )
    parent, previous, prior_unpaired, prior_scopes, prior_counts, _ = (
        ({}, {}, {}, {}, Counter(), set())
        if baseline is None
        else _collect(baseline, rules, *selectors, on_lerobot=prior)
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

    for (name, field), mismatch in current.rates.items():
        old = prior.rates.get((name, field))
        if mismatch:
            inherited = old is not None and old["code"] == mismatch["code"]
            add(mismatch["code"], name, field, "warn", inherited=inherited)
            findings[-1].update(mismatch)
        elif old:
            repaired.append((old["code"], name, field))

    ambiguous = {key for key, _, _ in duplicates}
    for key, first, source in duplicates:
        add("duplicate_case", key, source=source)
        findings[-1]["first_source"] = first
    group_by = rules.get("input", {}).get("group_by")
    current_groups = Counter(scopes.values()) if group_by else Counter()
    prior_groups = Counter(prior_scopes.values()) if group_by else Counter()
    new_groups = current_groups.keys() - prior_groups.keys()
    expected = None
    uncertain = set()
    # A reviewed case list takes precedence over both observed sets.
    if "cases" in rules or baseline is not None:
        expected = set(rules["cases"]) if "cases" in rules else set(parent)
        absent = sorted(expected - rows.keys())
        if "cases" in rules and unpaired:
            # Anonymous rows cannot tell us which planned cases actually went missing.
            known = unpaired == prior_unpaired and rows.keys() == parent.keys()
            add("unplanned_unpaired", "", str(sum(unpaired.values())), inherited=known)
            findings[-1]["unverified_ids"] = absent
            uncertain.update(absent)
        else:
            anonymous_groups = {group for _, group in unpaired}
            for key in absent:
                add("missing_case", key, inherited=comparable_plan and key not in parent)
                if prior_scopes.get(key) in anonymous_groups:
                    # Preserve the blocking code for old clients, qualify its meaning.
                    findings[-1]["identity_unverified"] = True
                    uncertain.add(key)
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
            if "cases" not in rules and scopes[key] in new_groups:
                continue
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
    paired = (parent.keys() & rows.keys()) - ambiguous
    outcome_pairs = 0
    for key in sorted(paired):
        a, b = parent[key], rows[key]
        for field in changed_conditions(a, b):
            add("condition_changed", key, field, "warn", b.source)
        if a.smoke_limit is None and b.smoke_limit is None:
            outcome_pairs += 1
            if a.success and not b.success:
                add("regression", key, "success", source=b.source)
        if a.has_claim and not b.has_claim and "claim" not in rules.get("require", []):
            add("claim_loss", key, "claim", source=b.source)
    if ("smoke_only", "", "") in previous and ("smoke_only", "", "") not in issues:
        add("smoke_baseline", "", "", "warn")
    findings.sort(key=lambda item: item["severity"])
    blocks = sum(f["severity"] == "block" for f in findings)

    def verified_resolution(identity):
        code, key, field = identity
        if key in ambiguous:
            return False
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
    total = len(rows) + len(duplicates) + sum(unpaired.values())
    if prior_unpaired and "cases" not in rules:
        expected = None
    coverage = {
        "reference": "plan" if "cases" in rules else "baseline" if expected is not None else None,
        "recorded": total,
        "unique": len(rows),
        "duplicates": len(duplicates),
        "expected": len(expected) if expected is not None else None,
        "matched": len(expected & rows.keys()) if expected is not None else None,
        "missing": None,
        "unexpected": None,
        "unverified": 0,
    }
    if expected is not None:
        if uncertain or (unpaired and "cases" in rules):
            coverage["unverified"] = len(uncertain)
        else:
            coverage["missing"] = len(absent)
        coverage["unexpected"] = sum(f["code"] == "unexpected_case" for f in findings)
    mapping = rules.get("input")
    scope = {
        "plan": _source_name(plan),
        "plan_rows": is_id_table(plan),
        "baseline": _source_name(baseline),
        "identity_columns": identity_columns(mapping) if mapping else [],
        "success_field": mapping.get("success", "success") if mapping else "success",
        "outcome_pairs": outcome_pairs if baseline is not None else None,
        "required_fields": rules.get("require", []),
        "artifacts": [name for name in ("files", "directories", "npz") if name in rules],
        "limitations": [],
    }
    limits = scope["limitations"]
    if baseline is not None and "cases" not in rules:
        limits.append("Baseline comparison cannot detect shared omissions.")
    if baseline is not None and new_groups:
        limits.append("New groups have no baseline for outcome comparisons.")
        if "cases" not in rules:
            limits.append("New group coverage is unknown without planned identities.")
    if scope["artifacts"]:
        limits.append("Artifact rules do not verify provenance or rule out file replacement.")
    if not duplicates:
        scope["unknown_claims"] = sum(ep.claim == "unknown" for ep in rows.values())
        if scope["unknown_claims"]:
            limits.append(f"Unknown claims · {scope['unknown_claims']} with no explicit verdict.")
    if uncertain:
        limits.append("Unverified identities may be present in anonymous rows.")
    if current.files:
        scope["lerobot_files"] = current.files
        scope["lerobot_checks"] = sorted(current.checked)
        if current.unverified:
            scope["unverified_rates"] = current.unverified
            limits.append(
                f"pc_success fields unverified · {len(current.unverified)} with incomplete or unmatched episode data."
            )
        elif not current.rates:
            limits.append("No supported embedded pc_success field to check.")
        limits.append("Video files not checked.")
        limits.append(
            "Not verified · horizon, episode length, termination "
            "reason and post-terminal reward or success."
        )
    if mapping:
        limits.append("Continuous scores and rankings are not compared.")
    result = {
        "scope": scope,
        "status": "block" if blocks else "warn" if findings else "pass",
        "episodes": total,
        "coverage": coverage,
        "successes": None if duplicates or unpaired else sum(ep.success for ep in rows.values()),
        "unpaired": sum(unpaired.values()),
        "paired": len(paired) if baseline is not None else None,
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
    for item in findings:
        if item["code"] in ("conflict", "first_observed_conflict"):
            item.update(claim="success", evaluator="failure")
    if group_by:
        result["group_by"] = group_by
        result["groups"] = []
        for group in sorted(current_groups.keys() | prior_groups.keys()):
            kind = "existing"
            if baseline is None:
                kind = "observed"
            elif group in new_groups:
                kind = "new"
            elif group not in current_groups:
                kind = "missing"
            result["groups"].append(
                {
                    "values": list(group),
                    "kind": kind,
                    "unique": current_groups[group],
                    "baseline": prior_groups[group],
                }
            )
    if duplicates:
        key, first, source = duplicates[0]
        result.update(
            status="invalid", error=f"duplicate audit case {key!r} at {first} and {source}"
        )
    return result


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
    coverage = result["coverage"]
    lines.append(
        f"{coverage['recorded']} recorded · {coverage['unique']} unique · "
        f"{coverage['duplicates']} duplicates"
    )
    if coverage["reference"]:
        missing = coverage["missing"]
        gap = (
            f"{missing} missing" if missing is not None else f"{coverage['unverified']} unverified"
        )
        lines.append(
            f"Coverage vs {coverage['reference']} · {coverage['matched']}/{coverage['expected']} "
            f"identities · {gap} · {coverage['unexpected']} unexpected"
        )
    else:
        lines.append("Coverage unknown. Supply expected identities or a fully identified baseline.")
    scope = result["scope"]
    if scope["plan"]:
        suffix = " by row" if scope["plan_rows"] else ""
        lines.append("Plan · " + _code(scope["plan"]) + suffix)
    if scope["identity_columns"]:
        lines.append(
            "Identity · "
            + _code(", ".join(scope["identity_columns"]))
            + " · binary outcome "
            + _code(scope["success_field"])
        )
    if "lerobot_checks" in scope:
        if result["successes"] is not None:
            lines.append("LeRobot · episode_ix, seed and success")
            lines.append(f"Overall · {result['successes']}/{result['episodes']} succeeded")
        if scope["lerobot_checks"]:
            lines.append("Checked where present · " + ", ".join(scope["lerobot_checks"]))
    if scope["baseline"]:
        lines.append(
            f"Outcome comparison · {scope['outcome_pairs']} pairs vs " + _code(scope["baseline"])
        )
    if scope["required_fields"]:
        lines.append("Required fields · " + _code(", ".join(scope["required_fields"])))
    if scope["artifacts"]:
        lines.append("Artifact rules · " + ", ".join(scope["artifacts"]))
    lines.extend(scope["limitations"])
    groups = result.get("groups", [])
    if groups:
        lines.append("Groups by " + _code(", ".join(result["group_by"])))
        for group in sorted(groups, key=lambda g: g["kind"] == "existing")[:10]:
            label = _code(", ".join(group["values"]))
            lines.append(f"- {group['kind'].title()} group {label} · {group['unique']} unique")
        if len(groups) > 10:
            lines.append(f"Showing 10 of {len(groups)} groups. Use --json for all groups.")
    if result["unpaired"]:
        lines.append(
            f"{result['unpaired']} without a stable identity. Outcome comparison skipped for those rows."
        )

    def display_code(item):
        return "unverified_identity" if item.get("identity_unverified") else item["code"]

    if len(result["findings"]) > 20:
        counts = Counter(display_code(item) for item in result["findings"])
        lines.append(" · ".join(f"{n} {code}" for code, n in counts.items()))
    for item in result["findings"][:20]:
        detail = " · ".join(_code(item[k]) for k in ("case_id", "field", "source") if item[k])
        if "first_source" in item:
            detail += " · first at " + _code(item["first_source"])
        if "unverified_ids" in item:
            detail += f" · {len(item['unverified_ids'])} planned IDs unverified"
        if "affected" in item:
            detail += f" · {item['affected']} affected"
        label = item["severity"]
        if result["new"] is not None:
            label += " · inherited" if item["inherited"] else " · new"
        if "difference_pp" in item:
            detail += (
                f" · reported {item['reported']:.8g}% · computed {item['computed']:.8g}%"
                f" · {item['difference_pp']:.6g} pp"
            )
        elif item["code"] == "invalid_pc_success":
            detail += f" · expected a number from 0 to 100 · computed {item['computed']:.8g}%"
        if "claim" in item:
            detail += f" · claim={item['claim']}, evaluator={item['evaluator']}"
        lines.append(f"- {label} · {display_code(item)} · {detail}")
    if len(result["findings"]) > 20:
        lines.append("Showing the first 20 findings. Use --json for all findings.")
    for item in result["resolved_findings"][:10]:
        detail = " · ".join(_code(item[k]) for k in ("case_id", "field") if item[k])
        lines.append(f"- resolved · {item['code']} · {detail}")
    if result["resolved"] > 10:
        lines.append("Showing the first 10 resolutions. Use --json for all resolutions.")
    return "\n".join(lines)
