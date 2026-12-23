"""Build the three views of one review in a fresh directory."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory


def _code(value):
    text = (
        " ".join(str(value).split())
        .replace("`", "′")
        .replace("<", "‹")
        .replace(">", "›")
        .replace("|", "¦")
    )
    return "`" + text + "`"


def _findings(s):
    def count(n, label, plural="s"):
        return f"{n} {label}" + ("" if n == 1 else plural)

    parts = [count(s["regressions"], "regression"), count(s["gains"], "gain")]
    if s["candidate_claims"]:
        parts.append(count(s["new_conflicts"], "new conflict"))
    else:
        parts.append("Candidate conflicts not assessable")
    if s["first_observed_conflicts"]:
        parts.append(
            count(s["first_observed_conflicts"], "first observed conflict")
            + " (baseline claim unavailable)"
        )
    if s["claim_losses"]:
        parts.append(count(s["claim_losses"], "claim loss", "es"))
        reasons = s["claim_loss_reasons"]
        for key, n in reasons.items():
            if n:
                suffix = {"unexplained": "", "benchmark_success": "es"}.get(key, "s")
                parts.append(count(n, key.replace("_", " "), suffix))
    for side in ("baseline", "candidate"):
        for status, label in (("missing", "unverified"), ("recovered", "recovered")):
            n = s[f"{side}_{status}_receipts"]
            if n:
                parts.append(count(n, f"{label} {side} receipt"))
    return " · ".join(parts)


def _coverage(s):
    n = s["matched"]
    return (
        f"Claim coverage {s['baseline_claims']}/{n} → {s['candidate_claims']}/{n}"
        f" · Both {s['both_claims']}/{n}"
    )


def single_review(result, markdown):
    n = result["episodes"]
    claims = result["claims"]
    conflicts = result["conflicts"]
    title = f"Single run · {n} episode" + ("" if n == 1 else "s")
    outcome = f"Evaluator outcomes {n}/{n} · {result['successes']} success" + (
        "" if result["successes"] == 1 else "es"
    )
    if result["smoke_limit"] is not None:
        outcome = f"LeRobot smoke test · {result['smoke_limit']} step cap · pipeline check only"
    lines = [
        ("## RoboRunDiff · " if markdown else "") + title,
        outcome,
        f"Claim coverage {claims}/{n} · {result['unknown']} unknown",
    ]
    lines.append(
        f"Initial state recorded {result['starts']}/{n}"
        + (" · verify resets" if result["starts"] < n else "")
    )
    for key, num in result["limits"].items():
        if num:
            lines.append(f"{num} {key.replace('_', ' ')}" + ("" if num == 1 else "s"))
    if claims:
        lines.append(f"{len(conflicts)} claim conflict" + ("" if len(conflicts) == 1 else "s"))
    else:
        lines.append("Claim conflicts not assessable")
    for status, label in (("missing", "unverified"), ("recovered", "recovered")):
        rows = result[status]
        if rows:
            if status == "missing":
                lines.append(
                    "Check the final assessment and supply local --meta files for empty receipts."
                )
            lines.append(f"{len(rows)} {label} receipt" + ("" if len(rows) == 1 else "s"))
            for row in rows[:3]:
                lines.append(f"{_code(row.case_id)} · {_code(row.source)}")
    if len(conflicts) > 10:
        lines.append(f"Showing 10 of {len(conflicts)} conflicting episodes")
    for row in sorted(conflicts, key=lambda r: r.receipt != "recovered")[:10]:
        lines.append(
            f"Claimed success despite failure · {_code(row.case_id)} · {_code(row.source)}"
        )
    return ("\n\n" if markdown else "\n").join(lines)


def markdown_error(error):
    return f"## RoboRunDiff · Invalid comparison\n\n{_code(str(error)[:500])}"


def _evidence(row):
    details = ["success" if row["success"] else "failed"]
    if row["claim"]:
        details.append("claim " + row["claim"])
    if row["model_calls"] is not None:
        details.append(f"{row['model_calls']} calls")
    return " · ".join(details) + "<br>" + _code(row["source"])


def markdown(data, saved=True):
    s = data["summary"]
    a, b = map(_code, data["labels"])
    lines = [
        "## RoboRunDiff · Robot evaluation",
        "",
        f"Baseline {a} → Candidate {b}",
        "",
        f"**{s['matched']} paired** · {_findings(s)}",
        "",
        _coverage(s),
        "",
        "| Successes | Baseline | Candidate |",
        "| --- | ---: | ---: |",
        f"| All paired ({s['matched']}) | {s['baseline_success']} | {s['candidate_success']} |",
    ]
    if 0 < s["same_conditions"] < s["matched"]:
        lines.append(
            f"| Recorded conditions agree, no caution ({s['same_conditions']}) | {s['baseline_same_success']} | {s['candidate_same_success']} |"
        )
    if "budget" in s:
        t = s["budget"]
        lines.append(f"| Within {t['limit']} model calls | {t['baseline']} | {t['candidate']} |")
        if 0 < s["same_conditions"] < s["matched"]:
            limits = s["same_budget"]
            lines.append(
                f"| Within limit, conditions agree ({s['same_conditions']}) | {limits['baseline']} | {limits['candidate']} |"
            )
    if s["same_conditions"] < s["matched"]:
        lines += [
            "",
            f"Matching recorded conditions without cautions · {s['same_conditions']} of {s['matched']}.",
        ]
    if s["unknown_conditions"]:
        lines += ["", f"No recorded conditions for {s['unknown_conditions']} pair(s)."]
    if s["candidate_claims"] + s["baseline_claims"]:
        baseline = s["baseline_conflicts"] if s["baseline_claims"] else "unavailable"
        candidate = s["candidate_conflicts"] if s["candidate_claims"] else "unavailable"
        lines += [
            "",
            f"Claimed success on failed episodes · {baseline} → {candidate}.",
            f"Explicit claims · {s['baseline_claims']} → {s['candidate_claims']}. Missing claims are unknown.",
        ]
    else:
        lines += ["", "No explicit success or failure claims were available."]
    if "demo" in data:
        lines += ["", "Selected examples only. See docs/evidence.md for source data and scope."]
    for side in ("baseline", "candidate"):
        missing = data[f"only_{side}"]
        if missing:
            lines += [
                "",
                f"**Incomplete coverage** · {len(missing)} only in {side}. "
                + ", ".join(map(_code, missing[:5])),
            ]
    flagged = [p for p in (data["pairs"] if saved else ordered(data)) if p["flags"]]
    if flagged:
        lines += [
            "",
            "### Cases to inspect",
            "",
            "| Case | Findings | Baseline evidence | Candidate evidence |",
            "| --- | --- | --- | --- |",
        ]
        for p in flagged[:10]:
            flags = ", ".join(flag.replace("_", " ") for flag in p["flags"])
            if p["claim_loss_reason"]:
                flags += " (" + p["claim_loss_reason"].replace("_", " ") + ")"
            if p["different_fields"]:
                flags += " (" + ", ".join(map(_code, p["different_fields"])) + ")"
            lines.append(
                f"| {_code(p['case_id'])} | {flags} | {_evidence(p['baseline'])} | {_evidence(p['candidate'])} |"
            )
        lines += [
            "",
            f"Showing {min(10, len(flagged))} of {len(flagged)} flagged pairs."
            + (
                " Full evidence in report.json and index.html."
                if saved
                else " Run `roborundiff diff` for full evidence."
            ),
        ]
    return "\n".join(lines) + "\n"


def console(data, details):
    s = data["summary"]
    result = f"{s['matched']} paired · {_findings(s)}\n{_coverage(s)}"
    if not details:
        return result
    lines = [
        result,
        f"Successes {s['baseline_success']} → {s['candidate_success']} · Explicit claims {s['baseline_claims']} → {s['candidate_claims']}",
    ]
    if s["unknown_conditions"] == s["matched"]:
        lines.append("No recorded conditions. Verify the evaluation settings separately.")
    else:
        lines.append(
            f"Matching recorded conditions without cautions {s['same_conditions']}/{s['matched']}"
        )
    for side in ("baseline", "candidate"):
        missing = data[f"only_{side}"]
        if missing:
            lines.append(f"{len(missing)} only in {side} · " + ", ".join(map(_code, missing[:3])))
    if "budget" in s:
        t = s["budget"]
        lines.append(f"Within {t['limit']} model calls · {t['baseline']} → {t['candidate']}")
    flagged = [p for p in ordered(data) if p["flags"]]
    for p in flagged[:5]:
        flags = ", ".join(p["flags"] + p["different_fields"])
        lines.append(
            f"{_code(flags)} · {_code(p['case_id'])} · {_code(p['baseline']['source'])} → {_code(p['candidate']['source'])}"
        )
    if len(flagged) > 5:
        lines.append(f"{len(flagged) - 5} more flagged pairs. Run roborundiff diff for details.")
    return "\n".join(lines)


def ordered(data):
    return sorted(
        data["pairs"],
        key=lambda p: (
            "new_conflict" not in p["flags"],
            "regression" not in p["flags"],
            "claim_loss" not in p["flags"],
            "first_observed_conflict" not in p["flags"],
            "over_budget" not in p["flags"],
            not p["flags"],
            p["case_id"],
        ),
    )


def write_review(target, data):
    data["pairs"] = ordered(data)
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True)
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    rendered = template.replace("/*PAYLOAD*/", payload.replace("<", "\\u003c"))
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as folder:
        stage = Path(folder) / "review"
        stage.mkdir()
        for filename, content in (
            ("index.html", rendered),
            ("report.json", payload + "\n"),
            ("report.md", markdown(data)),
        ):
            (stage / filename).write_text(content, encoding="utf-8")
        stage.rename(target)
