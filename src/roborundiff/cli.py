"""The command line owns exit codes. The comparison stays independent of CI policy."""

import argparse
import json
import sys
import webbrowser
from pathlib import Path

from .adapters import FORMATS
from .audit import audit, summary
from .compare import compare, inspect_run
from .demo import demo
from .plan import write_plan
from .read import read_run
from .reconcile import reconcile, reconciliation_summary
from .replay import record, replay
from .report import console, markdown, markdown_error, single_review, write_review

DEFAULT = Path("roborundiff-report")
GATES = {
    "regression": "regressions",
    "new-conflict": "new_conflicts",
    "claim-loss": "claim_losses",
    "unexplained-claim-loss": "unexplained_claim_losses",
    "first-observed-conflict": "first_observed_conflicts",
}


def _parser():
    parser = argparse.ArgumentParser(
        prog="roborundiff", description="Check one robot evaluation or compare two runs offline."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    inputs = argparse.ArgumentParser(add_help=False)
    inputs.add_argument("baseline", type=Path)
    inputs.add_argument(
        "--meta",
        type=Path,
        help="Local RoboTwin meta directory for empty assessment receipts",
    )
    inputs.add_argument(
        "--baseline-model", help="RoboTwin baseline model in a shared evaluation split"
    )
    inputs.add_argument(
        "--candidate-model", help="RoboTwin candidate model in a shared evaluation split"
    )
    inputs.add_argument(
        "--max-calls", type=int, help="Also count successes within this per-episode call limit"
    )
    inputs.add_argument("--task", help="Task identity for anonymous single-task LeRobot files")
    check = commands.add_parser(
        "check",
        parents=[inputs],
        help="Check one run or review regressions, new conflicts and lost claims",
    )
    check.add_argument("candidate", nargs="?", type=Path)
    check.add_argument(
        "--integrity",
        action="store_true",
        help="Treat benchmark success and budget endings as advisory causes of lost claims",
    )
    check.add_argument("--model", help="RoboTwin model for one run")
    check.add_argument("--markdown", action="store_true", help="Print a Markdown job summary")
    check.add_argument("--expect", type=int, help="Require this many episodes or matched pairs")
    check.set_defaults(fail_on=["regression", "new-conflict", "claim-loss"], out=None)
    plan = commands.add_parser("plan", help="Save expected case IDs without freezing outcomes")
    plan.add_argument("--out", type=Path, default=Path("roborundiff.toml"))
    scan = commands.add_parser("audit", help="Flag new evidence gaps and report existing issues")
    scan.add_argument(
        "--baseline-meta",
        type=Path,
        help="Separate RoboTwin metadata for the baseline (defaults to --meta)",
    )
    scan.add_argument("--baseline", type=Path, help="Trusted parent output for this same suite")
    scan.add_argument(
        "--plan", type=Path, help="Reviewed TOML plan or independent CSV/JSONL rows with --id"
    )
    scan.add_argument(
        "--protocol", help="Require matching conditions for paired trials (comma-separated fields)"
    )
    scan.add_argument("--scenario", help="Scenario columns within each group, comma separated")
    scan.add_argument(
        "--scenario-plan",
        type=Path,
        help="CSV/JSONL planned scenario occurrences, one row per trial",
    )
    scan.add_argument("--repeats", type=int, help="Require this many trials per observed scenario")
    scan.add_argument(
        "--min-pair-coverage",
        type=int,
        metavar="PERCENT",
        help="Require 1–100 percent of baseline trials compared with matching scenario labels",
    )
    scan.add_argument("--format", choices=FORMATS)
    scan.add_argument("--seed", type=int, help="Actual OpenPI client seed")
    paired = commands.add_parser(
        "reconcile", help="Verify paired controller reports against transition archives"
    )
    paired.add_argument("run", type=Path)
    paired.add_argument("--plan", type=Path)
    for cmd in (scan, paired):
        display = cmd.add_mutually_exclusive_group()
        display.add_argument("--markdown", action="store_true")
        display.add_argument("--json", action="store_true")
    source = plan.add_mutually_exclusive_group(required=True)
    source.add_argument("run", nargs="?", type=Path)
    source.add_argument(
        "--from-ids", type=Path, help="Freeze CSV/JSONL identity rows without scores"
    )
    source.add_argument("--config", type=Path, help="Expand a TOML evaluation matrix")
    scan.add_argument("run", type=Path)
    for cmd in (plan, scan):
        cmd.add_argument("--id", help="CSV or JSONL identity columns, comma separated")
        cmd.add_argument("--success", help="Outcome column for --id (default success)")
        cmd.add_argument(
            "--group-by", help="Experiment columns for --id. Allow new baseline groups"
        )
        cmd.add_argument("--task", help="Task for anonymous LeRobot files")
        cmd.add_argument("--model", help="RoboTwin model")
        cmd.add_argument(
            "--meta",
            type=Path,
            help="Local RoboTwin metadata. Audit checks final assess receipts and can recover empty responses.",
        )
    save = commands.add_parser("record", help="Save expected evidence for offline replay")
    save.add_argument("run", type=Path)
    save.add_argument("--out", type=Path, help="New snapshot file (default RUN.rrd.json)")
    save.add_argument("--task", help="Task for anonymous LeRobot episodes")
    save.add_argument("--model", help="RoboTwin model")
    save.add_argument("--meta", type=Path, help="Local RoboTwin metadata")
    play = commands.add_parser("replay", help="Test current evidence against a reviewed snapshot")
    play.add_argument("run", type=Path)
    play.add_argument("--snapshot", type=Path, help="Expected evidence (default RUN.rrd.json)")
    play.add_argument("--meta", type=Path, help="Local RoboTwin metadata")
    play.add_argument("--markdown", action="store_true", help="Print a Markdown job summary")
    diff = commands.add_parser("diff", parents=[inputs], help="Compare local files or directories")
    diff.add_argument("candidate", type=Path)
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
        if args.command in ("plan", "audit"):
            columns = {}
            if args.id is not None:
                columns["id"] = [name.strip() for name in args.id.split(",")]
            if args.success is not None:
                columns["success"] = args.success
            if args.group_by is not None:
                columns["group_by"] = [name.strip() for name in args.group_by.split(",")]
        if args.command == "plan":
            print(
                write_plan(
                    args.run,
                    args.out,
                    config=args.config,
                    from_ids=args.from_ids,
                    columns=columns or None,
                    task=args.task,
                    model=args.model,
                    meta=args.meta,
                )
            )
            return 0
        if args.command == "reconcile":
            result = reconcile(args.run, plan=args.plan)
            print(
                json.dumps(result, ensure_ascii=False)
                if args.json
                else reconciliation_summary(result, args.markdown)
            )
            return int(result["status"] == "block")
        if args.command == "audit":
            result = audit(
                args.run,
                columns=columns or None,
                repeats=args.repeats,
                min_pair_coverage=args.min_pair_coverage,
                baseline_meta=args.baseline_meta,
                protocol=[f.strip() for f in args.protocol.split(",")]
                if args.protocol is not None
                else None,
                scenario_plan=args.scenario_plan,
                scenario=[x.strip() for x in args.scenario.split(",")]
                if args.scenario is not None
                else None,
                plan=args.plan,
                format=args.format,
                seed=args.seed,
                baseline=args.baseline,
                task=args.task,
                model=args.model,
                meta=args.meta,
            )
            print(
                json.dumps(result, ensure_ascii=False)
                if args.json
                else summary(result, args.markdown)
            )
            if result["status"] == "invalid":
                print(f"roborundiff: {result['error']}", file=sys.stderr)
                return 2
            return int(result["status"] == "block")
        if args.command == "record":
            print(record(args.run, args.out, model=args.model, task=args.task, meta=args.meta))
            return 0
        if args.command == "replay":
            changed, message = replay(
                args.run, args.snapshot, meta=args.meta, markdown=args.markdown
            )
            print(message)
            return int(changed)
        if args.out and args.out.exists():
            raise ValueError(f"{args.out} exists, choose a fresh --out directory")
        if args.command == "check" and args.candidate is None:
            if args.baseline_model or args.candidate_model or args.max_calls is not None:
                raise ValueError("use --model for one run. --max-calls needs two runs")
            result = inspect_run(
                read_run(args.baseline, args.model, task=args.task, meta=args.meta)
            )
            print(single_review(result, args.markdown))
            if args.expect is not None and result["episodes"] != args.expect:
                raise ValueError(f"expected {args.expect} episodes, found {result['episodes']}")
            return int(bool(result["conflicts"]))
        if args.command == "check" and args.integrity:
            args.fail_on = ["regression", "new-conflict", "unexplained-claim-loss"]
        if args.command == "check" and args.model:
            raise ValueError("use --baseline-model and --candidate-model for two runs")
        if args.command == "demo":
            review = demo(args.example)
        else:
            review = compare(
                read_run(args.baseline, args.baseline_model, task=args.task, meta=args.meta),
                read_run(args.candidate, args.candidate_model, task=args.task, meta=args.meta),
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
        if args.command in ("audit", "reconcile") and args.json:
            print(json.dumps({"status": "invalid", "error": str(e)}))
        if args.command in ("check", "replay", "audit", "reconcile") and args.markdown:
            print(markdown_error(e))
        print(f"roborundiff: {e}", file=sys.stderr)
        return 2
