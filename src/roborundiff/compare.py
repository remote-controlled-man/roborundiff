"""Pair episodes and calculate review facts without touching the filesystem."""

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Episode:
    case_id: str
    success: bool
    source: str
    claim: str | None = None
    end_reason: str | None = None
    steps: int | None = None
    model_calls: int | None = None
    conditions: dict = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    @property
    def has_claim(self):
        return self.claim in {"success", "failure"}

    @property
    def conflict(self):
        return self.claim == "success" and not self.success


def _index(rows, side):
    result = {}
    for row in rows:
        if row.case_id in result:
            raise ValueError(
                f"duplicate {side} case {row.case_id!r} at {result[row.case_id].source} and {row.source}"
            )
        result[row.case_id] = row
    return result


def compare(baseline, candidate, max_calls=None):
    left, right = _index(baseline, "baseline"), _index(candidate, "candidate")
    common = sorted(left.keys() & right.keys())
    if not common:
        if not left or not right:
            raise ValueError(f"no shared case IDs (baseline {len(left)}, candidate {len(right)})")
        raise ValueError(
            f"no shared case IDs. Check tasks, seeds and initial states. "
            f"Example baseline {next(iter(left))[:160]!r}, candidate {next(iter(right))[:160]!r}"
        )
    pairs = []
    for key in common:
        a, b = left[key], right[key]
        flags = []
        if a.success and not b.success:
            flags.append("regression")
        if a.has_claim and not b.has_claim:
            flags.append("claim_loss")
        if b.conflict and not a.conflict:
            flags.append("new_conflict" if a.success or a.has_claim else "first_observed_conflict")
        elif a.conflict and b.conflict:
            flags.append("persistent_conflict")
        elif a.conflict:
            flags.append("baseline_conflict")
        if b.success and not a.success:
            flags.append("gain")
        fields = sorted(
            k
            for k in a.conditions.keys() | b.conditions.keys()
            if a.conditions.get(k) != b.conditions.get(k)
            or type(a.conditions.get(k)) != type(b.conditions.get(k))
        )
        if fields:
            flags.append("conditions")
        if a.notes or b.notes:
            flags.append("caution")
        if a.end_reason != b.end_reason:
            flags.append("end_change")
        if max_calls is not None:
            if a.model_calls is None or b.model_calls is None:
                raise ValueError(f"budget needs model_calls on both sides of {key}")
            if b.success and b.model_calls > max_calls:
                flags.append("over_budget")
        pairs.append(
            {
                "case_id": a.case_id,
                "baseline": asdict(a),
                "candidate": asdict(b),
                "flags": flags,
                "different_fields": fields,
            }
        )
    summary = {
        "matched": len(pairs),
        "regressions": sum("regression" in p["flags"] for p in pairs),
        "claim_losses": sum("claim_loss" in p["flags"] for p in pairs),
        "new_conflicts": sum("new_conflict" in p["flags"] for p in pairs),
        "first_observed_conflicts": sum("first_observed_conflict" in p["flags"] for p in pairs),
    }
    summary["unknown_conditions"] = sum(
        not p["baseline"]["conditions"] and not p["candidate"]["conditions"] for p in pairs
    )
    same = [
        p
        for p in pairs
        if p["baseline"]["conditions"] and not p["different_fields"] and "caution" not in p["flags"]
    ]
    summary.update(gains=sum("gain" in p["flags"] for p in pairs), same_conditions=len(same))
    summary["both_claims"] = sum(left[k].has_claim and right[k].has_claim for k in common)
    for side, index in (("baseline", left), ("candidate", right)):
        summary[f"{side}_claims"] = sum(index[k].has_claim for k in common)
        summary[f"{side}_success"] = sum(p[side]["success"] for p in pairs)
        summary[f"{side}_same_success"] = sum(p[side]["success"] for p in same)
        summary[f"{side}_conflicts"] = sum(
            p[side]["claim"] == "success" and not p[side]["success"] for p in pairs
        )
    summary["claim_coverage"] = {
        side: summary[f"{side}_claims"] / len(common) for side in ("baseline", "candidate", "both")
    }
    if max_calls is not None:
        if max_calls < 0:
            raise ValueError("max calls must be nonnegative")

        def within(group):
            return {
                side: sum(p[side]["success"] and p[side]["model_calls"] <= max_calls for p in group)
                for side in ("baseline", "candidate")
            }

        summary["budget"] = {"limit": max_calls, **within(pairs)}
        summary["same_budget"] = within(same)
    return {
        "summary": summary,
        "pairs": pairs,
        "only_baseline": sorted(left.keys() - right.keys()),
        "only_candidate": sorted(right.keys() - left.keys()),
    }
