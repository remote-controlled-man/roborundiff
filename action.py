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
    if mode not in ("replay", "check") or not paths[0]:
        raise ValueError("Provide a run and choose replay or check")
    args = [mode, "--markdown"]
    baseline = os.getenv("RRD_BASELINE")
    integrity = os.getenv("RRD_INTEGRITY") or "false"
    if integrity not in ("true", "false"):
        raise ValueError("integrity must be true or false")
    if baseline:
        if mode != "check":
            raise ValueError("baseline requires check mode")
        paths.insert(0, baseline)
    if integrity == "true":
        if not baseline:
            raise ValueError("integrity requires a baseline")
        args.append("--integrity")
    for key in ("snapshot", "meta", "expect", "task", "model", "baseline-model", "candidate-model"):
        value = os.getenv("RRD_" + key.upper().replace("-", "_"))
        if value:
            if key != "meta" and (key == "snapshot") != (mode == "replay"):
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
