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
    ended_by: str | None = None
    receipt: str | None = None
    initial_state: str | int | None = None
    smoke_limit: int | None = None

    def record(self):
        data = asdict(self)
        for name in ("ended_by", "receipt", "initial_state", "smoke_limit"):
            if data[name] is None:
                del data[name]
        return data

    def loss_reason(self):
        if self.claim == "unknown" or self.receipt == "missing":
            return "unexplained"
        if self.success and self.ended_by == "benchmark_end" and self.end_reason == "success":
            return "benchmark_success"
        if not self.success and self.end_reason in ("context_cap", "step_limit"):
            return self.end_reason
        return "unexplained"

    @property
    def has_claim(self):
        return self.claim in {"success", "failure"}

    @property
    def conflict(self):
        return self.claim == "success" and not self.success


def _index(rows, side, *, duplicates=None):
    result = {}
    for row in rows:
        if row.case_id in result:
            if duplicates is not None:
                duplicates.append((row.case_id, result[row.case_id].source, row.source))
                continue
            raise ValueError(
                f"duplicate {side} case {row.case_id!r} at {result[row.case_id].source} and {row.source}"
            )
        result[row.case_id] = row
    return result


def inspect_run(episodes):
    rows = list(_index(episodes, "run").values())
    if not rows:
        raise ValueError("empty evaluation")
    return {
        "episodes": len(rows),
        "starts": sum(r.initial_state is not None for r in rows),
        "limits": {
            reason: sum(r.end_reason == reason for r in rows)
            for reason in ("context_cap", "step_limit")
        },
        "smoke_limit": next((r.smoke_limit for r in rows if r.smoke_limit is not None), None),
        "successes": sum(r.success for r in rows),
        "claims": sum(r.has_claim for r in rows),
        "unknown": sum(r.claim == "unknown" for r in rows),
        "conflicts": [r for r in rows if r.conflict],
        "missing": [r for r in rows if r.receipt == "missing"],
        "recovered": [r for r in rows if r.receipt == "recovered"],
    }


def changed_conditions(a, b):
    return sorted(
        k
        for k in a.conditions.keys() | b.conditions.keys()
        if a.conditions.get(k) != b.conditions.get(k)
        or type(a.conditions.get(k)) != type(b.conditions.get(k))
    )


def compare(baseline, candidate, max_calls=None):
    left, right = _index(baseline, "baseline"), _index(candidate, "candidate")
    if any(r.smoke_limit is not None for side in (left, right) for r in side.values()):
        raise ValueError("LeRobot smoke runs only check the pipeline. Use check RUN alone")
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
        fields = changed_conditions(a, b)
        if fields:
            flags.append("conditions")
        for status in ("missing", "recovered"):
            if status in (a.receipt, b.receipt):
                flags.append(status + "_receipt")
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
                "baseline": a.record(),
                "candidate": b.record(),
                "claim_loss_reason": b.loss_reason() if "claim_loss" in flags else None,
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
    summary["claim_loss_reasons"] = {
        reason: sum(p["claim_loss_reason"] == reason for p in pairs)
        for reason in ("benchmark_success", "step_limit", "context_cap", "unexplained")
    }
    summary["unexplained_claim_losses"] = summary["claim_loss_reasons"]["unexplained"]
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
        for status in ("missing", "recovered"):
            summary[f"{side}_{status}_receipts"] = sum(index[k].receipt == status for k in common)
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
