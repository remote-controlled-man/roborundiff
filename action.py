"""GitHub Action entry point. Use the action revision, independent of the caller's checkout."""

import contextlib
import io
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from roborundiff.cli import main
from roborundiff.report import markdown_error


def arguments():
    mode = os.environ["RRD_MODE"]
    paths = [os.environ["RRD_RUN"]]
    if mode not in ("replay", "check", "audit", "reconcile") or not paths[0]:
        raise ValueError("Provide a run and choose replay, audit, reconcile or check")
    args = [mode, "--markdown"]
    baseline = os.getenv("RRD_BASELINE")
    integrity = os.getenv("RRD_INTEGRITY") or "false"
    if integrity not in ("true", "false"):
        raise ValueError("integrity must be true or false")
    if baseline:
        if mode == "check":
            paths.insert(0, baseline)
        elif mode == "audit":
            args.append(f"--baseline={baseline}")
        else:
            raise ValueError("baseline requires check or audit mode")
    if integrity == "true":
        if not baseline or mode != "check":
            raise ValueError("integrity requires check with a baseline")
        args.append("--integrity")
    supported = {
        "replay": {"snapshot", "meta"},
        "check": {"meta", "expect", "task", "model", "baseline-model", "candidate-model"},
        "audit": {
            "meta",
            "task",
            "model",
            "plan",
            "format",
            "seed",
            "id",
            "success",
            "group-by",
            "protocol",
            "baseline-meta",
            "scenario",
            "scenario-plan",
            "repeats",
            "min-pair-coverage",
        },
        "reconcile": {"plan"},
    }
    for key in sorted(set.union(*supported.values())):
        value = os.getenv("RRD_" + key.upper().replace("-", "_"))
        if value:
            if key not in supported[mode]:
                raise ValueError(f"{key} is not supported in {mode} mode")
            args.append(f"--{key}={value}")
    return [*args, "--", *paths]


def run():
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
        try:
            code = main(arguments())
        except (ValueError, SystemExit) as error:
            print(
                markdown_error(
                    "Check action inputs and expected count"
                    if isinstance(error, SystemExit)
                    else error
                )
            )
            code = 2
    # Log data cannot issue GitHub runner commands, including the legacy format.
    summary = output.getvalue()
    print(summary.replace("::", "∷").replace("##[", "## ["), end="")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
        stream.write(summary)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        print(f"exit-code={code}", file=stream)
    return code


if __name__ == "__main__":
    sys.exit(run())
