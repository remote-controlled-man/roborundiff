"""The command line owns exit codes. The comparison stays independent of CI policy."""

import argparse
import sys
import webbrowser
from pathlib import Path

from .compare import compare
from .demo import demo
from .read import read_run
from .report import console, markdown, markdown_error, write_review

DEFAULT = Path("roborundiff-report")
GATES = {
    "regression": "regressions",
    "new-conflict": "new_conflicts",
    "claim-loss": "claim_losses",
    "first-observed-conflict": "first_observed_conflicts",
}


def _parser():
    parser = argparse.ArgumentParser(
        prog="roborundiff", description="Compare two robot evaluations offline."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    inputs = argparse.ArgumentParser(add_help=False)
    inputs.add_argument("baseline", type=Path)
    inputs.add_argument("candidate", type=Path)
    inputs.add_argument(
        "--baseline-model", help="RoboTwin baseline model in a shared evaluation split"
    )
    inputs.add_argument(
        "--candidate-model", help="RoboTwin candidate model in a shared evaluation split"
    )
    inputs.add_argument(
        "--max-calls", type=int, help="Also count successes within this per-episode call limit"
    )
    inputs.add_argument(
        "--task", help="Shared task for two anonymous single-task LeRobot evaluations"
    )
    check = commands.add_parser(
        "check",
        parents=[inputs],
        help="Check for regressions, new conflicts and lost claims without writing files",
    )
    check.add_argument("--markdown", action="store_true", help="Print a Markdown job summary")
    check.add_argument(
        "--expect", type=int, help="Require this exact number of pairs in the fixed suite"
    )
    check.set_defaults(fail_on=["regression", "new-conflict", "claim-loss"], out=None)
    diff = commands.add_parser("diff", parents=[inputs], help="Compare local files or directories")
    diff.add_argument(
        "--fail-on",
        action="append",
        choices=tuple(GATES),
        default=[],
        help="Exit 1 for this finding. Repeat for multiple policies.",
    )
    diff.add_argument("--out", type=Path, default=DEFAULT, help="New output directory")
    sample = commands.add_parser("demo", help="Review two hand-picked cases offline")
    sample.add_argument(
        "example", nargs="?", default="claims", choices=("claims", "regression", "budget")
    )
    sample.add_argument("--out", type=Path, default=DEFAULT)
    sample.set_defaults(fail_on=[])
    report = commands.add_parser("report", help="Locate or open a saved HTML report")
    report.add_argument("directory", nargs="?", type=Path, default=DEFAULT)
    report.add_argument("--open", action="store_true", help="Open in the default browser")
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        if args.command == "report":
            path = (args.directory / "index.html").resolve()
            if not path.is_file():
                raise ValueError(f"no saved report at {path}")
            print(path)
            if args.open and not webbrowser.open(path.as_uri()):
                raise ValueError("could not start browser")
            return 0
        if args.out and args.out.exists():
            raise ValueError(f"{args.out} exists, choose a fresh --out directory")
        if args.command == "demo":
            review = demo(args.example)
        else:
            review = compare(
                read_run(args.baseline, args.baseline_model, task=args.task),
                read_run(args.candidate, args.candidate_model, task=args.task),
                args.max_calls,
            )
            review["labels"] = [
                args.baseline_model or args.baseline.resolve().name,
                args.candidate_model or args.candidate.resolve().name,
            ]
        review["schema_version"] = 1
        s = review["summary"]
        if args.out:
            write_review(args.out, review)
        if not args.out and args.markdown:
            print(markdown(review, saved=False), end="")
        else:
            print(console(review, details=not args.out))
        if args.out:
            print(args.out / "index.html")
        if args.command == "check" and args.expect is not None and s["matched"] != args.expect:
            warning = f"Incomplete coverage · expected {args.expect} pairs, found {s['matched']}."
            if args.markdown:
                print(f"\n**{warning}**")
            print(warning, file=sys.stderr)
            return 2
        if review["only_baseline"] or review["only_candidate"]:
            print("Incomplete coverage. Check unmatched cases.", file=sys.stderr)
            return 2
        return int(any(s[GATES[gate]] for gate in args.fail_on))
    except (ValueError, OSError, webbrowser.Error) as e:
        if args.command == "check" and args.markdown:
            print(markdown_error(e))
        print(f"roborundiff: {e}", file=sys.stderr)
        return 2
