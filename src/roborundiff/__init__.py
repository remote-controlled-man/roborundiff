"""Compare logged robot evaluations offline."""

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
