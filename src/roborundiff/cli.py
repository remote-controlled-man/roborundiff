"""The command line owns exit codes. The comparison stays independent of CI policy."""

import argparse
import sys
import webbrowser
from pathlib import Path

from .compare import compare
from .demo import demo
from .read import read_run
from .report import write_review

DEFAULT = Path("roborundiff-report")


def _parser():
    parser = argparse.ArgumentParser(
        prog="roborundiff", description="Compare two robot evaluations offline."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    diff = commands.add_parser("diff", help="Compare local files or directories")
    diff.add_argument("baseline", type=Path)
    diff.add_argument("candidate", type=Path)
    diff.add_argument(
        "--baseline-model", help="RoboTwin baseline model in a shared evaluation split"
    )
    diff.add_argument(
        "--candidate-model", help="RoboTwin candidate model in a shared evaluation split"
    )
    diff.add_argument(
        "--max-calls", type=int, help="Also count successes within this per-episode call limit"
    )
    diff.add_argument(
        "--fail-on",
        action="append",
        choices=("regression", "new-conflict"),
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
        if args.out.exists():
            raise ValueError(f"{args.out} exists, choose a fresh --out directory")
        if args.command == "demo":
            review = demo(args.example)
        else:
            review = compare(
                read_run(args.baseline, args.baseline_model),
                read_run(args.candidate, args.candidate_model),
                args.max_calls,
            )
            review["labels"] = [
                args.baseline_model or args.baseline.resolve().name,
                args.candidate_model or args.candidate.resolve().name,
            ]
        review["schema_version"] = 1
        write_review(args.out, review)
        s = review["summary"]
        print(
            f"{s['matched']} paired · {s['regressions']} regressions · {s['gains']} gains · {s['new_conflicts']} new conflicts"
        )
        print(args.out / "index.html")
        if review["only_baseline"] or review["only_candidate"]:
            print("Incomplete coverage. See report.md for unmatched cases.", file=sys.stderr)
            return 2
        return int(
            ("regression" in args.fail_on and s["regressions"] > 0)
            or ("new-conflict" in args.fail_on and s["new_conflicts"] > 0)
        )
    except (ValueError, OSError, webbrowser.Error) as e:
        print(f"roborundiff: {e}", file=sys.stderr)
        return 2
