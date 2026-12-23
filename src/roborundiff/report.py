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


def _evidence(row):
    details = ["success" if row["success"] else "failed"]
    if row["claim"]:
        details.append("claim " + row["claim"])
    if row["model_calls"] is not None:
        details.append(f"{row['model_calls']} calls")
    return " · ".join(details) + "<br>" + _code(row["source"])


def markdown(data):
    s = data["summary"]
    a, b = map(_code, data["labels"])
    lines = [
        "## RoboRunDiff · Robot evaluation",
        "",
        f"Baseline {a} → Candidate {b}",
        "",
        f"**{s['matched']} paired** · {s['regressions']} regressions · {s['gains']} gains · {s['new_conflicts']} new conflicts",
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
        lines += [
            "",
            f"Claimed success on failed episodes · {s['baseline_conflicts']} → {s['candidate_conflicts']}.",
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
    flagged = [p for p in data["pairs"] if p["flags"]]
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
            if p["different_fields"]:
                flags += " (" + ", ".join(map(_code, p["different_fields"])) + ")"
            lines.append(
                f"| {_code(p['case_id'])} | {flags} | {_evidence(p['baseline'])} | {_evidence(p['candidate'])} |"
            )
        lines += [
            "",
            f"Showing {min(10, len(flagged))} of {len(flagged)} flagged pairs. Full evidence in report.json and index.html.",
        ]
    return "\n".join(lines) + "\n"


def write_review(target, data):
    data["pairs"].sort(
        key=lambda p: (
            "new_conflict" not in p["flags"],
            "regression" not in p["flags"],
            "over_budget" not in p["flags"],
            not p["flags"],
            p["case_id"],
        )
    )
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
