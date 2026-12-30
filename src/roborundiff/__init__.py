"""Compare logged robot evaluations offline."""

import warnings

from .audit import audit as _audit
from .audit import summary as _summary
from .replay import replay as _replay


def assert_replay(run, *, snapshot=None, meta=None):
    """Fail a test if the current run differs from reviewed evidence or cannot be read."""
    __tracebackhide__ = True
    try:
        changed, message = _replay(run, snapshot, meta=meta)
    except (ValueError, OSError) as error:
        raise AssertionError(f"Invalid replay: {error}") from error
    if changed:
        raise AssertionError(message)


def assert_audit(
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
    """Fail on invalid evidence or blocking findings. Return the full audit for inspection."""
    __tracebackhide__ = True
    try:
        result = _audit(
            run,
            plan=plan,
            baseline=baseline,
            task=task,
            model=model,
            meta=meta,
            baseline_meta=baseline_meta,
            format=format,
            seed=seed,
            columns=columns,
            scenario=scenario,
            repeats=repeats,
            scenario_plan=scenario_plan,
            min_pair_coverage=min_pair_coverage,
            protocol=protocol,
        )
    except (ValueError, OSError) as error:
        raise AssertionError(f"Invalid audit: {error}") from error
    if result["blocking"]:
        raise AssertionError(_summary(result))
    if result["warnings"]:
        warnings.warn(_summary(result), UserWarning, stacklevel=2)
    return result


def assert_reconcile(run, *, plan=None):
    """Check the paired report against both controllers' transition archives."""
    from .reconcile import reconcile, reconciliation_summary

    __tracebackhide__ = True
    try:
        result = reconcile(run, plan=plan)
    except (ValueError, OSError) as error:
        raise AssertionError(f"Invalid reconciliation: {error}") from error
    if result["blocking"]:
        raise AssertionError(reconciliation_summary(result))
    return result
