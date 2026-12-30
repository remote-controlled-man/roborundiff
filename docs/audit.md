# Audit robot evaluation evidence on each PR

Use `audit` when the output may change and you need to know **which evidence disappeared**. Use `replay` when every recorded fact in a small fixture should stay the same. Both run locally with Python 3.11+.

## Choose what blocks a pull request

**Would you accept a complete run if a different trial failed?** If yes, start with the plan alone. If every previous win must hold, add a baseline from the same evaluation protocol.

Try this in an empty directory. The schedule lists two starts. Each policy succeeds once.

```sh
printf 'task,init\ndrawer,0\ncup,1\n' > starts.csv
printf 'task,init,won\ndrawer,0,1\ncup,1,0\n' > previous.csv
printf 'task,init,won\ndrawer,0,0\ncup,1,1\n' > episodes.csv
```

**1. Check evaluation integrity only.** Use this for policy comparisons where outcomes can vary.

```sh
roborundiff audit episodes.csv --plan starts.csv --id task,init --success won
```

Expect `PASS` (exit 0). Both trials have a valid result. Dropping the cup trial would block even if both runs omitted it. A duplicate ID makes the input invalid. The audit still checks supported evidence such as explicit claims. A pass here says nothing about whether performance changed.

**2. Also block per-trial performance regressions.** Use this when a previous success becoming a failure should stop the PR.

```sh
roborundiff audit episodes.csv --plan starts.csv --id task,init --success won --baseline previous.csv
```

Expect `BLOCK` (exit 1) with `regression` for drawer at start 0. Success on the cup trial cannot cancel it. Check how many outcomes were compared. If only the candidate ran a planned trial, it counts toward coverage but has no earlier outcome to compare. A single changed outcome cannot establish a drop in the policy's expected success rate.

**No independent schedule yet?** A reviewed, complete CSV or JSONL result can supply IDs via `--plan previous.csv`. Its scores are ignored in that role. Both this shortcut and a baseline alone miss shared omissions. With just one result and no reference, `audit` can flag duplicate IDs but coverage stays unknown.

