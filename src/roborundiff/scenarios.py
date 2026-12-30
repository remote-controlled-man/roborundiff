"""Observe starting labels separately from the trial keys used to score outcomes."""

import json
from collections import Counter

from .native import RAW, SCOPE, UNPAIRED
from .report import _code
from .table import column_value, read_table


class Scenarios:
    def __init__(self, fields, mapping):
        if fields is not None:
            if not mapping:
                raise ValueError("--scenario requires table identity columns (--id)")
            if (
                not isinstance(fields, list)
                or not fields
                or any(not isinstance(x, str) or not x.strip() for x in fields)
                or len(set(fields)) != len(fields)
            ):
                raise ValueError("expected distinct nonempty scenario columns")
            if mapping.get("success", "success") in fields:
                raise ValueError("scenario columns cannot include the outcome")
        self.mapped = mapping is not None
        self.groups = (mapping or {}).get("group_by", [])
        self.fields = fields
        self.sources = set()
        self.counts = Counter()
        self.unknown = 0
        self.by_case = {}

    def observe(self, ep, raw):
        if self.fields:
            try:
                values = tuple(column_value(raw, f) for f in self.fields)
            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(f"{ep.source}: invalid scenario field {e}") from e
            key = (raw.get(SCOPE, ()), values)
        elif RAW in raw:
            metrics = raw[RAW].get("metrics")
            value = metrics.get("init_state_id") if isinstance(metrics, dict) else None
            # LeRobot batches metrics as float32. Reject lossy indices and fractions.
            if type(value) is float and value.is_integer() and 0 <= value < 2**24:
                value = int(value)
            if type(value) is not int or value < 0:
                self.unknown += 1
                return
            self.sources.add("metrics.init_state_id")
            key = (raw[SCOPE], value)
        elif not self.mapped and ep.initial_state is not None and "case_id" not in raw:
            if "last_event" in raw:
                self.sources.add("init_index")
                key = (("robotwin", raw["task"], raw["task_config"]), ep.initial_state)
            else:
                self.sources.add("init_state")
                key = (("libero", raw["policy"], raw["suite"], raw["task_id"]), ep.initial_state)
        else:
            self.unknown += 1
            return
        self.counts[key] += 1
        if UNPAIRED not in raw:
            self.by_case[ep.case_id] = key

    def require_counts(self, repeats, plan, report, add, prior, repaired):
        if plan is not None:
            if repeats is not None:
                raise ValueError("choose --repeats or --scenario-plan")
            expected = Counter()
            for source, row in read_table(plan):
                try:
                    group = tuple(column_value(row, f) for f in self.groups)
                    values = tuple(column_value(row, f) for f in self.fields)
                except (KeyError, TypeError, ValueError) as e:
                    raise ValueError(f"{source}: invalid scenario plan field {e}") from e
                expected[group, values] += 1
            a, b = expected.keys(), self.counts.keys()
            report["plan"] = {
                "expected": len(a),
                "matched": len(a & b),
                "missing": len(a - b),
                "unexpected": len(b - a),
                "trials": expected.total(),
                "missing_trials": (expected - self.counts).total(),
                "extra_trials": (self.counts - expected).total(),
            }
        else:
            if type(repeats) is not int or repeats < 1:
                raise ValueError("--repeats requires a positive integer")
            if self.unknown:
                raise ValueError("--repeats requires scenario labels on all rows")
            report["expected_repeats"] = repeats
            expected = Counter({k: repeats for k in self.counts})
        # A missing label has no repeat requirement unless it was explicitly planned.
        previous = prior.counts if prior is not None and not prior.unknown else None
        keys = expected.keys() | self.counts.keys()
        if previous and plan is not None:
            keys.update(previous)
        for key in sorted(keys, key=json.dumps):
            wanted, seen = expected[key], self.counts[key]
            old = previous[key] if previous is not None else None
            if plan is None and not old:
                old = None
            if wanted != seen:
                add(*_violation(key, wanted, seen), inherited=old == seen)
            elif old is not None and old != wanted:
                repaired.append(_violation(key, wanted, old))

    def label(self, key):
        return self.by_case[key][1] if key in self.by_case else None

    def pair_issue(self, prior, key):
        a, b = prior.by_case.get(key), self.by_case.get(key)
        if a == b:
            return None
        if b is None:
            return "scenario_label_lost"
        return "scenario_unverified" if a is None else "scenario_changed"

    def report(self, prior, paired):
        result = {
            "fields": self.fields or sorted(self.sources),
            "unique": len(self.counts) if self.counts else None,
            "repeats": self.counts.total() - len(self.counts) if self.counts else None,
            "unknown": self.unknown,
        }
        if prior is not None:
            complete = not self.unknown and not prior.unknown
            a, b = prior.counts.keys(), self.counts.keys()
            result.update(
                baseline_unique=len(a) if a else None,
                baseline_unknown=prior.unknown,
                shared=len(a & b) if complete else None,
                baseline_only=len(a - b) if complete else None,
                candidate_only=len(b - a) if complete else None,
                mismatched_pairs=sum(
                    self.pair_issue(prior, k) == "scenario_changed" for k in paired
                ),
                unverified_pairs=sum(
                    k not in self.by_case or k not in prior.by_case for k in paired
                ),
            )
            result["matching_pairs"] = (
                len(paired) - result["mismatched_pairs"] - result["unverified_pairs"]
            )
        return result


def _violation(key, wanted, seen):
    code = "scenario_count"
    if not wanted:
        code = "unexpected_scenario"
    elif not seen:
        code = "missing_scenario"
    return code, json.dumps(key, ensure_ascii=False), f"expected {wanted}, recorded {seen}"


def scenario_lines(data, *, show_pairs=True):
    if data["unique"] is None:
        yield "Scenarios · unknown (no starting labels recorded or selected)"
    else:
        yield (
            f"Scenarios · {data['unique']} distinct · {data['repeats']} repeats · "
            f"{data['unknown']} unverified · " + _code(", ".join(data["fields"]))
        )
    if data.get("shared") is not None:
        yield (
            f"Scenario overlap · {data['baseline_unique']} baseline · {data['shared']} shared · {data['baseline_only']} baseline only"
            f" · {data['candidate_only']} candidate only"
        )
    elif "shared" in data:
        yield "Scenario overlap · unknown (incomplete starting labels)"
    if show_pairs and (data.get("mismatched_pairs") or data.get("unverified_pairs")):
        yield (
            f"Scenario checks on trial pairs · {data['mismatched_pairs']} changed · "
            f"{data['unverified_pairs']} unverified"
        )
    if "expected_repeats" in data:
        yield f"Required trials per observed scenario · {data['expected_repeats']}"
    if "plan" in data:
        p = data["plan"]
        yield (
            f"Scenario plan · {p['matched']}/{p['expected']} labels · {p['missing']} missing"
            f" · {p['unexpected']} unexpected · {p['trials']} trials expected"
        )
        yield (
            f"Trial counts by scenario · {p['missing_trials']} short · {p['extra_trials']} extra"
        )
