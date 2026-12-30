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
from .scenarios import Scenarios, scenario_lines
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


def _collect(
    run,
    rules,
    starts,
    model,
    task,
    meta,
    format,
    seed,
    protocol,
    *,
    duplicates=None,
    on_lerobot=None,
):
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
            yield from table_rows(run, rules["input"], protocol)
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
            for name in protocol or ():
                if name not in ep.conditions or not str(ep.conditions[name]).strip():
                    raise ValueError(f"{ep.source}: missing protocol field {name!r}")
            starts.observe(ep, raw)
            if RAW in raw and "episode_index" in raw[RAW]:
                on_lerobot.checked.add("episode_index")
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


def _receipt_scope(rows, meta, excluded):
    details = [
        {"case_id": key, "status": ep.receipt, "source": ep.source}
        for key, ep in rows.items()
        if ep.receipt and key not in excluded
    ]
    counts = Counter(d["status"] for d in details)
    return {
        "meta": _source_name(meta),
        "outside_assess": len(rows) - len(excluded) - len(details),
        "ambiguous_ids": len(excluded),
        **{state: counts[state] for state in ("confirmed", "recovered", "inline", "missing")},
        "details": details,
    }


def audit(
    run,
    *,
    plan=None,
    baseline=None,
    task=None,
    model=None,
    meta=None,
    baseline_meta=None,
    format=None,
    seed=None,
    columns=None,
    scenario=None,
    repeats=None,
    scenario_plan=None,
    min_pair_coverage=None,
    protocol=None,
):
    if min_pair_coverage is not None:
        if baseline is None:
            raise ValueError("--min-pair-coverage requires --baseline")
        if type(min_pair_coverage) is not int or not 1 <= min_pair_coverage <= 100:
            raise ValueError("--min-pair-coverage requires an integer percentage from 1 to 100")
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
    if scenario_plan is not None and (
        scenario is None or not is_id_table(scenario_plan) or not Path(scenario_plan).is_file()
    ):
        raise ValueError("--scenario-plan requires --scenario and a CSV or JSONL file")
    for table in (plan, scenario_plan):
        if not is_id_table(table):
            continue
        for candidate in (run, baseline):
            if isinstance(candidate, (str, Path)) and any(
                path.samefile(table) for path in table_paths(candidate)
            ):
                raise ValueError("keep the identity plan separate from result files")
    if protocol is not None:
        if baseline is None:
            raise ValueError("--protocol requires --baseline")
        if (
            not isinstance(protocol, list)
            or not protocol
            or any(not isinstance(f, str) or not f.strip() for f in protocol)
            or len(set(protocol)) != len(protocol)
        ):
            raise ValueError("expected distinct nonempty protocol fields")
        if rules.get("input", {}).get("success", "success") in protocol:
            raise ValueError("protocol fields cannot include the outcome")
    if baseline_meta is not None and (baseline is None or not selectors[0]):
        raise ValueError("--baseline-meta requires --baseline and a RoboTwin model")
    if baseline_meta is None:
        baseline_meta = meta
    selectors += (format, seed, protocol)
    prior_selectors = (*selectors[:2], baseline_meta, format, seed, protocol)
    starts = Scenarios(scenario, rules.get("input"))
    prior_starts = Scenarios(scenario, rules.get("input"))
    current = LeRobotChecks(run)
    prior = LeRobotChecks(baseline)
    duplicates = []
    rows, issues, unpaired, scopes, missing_counts, present = _collect(
        run, rules, starts, *selectors, duplicates=duplicates, on_lerobot=current
    )
    parent, previous, prior_unpaired, prior_scopes, prior_counts, _ = (
        ({}, {}, {}, {}, Counter(), set())
        if baseline is None
        else _collect(baseline, rules, prior_starts, *prior_selectors, on_lerobot=prior)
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

    ambiguous = {key for key, _, _ in duplicates}
    paired = (parent.keys() & rows.keys()) - ambiguous
    prior_labels = prior_starts if baseline is not None else None
    scenarios = starts.report(prior_labels, paired)
    if repeats is not None or scenario_plan is not None:
        starts.require_counts(repeats, scenario_plan, scenarios, add, prior_labels, repaired)
    for (name, field), mismatch in current.rates.items():
        old = prior.rates.get((name, field))
        if mismatch:
            inherited = old is not None and old["code"] == mismatch["code"]
            add(mismatch["code"], name, field, "warn", inherited=inherited)
            findings[-1].update(mismatch)
        elif old:
            repaired.append((old["code"], name, field))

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
    changes = {key: changed_conditions(parent[key], rows[key]) for key in paired}
    required = set(protocol or ())
    incompatible_ids = {key for key, fields in changes.items() if required.intersection(fields)}
    for identity, source in sorted(issues.items()):
        code, key, field = identity
        known = (
            key not in incompatible_ids
            and identity in previous
            and missing_counts[identity] <= prior_counts[identity]
        )
        if code in {"unseeded", "missing_per_episode", "smoke_only"}:
            add(code, key, field, "warn", source, known)
        elif (
            code == "conflict"
            and key in parent
            and key not in incompatible_ids
            and not parent[key].success
            and not parent[key].has_claim
        ):
            add("first_observed_conflict", key, field, "warn", source)
        else:
            add(code, key, field, "warn" if known else "block", source, known)
        if identity in missing_counts:
            findings[-1]["affected"] = missing_counts[identity]
    outcome_pairs = verified_pairs = 0
    for key in sorted(paired):
        a, b = parent[key], rows[key]
        incompatible = key in incompatible_ids
        for field in changes[key]:
            if field in required:
                add("protocol_changed", key, field, source=b.source)
                findings[-1]["baseline_source"] = a.source
            else:
                add("condition_changed", key, field, "warn", b.source)
        pair_issue = starts.pair_issue(prior_starts, key)
        if pair_issue:
            severity = "block" if pair_issue == "scenario_label_lost" else "warn"
            add(pair_issue, key, severity=severity, source=b.source)
            findings[-1].update(
                baseline_scenario=prior_starts.label(key), candidate_scenario=starts.label(key)
            )
        elif not incompatible and a.smoke_limit is None and b.smoke_limit is None:
            outcome_pairs += 1
            if key in starts.by_case:
                verified_pairs += 1
            if a.success and not b.success:
                add("regression", key, "success", source=b.source)
        if (
            not incompatible
            and a.has_claim
            and not b.has_claim
            and "claim" not in rules.get("require", [])
        ):
            add("claim_loss", key, "claim", source=b.source)
    pair_coverage = None
    if min_pair_coverage is not None:
        baseline_trials = len(parent) + sum(prior_unpaired.values())
        # Round the required count up without rounding the observed percentage.
        required = (min_pair_coverage * baseline_trials + 99) // 100
        met = verified_pairs >= required
        pair_coverage = {
            "verified": verified_pairs,
            "baseline_trials": baseline_trials,
            "minimum_percent": min_pair_coverage,
            "required_pairs": required,
            "met": met,
        }
        if not met:
            add("low_pair_coverage", "", f"{verified_pairs}/{baseline_trials} qualifying pairs")
    if ("smoke_only", "", "") in previous and ("smoke_only", "", "") not in issues:
        add("smoke_baseline", "", "", "warn")
    if baseline is not None and not outcome_pairs:
        if protocol and not any(item["severity"] == "block" for item in findings):
            add("no_comparable_pairs", "")
        elif not findings:
            add("no_comparable_pairs", "", severity="warn")
    receipts = {}
    if selectors[0]:
        for side, records, directory, excluded in (
            ("candidate", rows, meta, ambiguous),
            ("baseline", parent, baseline_meta, set()),
        ):
            if not records:
                continue
            info = _receipt_scope(records, directory, excluded)
            receipts[side] = info
            pending = info["inline"] + info["missing"]
            if pending and directory is not None:
                add("incomplete_receipts", side, "assess", severity="warn", source=info["meta"])
                findings[-1]["affected"] = pending
    findings.sort(key=lambda item: item["severity"])
    blocks = sum(f["severity"] == "block" for f in findings)

    def verified_resolution(identity):
        code, key, field = identity
        if key in ambiguous or key in incompatible_ids:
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
        "run": _source_name(run),
        "plan": _source_name(plan),
        "scenario_plan": _source_name(scenario_plan),
        "plan_rows": is_id_table(plan),
        "baseline": _source_name(baseline),
        "identity_columns": identity_columns(mapping) if mapping else [],
        "success_field": mapping.get("success", "success") if mapping else "success",
        "outcome_pairs": outcome_pairs if baseline is not None else None,
        "required_fields": rules.get("require", []),
        "artifacts": [name for name in ("files", "directories", "npz") if name in rules],
        "limitations": [],
    }
    if protocol:
        scope["protocol_fields"] = protocol
        scope["protocol_skipped"] = len(incompatible_ids)
    limits = scope["limitations"]
    for side, info in receipts.items():
        if info["missing"] or info["inline"]:
            limits.append(
                f"{side.capitalize()} · {info['inline']} inline only, {info['missing']} unverified. Cross-file confirmation incomplete."
            )
    if receipts:
        scope["receipts"] = receipts
        limits.append(
            "Receipt checks cover final assess calls on unique trials only. Matching records cannot establish independent provenance or physical success."
        )
    if baseline is not None and not protocol:
        limits.append(
            "No protocol fields required to match. Trial IDs alone cannot establish comparable conditions."
        )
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
    if scenarios.get("unverified_pairs"):
        if pair_coverage is not None:
            limits.append("Unverified start labels do not count toward pair coverage.")
        if pair_coverage is not None and mapping and scenario is None:
            limits.append("Use --scenario to select the columns that record each start.")
        if current.files:
            if prior.files and not starts.counts and not prior_starts.counts:
                limits.append("Neither file provides usable start labels.")
            limits.append(
                "LeRobot needs per-episode metrics.init_state_id to compare start labels. "
                "Episode IDs and seeds alone cannot establish equivalent starts."
            )
    if baseline is not None and not outcome_pairs:
        message = "No outcomes compared. This audit cannot rule out regressions."
        if mapping:
            message += " Use --id for a stable, unique trial key across runs."
        limits.append(message)
    elif outcome_pairs and scenarios["mismatched_pairs"]:
        message = "Skipped outcomes can hide regressions."
        if mapping:
            message += " If slots move, use --id with a stable, unique trial key."
        limits.append(message)
    if scenarios["unique"] is not None:
        limits.append(
            "Scenario labels describe recorded trials. They do not verify physical starts."
        )
    if mapping:
        limits.append("Continuous scores and rankings are not compared.")
    result = {
        "scope": scope,
        "scenarios": scenarios,
        "pair_coverage": pair_coverage,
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


def _percent(count, total):
    # Truncate so a failing fraction never rounds up to the minimum.
    whole, fraction = divmod(count * 10000 // total, 100)
    return f"{whole}.{fraction:02d}".rstrip("0").rstrip(".")


def _pair_lines(result):
    check = result["pair_coverage"]
    pairs = result["paired"]
    different = result["scenarios"]["mismatched_pairs"]
    unknown = result["scenarios"]["unverified_pairs"]
    same = result["scenarios"]["matching_pairs"]
    total = check["baseline_trials"]
    counted = check["verified"]
    yield f"Candidate pairs · {pairs}/{total} baseline trials"
    match = f"{same}/{pairs} matching labels ({_percent(same, pairs)}%)" if pairs else "0"
    suffix = f"/{pairs} candidate pairs" if pairs else ""
    yield f"Matching start labels · {match}"
    yield f"Changed start labels · {different}{suffix}"
    yield f"Unverified start labels · {unknown}{suffix}"
    if excluded := same - counted:
        noun = "pair" if excluded == 1 else "pairs"
        yield f"{excluded} matching {noun} excluded from outcome comparison"
    yield (
        f"Pair coverage · {_percent(counted, total)}% · minimum {check['minimum_percent']}% "
        f"({check['required_pairs']} required)"
    )
    yield f"Counted · {counted}/{total} baseline trials with compared outcomes and matching scenario labels"


def summary(result, markdown=False):
    def count(name, noun):
        n = result[name]
        return f"{n} {noun}" + ("" if n == 1 else "s")

    title = f"RoboRunDiff audit · {result['status'].upper()} · " + count("episodes", "episode")
    if result["paired"] is not None and result["pair_coverage"] is None:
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
    if result["scenarios"]["unique"] is not None:
        lines[-1] = "Trial identities · " + lines[-1]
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
        if "plan" in result["scenarios"]:
            lines.append("Trial identity coverage unknown. Scenario plan checked separately.")
        else:
            lines.append(
                "Coverage unknown. Supply expected identities or a fully identified baseline."
            )
    lines.extend(scenario_lines(result["scenarios"], show_pairs=result["pair_coverage"] is None))
    scope = result["scope"]
    lines.append("Run · " + _code(scope["run"]))
    if scope["plan"]:
        suffix = " by row" if scope["plan_rows"] else ""
        lines.append("Plan · " + _code(scope["plan"]) + suffix)
    if scope["scenario_plan"]:
        lines.append("Scenario plan file · " + _code(scope["scenario_plan"]))
    if scope["identity_columns"]:
        lines.append(
            "Identity · "
            + _code(", ".join(scope["identity_columns"]))
            + " · binary outcome "
            + _code(scope["success_field"])
        )
    if "lerobot_checks" in scope:
        if result["successes"] is not None:
            index = (
                "episode_ix or episode_index"
                if "episode_index" in scope["lerobot_checks"]
                else "episode_ix"
            )
            lines.append(f"LeRobot · {index}, seed and success")
            lines.append(f"Overall · {result['successes']}/{result['episodes']} succeeded")
        if scope["lerobot_checks"]:
            lines.append("Checked where present · " + ", ".join(scope["lerobot_checks"]))
    for side, info in scope.get("receipts", {}).items():
        lines.append(
            f"{side.capitalize()} assess receipts · {info['confirmed']} confirmed, "
            f"{info['recovered']} recovered, {info['inline']} inline only, {info['missing']} unverified · "
            f"{info['outside_assess']} outside assess, {info['ambiguous_ids']} ambiguous IDs · "
            + ("metadata " + _code(info["meta"]) if info["meta"] else "no metadata requested")
        )
        evidence = [r for r in info["details"] if r["status"] in ("missing", "recovered")]
        for item in evidence[:5]:
            lines.append(item["status"].capitalize() + " · " + _code(item["source"]))
        if len(evidence) > 5:
            lines.append("See --json for remaining receipt locations.")
    if "protocol_fields" in scope:
        lines.append(
            "Required protocol · "
            + _code(", ".join(scope["protocol_fields"]))
            + f" · {scope['protocol_skipped']} incompatible pairs skipped"
        )
    if scope["baseline"]:
        lines.append(
            f"Outcome comparison · {scope['outcome_pairs']} pairs vs " + _code(scope["baseline"])
        )
    if result["pair_coverage"] is not None:
        if markdown:
            lines.extend(["", *("- " + line for line in _pair_lines(result)), ""])
        else:
            lines.extend(_pair_lines(result))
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
        if item["code"] == "low_pair_coverage":
            detail = "Too few baseline trials met the comparison requirements."
        if "baseline_source" in item:
            detail += " · baseline " + _code(item["baseline_source"]) + " · outcome skipped"
        if "baseline_scenario" in item:
            before, after = item["baseline_scenario"], item["candidate_scenario"]
            if after is None:
                detail += f" · baseline label {_code(before)}, candidate has no usable start label"
            elif before is None:
                detail += f" · baseline has no usable start label, candidate label {_code(after)}"
            else:
                detail += f" · start label changed from {_code(before)} to {_code(after)}"
            detail += " · outcome skipped"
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