For [CSV and JSONL](tables.md), include a stable replicate ID for intentional repeats. Use `--group-by` only when adding new experiment groups is allowed. [Use the same choice in pytest or GitHub Actions](#pytest-and-github-actions).

[Check scenario coverage separately from trial IDs](scenarios.md) or [set a minimum for verified outcome pairs](scenarios.md#require-enough-comparable-pairs).

## Compare runs under the same protocol

Use `--protocol` when you expect a reproduction. For example, seed 98 might refer to the same environment in two experiments trained for 20,000 and 150,000 steps. The success change is useful when comparing budgets. For a reproduction, require equal training steps.

```sh
printf '# {"config":{"flow":{"train":{"steps":20000}}}}\nseed,success\n98,1\n' > early.csv
printf '# {"config":{"flow":{"train":{"steps":150000}}}}\nseed,success\n98,0\n' > late.csv
roborundiff audit late.csv --baseline early.csv --id seed --protocol @config.flow.train.steps
```

This reports `protocol_changed`, skips that pair and exits 1. Omit `--protocol` for an intentional budget comparison. You will see the observed success-to-failure change. A baseline with zero comparable outcomes always carries a limitation. If the run would otherwise pass, zero pairs trigger a warning (exit 0), or a block (exit 1) with `--protocol`.

- Use CSV columns such as `--protocol mode,perturb_kind,perturb_strength`, dotted JSONL paths such as `--protocol protocol.suite,protocol.num_steps_wait`, or fields already available in native episode conditions. With CSV, `@` reads a single leading `# {…}` JSON comment per file. CSV cells compare as strings, including their formatting. JSON scalars compare by type and value.
- A missing, empty, ambiguous or nonscalar required field is invalid input (exit 2). Use a baseline and list only the fields that must stay fixed. The checker cannot infer intent, numeric tolerance, model provenance or the right key for a repeated start.
- `scope.protocol_fields` lists the selected fields. `scope.protocol_skipped` counts excluded pairs once, even if several fields change. `scope.outcome_pairs` counts actual comparisons. Findings include both row references. A header field applies to all rows in that file. A separate [minimum pair coverage](scenarios.md#require-enough-comparable-pairs) requires evidence of matching scenario labels.
- With `assert_audit`, use `protocol=["mode", "perturb_kind"]` alongside `baseline` and `columns={"id": ["seed"]}`. The GitHub Action accepts `protocol` in audit mode.

## Verify final assess receipts

For local RoboTwin Parquet exports, install the parquet extra. Use the matching metadata from the same evaluation revision. The following command also checks receipts already present in the final direct `assess` output.

```sh
roborundiff audit candidate/data --model agent --meta candidate/meta \
  --baseline prior/data --baseline-meta prior/meta --json
```

`--baseline-meta` defaults to `--meta` for a shared archive. Use separate directories for separate exports. Python accepts `meta` and `baseline_meta`. The GitHub Action uses `meta` and `baseline-meta` and requires DuckDB in its Python environment.

Each matching `<shard>.jsonl.gz` is joined by episode ID. Checks include attempt, task, seed, initial state, evaluator result, terminal request, observation ID and both acknowledgment records. Contradictory or ambiguous matches invalidate the input (exit 2). Missing matches keep an existing inline verdict or leave an empty response unverified. When metadata was requested, incomplete confirmation adds a warning. An existing conflict can still block the run.

Inspect `scope.receipts` for per-side counts, file names, row references and status. A confirmed or recovered receipt can carry an explicit unknown verdict. Calls outside a final direct `assess` are outside this check. Agreement across files cannot verify physical success or prove who produced the records. The audit never downloads missing files.

## Start with the evaluation schedule

[Define expected IDs from the test configuration](native-audit.md) before the evaluator writes any results. A matrix works directly with `--plan` or `assert_audit`. [Read the seven-project results](validation-0.6.md) for a case where a complete run looked like a regression.

### Use an existing list of trials

If your scheduler exports CSV or JSONL, each row can specify one expected combination. For example, given a list with columns `policy,start_pose_id`, the following command checks the corresponding columns in a scored result. It keeps the policy and pose from each row together.

```sh
roborundiff audit results.csv --plan starts.csv --id policy,start_pose_id
```

For repeat use, freeze the same rows and mapping into a new reviewable TOML file.

```sh
roborundiff plan --from-ids starts.csv --id policy,start_pose_id --out planned.toml
roborundiff audit results.csv --plan planned.toml
```

Only identities are read from these lists. Add `--success won` if the **result** records outcomes under `won`. Results still require valid decisions. Use the same identity column names on both sides, including any group columns. Keep the list separate from both result directories. A copied result cannot prove what was planned. Use a matrix only for an intended Cartesian product. For nested protocols, first export the intended rows. In Python pass `plan="starts.csv", columns={"id": ["policy", "start_pose_id"]}` to `assert_audit`. The audit Action accepts the same plan path and `id` mapping.

## Start with one trusted run

Run your evaluator, review the expected scenario IDs and save them once. You can also write the TOML before evaluation. Keep one plan per suite. Always pass the plan explicitly.

```sh
roborundiff plan runs/base --out roborundiff.toml
roborundiff audit runs/current --plan roborundiff.toml
```

Add `--baseline runs/base` to the audit to compare outcomes as well. `plan` refuses to overwrite a file. It records IDs and explicit `--task` or `--model` selectors. Pass `--meta` again if you need local RoboTwin receipts. A single anonymous LeRobot run needs `--task` unless its sidecar identifies the task. Use the same exporter, selectors and task on both sides.

- **With a case list**, missing or extra IDs block even if both outputs contain the same mistake. Never regenerate the list from the PR output.
- **With a baseline**, the same rules run on both inputs. Without a case list, the parent supplies the expected IDs. Losing the same case on both sides is invisible in that mode. For partial LeRobot baselines, restored IDs can fill unknown slots within the same task.
- **Without a baseline**, the audit checks current evidence including all confirmed claim conflicts. It makes no claim about prior outcomes. A plan alone suits variable policy results. Use separate plans for controllers that intentionally cover different tasks.

For a five-second check from a source checkout, run the following command. It uses the same fixture on both sides to illustrate an inherited conflict. In CI, use a trusted parent artifact and freshly generated output.

```sh
roborundiff audit tests/robot --plan tests/robot.toml --baseline tests/robot
```

```text
RoboRunDiff audit · WARN · 4 episodes · 4 paired
0 blocking · 1 warning · 1 inherited · 0 resolved · 0 new
4 recorded · 4 unique · 0 duplicates
Coverage vs plan · 4/4 identities · 0 missing · 0 unexpected
Plan · `robot.toml`
Outcome comparison · 4 pairs vs `robot`
Required fields · `claim, conditions.model`
- warn · inherited · conflict · `shake_bottle-randomized-013` · `claim` · `episodes.jsonl:3 (eval-0009 / event 28 / o16)` · claim=success, evaluator=failure
```

## Require evidence

Add only the fields your project promises. In a LeRobot test where the evaluator records a custom `metrics.probe` and only one environment should save a recording, this plan catches a missing metric or an unexpected second directory.

```toml
version = 1
task = "counting"
require = ["metrics.probe"]
files = ["recordings/env_0/meta/info.json"]

[directories]
recordings = ["env_0"]
```

For NPZ trajectories, add a table like this to the plan for that suite.

```toml
[npz]
"transitions/baseline" = ["action_chunk", "episode_success"]
"transitions/world_model" = ["action_chunk", "episode_success"]
```

| Key | Meaning |
| --- | --- |
| `cases` | Exact unique IDs. Copy from `plan` to preserve native identity encoding. |
| `require` | Dotted paths on normalized episodes or raw episode objects. Use `claim` for an explicit success or failure, `conditions.playbook_sha256` for a recorded hash. Missing, null, blank and empty values fail. Zero and false count as evidence. |
| `files` | Nonempty regular files. Use this for specific archives that must exist. |
| `directories` | Exact immediate subdirectory names. Other regular files are ignored. |
| `npz` | At least one direct `.npz` child per listed folder. Every archive needs each named nonempty `.npy` member. Only ZIP metadata is checked. There is no array deserialization, shape or value validation. |

Paths start at the run directory or the input file's parent. Use relative paths with forward slashes. Symlink components, absolute paths and traversal are rejected for artifact rules. Pass a specific episode file if the directory contains unrelated JSON. For example, run `roborundiff audit runs/current/eval_info.json --plan roborundiff.toml`. The plan needs `version = 1` and at least one check. Unknown keys and empty lists are errors.

## LeRobot success rates

Run `roborundiff audit eval_info.json` on a multi-task export. For a single-task file, supply the actual task, such as `--task pusht`. Consider an eight-episode run with four successes and a stale overall percentage. The report includes these lines.

```text
Overall · 4/8 succeeded
- warn · pc_success_mismatch · `overall.pc_success` · `eval_info.json` · reported 99% · computed 50% · 49 pp
```

Each warning names one field. In JSON, `reported` and `computed` are percentages, and `difference_pp` is the absolute gap in percentage points. A malformed or out-of-range value gives `invalid_pc_success`. Either warning alone exits 0. A count that disagrees with the episodes or an inconsistent [CI metrics file](formats.md#native-inputs) still exits 2.

- The audit checks `aggregated.pc_success` on single-task exports. On multi-task exports it checks percentages in `per_task`, matching `per_group` entries and `overall`. It uses the [combined episode outcomes](https://github.com/huggingface/lerobot/blob/bba596a450a12705ae1641bd7e42354af137d54f/src/lerobot/scripts/lerobot_eval.py#L1255-L1278), so one win in one task and zero wins in three episodes of another task give 25%.
- A rate requires complete `per_episode` outcomes for that scope. A missing task breakdown or a group with no matching trials or a different declared size leaves the affected rate unverified. Check `scope.unverified_rates` when present. The audit does not check confidence intervals, model cards or custom averaging schemes.
- The comparison allows half a unit of the reported decimal precision, including ties. A third can be written as 33, 33.3 or 33.33. JSON numbers lose trailing zeros, so 499/500 is consistent with a rounded 100. Small differences inside that tolerance cannot be distinguished from rounding.

## Read the result

JSON `scope` records the plan, baseline, identity columns, binary outcome, applicable rules and limits. `outcome_pairs` excludes smoke pairs. The audit also skips outcomes when recorded labels change or only one side has a label. Losing a usable baseline label blocks with `scenario_label_lost`. The scenario plan filename appears in `scope.scenario_plan`. `lerobot_checks` lists checks performed where the fields are present in the candidate. A missing baseline ID that could belong to an anonymous row in the same task retains its blocking `missing_case` code with `identity_unverified: true`. The summary reports it as unverified and `coverage.missing` stays null.

See [case coverage and duplicate locations](tables.md#what-the-audit-can-establish) for the JSON `coverage` counts. An invalid candidate with repeated IDs can still report other coverage findings.

| Status | Exit | Interpretation |
| --- | --- | --- |
| `pass` | 0 | No current findings under the supplied rules. |
| `warn` | 0 | Advisories such as inherited findings, changed conditions, first-observed conflicts, LeRobot percentages, smoke limits or missing pairing evidence. |
| `block` | 1 | Case list violation, lost coverage, newly missing required evidence, confirmed conflict, lost explicit claim or success → failure. |
| `invalid` | 2 | Malformed plan, unreadable run, inconsistent totals, ambiguous IDs or corrupt archive directory. |

`--markdown` shows up to 20 examples with blocking findings first. `--json` returns all `findings` with `code`, `severity`, `case_id` (or affected path or task), `field`, `source` and `inherited`. Counts are per finding. Two changed conditions on one case yield two warnings. `paired` counts unambiguous shared IDs and is null without a parent. `unpaired` counts current rows lacking a stable identity. With a baseline, `new` counts findings that are not inherited. It is null otherwise. `resolved_findings` identifies the subject, code and field behind each resolution. The summary shows up to ten resolutions. With stable identities on both sides, a restored planned ID counts as a resolution even when its outcome is failure. An inherited case-list violation still blocks. Anonymous results under a case list produce a blocking `unplanned_unpaired` with `unverified_ids`. It cannot establish which cases were skipped.

An explicit success claim against evaluator failure is a conflict. `scope.unknown_claims` counts explicit `unknown` values among identified rows when IDs are unique. These values give no verdict. If a paired failed parent had no explicit claim, the conflict is first-observed and advisory. With a baseline, losing an explicit claim blocks even if a termination reason is available. Use `check --integrity` for a different policy on explained losses. Conditions alone are advisory. They cannot establish causation or cancel other findings.

A LeRobot `seed: null` or a validated boolean `successes` list without `per_episode` gives a task-level warning. There is no pairing by position. For unpairable rows, a required field is checked by task. `affected` counts missing values. An increase blocks, while a stable count cannot reveal which individual row changed. A required case list still needs identifiable rows. Losing previously identifiable cases blocks. Smoke runs skip outcome regressions. Keep producer tests enabled, since no output audit can detect a crash that left stale files behind.

## pytest and GitHub Actions

Generate fresh results before the check. The examples below use the [two-trial files](#choose-what-blocks-a-pull-request) and check integrity only. To block regressions too, restore a trusted `previous.csv` and uncomment the baseline line in your chosen integration.

Install `python -m pip install 'roborundiff[pytest]'`. The assertion returns the JSON-compatible result, raises `AssertionError` for blocking or invalid input and emits `UserWarning` for advisories. A pytest configuration that promotes warnings to errors also promotes these advisories.

```python
from roborundiff import assert_audit


def test_robot_evidence():
    assert_audit(
        "episodes.csv",
        plan="starts.csv",
        columns={"id": ["task", "init"], "success": "won"},
        # baseline="previous.csv",
    )
```

In a read-only job with Python 3.11+ after checkout, keep the reviewed schedule separate from the current output. The Action uses the CLI exit codes and writes a job summary.

```yaml
- uses: remote-controlled-man/roborundiff@v0.9.0
  with:
    mode: audit
    run: episodes.csv
    id: task,init
    success: won
    plan: starts.csv
    # baseline: previous.csv
```

## What we tested

The following pilot covers 0.5.0. See the [0.6.0 follow-up](validation-0.6.md) for the larger comparison.

We replayed 12 selected changes against their direct parents on CPU. The 22 distinct source revisions include two extra tip checks. We ran each project's relevant tests alone and again with the assertion. These are local integrations. No model, robot or full benchmark ran.

| Project | Changes | Evidence held fixed |
| --- | --- | --- |
| LeRobot | [a1caad5](https://github.com/huggingface/lerobot/commit/a1caad57c5e2cf0940ae75850519462c338dbda5), [8ec1a47](https://github.com/huggingface/lerobot/commit/8ec1a474da5f3f90a670d9343386995ec9f81264), [c15b815](https://github.com/huggingface/lerobot/commit/c15b8159ecfeade583825498901b61a432f0eb01), [be0caf6](https://github.com/huggingface/lerobot/commit/be0caf614a60ee92cf9bd05f4e843ba910e7da5c), [8912ef5](https://github.com/huggingface/lerobot/commit/8912ef53d00283fb39fcceeeda51c014ad547f6a), [e73a548](https://github.com/huggingface/lerobot/commit/e73a5481ac7ce4f76003420b225ca33ae963f3f4) | [500 public PushT outcomes](workflows.md#replay-pusht) through the real aggregation code, with and without a synthetic metric. |
| RobotUse | [4985d4b](https://github.com/robotuse-team/RobotUse/commit/4985d4b055587a89534aca862ad97c80882865be), [cb82867](https://github.com/robotuse-team/RobotUse/commit/cb82867b159349a10e1152550a4873b2e32e44dd), [ab740d1](https://github.com/robotuse-team/RobotUse/commit/ab740d1cd6754a1c5c539bb122004c12f85627ea) | Real configuration and episode writer with three fixed finishes and test doubles for the agent and environment. |
| OpenPI LIBERO reproduction | [2dd8d42](https://github.com/Jinfeng50/openpi-libero-reproduction/commit/2dd8d42dd6ef7b8fe17e025fbb8c3e65d12da1c9), [06bc02e](https://github.com/Jinfeng50/openpi-libero-reproduction/commit/06bc02eba2d68ab4257b5acd3b450533afdc7ef4), [ee13540](https://github.com/Jinfeng50/openpi-libero-reproduction/commit/ee13540b841a17716fd1d9c390cf39501bb28bf9) | Four fixture outcomes per controller through a third-party project's NPZ writer and paired analysis. |

On the nine changes with comparable parents and no unexpected loss of the original required facts, both workflows had **0/9 false blocks**. Two of the 12 changes would fail strict 0.4.0 replay because of existing LeRobot gaps. Parent-aware 0.5.0 audit warned on both. The third incomplete parent gained coverage. Strict replay remains strict. The RobotUse exporter now surfaces a playbook change in all three cases as an advisory. Unrecorded GPU selection remains outside its scope.

| Separate controls | 0.4.0 | 0.5.0 with the stated plan |
| --- | --- | --- |
| Both controllers omit the same episode, or both substitute a different seed | A reviewed snapshot caught both. Count alone missed the swap. | An ID-only plan blocked both without freezing outcomes. Omitting the shared episode changed 2/4 vs 2/4 to 2/3 vs 1/3. |
| One explicit failure becomes unknown or becomes a success claim against failure | Both detected | Both detected |
| Remove the synthetic metric from 500 episodes | Replay passed | `require` flagged all 500. |
| Backport the recording test from `e73a548` | Same outcomes before and after | `directories` flagged the extra `env_1` before the fix and passed after it. |
| Four valid unseeded recording tests | Strict check returned 2 on all four | Audit warned on all four. No pairs invented. |
| Four retired fields in eight NPZs | Outcome projection passed | An optional requirement flagged 32 missing members. The removal was intentional. Keep retired fields out of the plan. |

These are targeted examples with related revisions. They do not estimate a population false positive rate, precision or recall. No new upstream regression was confirmed. The plans check declared evidence only.
