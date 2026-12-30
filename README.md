<h1 align="center"><img src="docs/mark.svg" width="38" height="38" align="absmiddle" alt=""> RoboRunDiff</h1>

<p align="center"><strong>Regression testing for robot agents</strong><br>
Find missing trials, repeated episodes and policy regressions in robot evaluations. Audit CSV and JSONL offline, in pytest or in GitHub Actions.</p>

<p align="center">
  <a href="https://github.com/remote-controlled-man/roborundiff/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/remote-controlled-man/roborundiff?color=0d7668&amp;label=release"></a>
  <a href="https://github.com/remote-controlled-man/roborundiff/actions/workflows/test.yml"><img alt="Tests" src="https://github.com/remote-controlled-man/roborundiff/actions/workflows/test.yml/badge.svg?branch=main"></a>
  <a href="pyproject.toml"><img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-32638a"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> · <a href="#audit-csv-and-jsonl">CSV / JSONL</a> · <a href="#audit-a-pull-request">PR audit</a> · <a href="#replay-in-pytest-and-github-actions">pytest &amp; CI</a> · <a href="docs/workflows.md">Guides</a> · <a href="docs/formats.md">Formats</a> · <a href="docs/evidence.md">Cases</a> · <a href="README.zh-CN.md">中文</a>
</p>

**Have a saved run?** [Check your file locally](#quick-start) · **No file handy?** [Solve three short evaluation puzzles in your browser](docs/challenge/README.md)

[![500 LeRobot PushT episodes. Diffusion Policy gained 124 cases and lost 88 compared with VQ-BeT. The other 288 outcomes were unchanged.](docs/pusht.svg)](docs/workflows.md#replay-pusht)

**The higher-scoring policy failed 88 cases the baseline solved.** Each mark is one [LeRobot PushT pair](docs/workflows.md#replay-pusht). The first minus sign is seed `100000`. VQ-BeT succeeded there. Diffusion Policy failed.

## Quick start

Install in a Python 3.11+ virtual environment. The audit reads saved results locally. No model, simulator or file upload required.

```bash
python -m pip install roborundiff==0.9.0
```

### Use your own file

Choose one row. Replace the path and example fields with yours. [No file yet? Run the demo](#try-the-demo).

| What did your evaluator save? | First command |
| --- | --- |
| LeRobot, with `per_task` entries containing episode results | `roborundiff audit eval_info.json` |
| Single-task LeRobot, no `per_task` field | `roborundiff audit eval_info.json --task pusht` |
| CSV or JSONL with one row per trial | `roborundiff audit episodes.csv --id task,init --success won` |
| OpenPI LIBERO client log | `roborundiff audit client.log --format openpi --seed 7` |
| RobotUse session with both `summary.json` and `verifier.json` | `roborundiff audit sessions --format robotuse` |

If LeRobot asks for `--task`, use the actual task even for one file. For OpenPI use the seed from the launch command. For tables choose columns that identify a trial, including a replicate ID for intended repeats. Omit `--success` if the verdict column is `success`. [Other formats](#check-your-own-runs)

**Adding a CI check?** [Decide when a failed trial should block the PR](#audit-csv-and-jsonl). The same run can be complete and still have a regression.

On the [public PushT export](https://huggingface.co/lerobot/vqbet_pusht/resolve/7ce0176df21f24097fec4f1d3ffbb95573eaffc3/eval_info.json), the single-task command reports these details

```text
500 recorded · 500 unique · 0 duplicates
Coverage unknown. Supply expected identities or a fully identified baseline.
LeRobot · episode_ix, seed and success
Overall · 285/500 succeeded
Checked where present · aggregated.pc_success
```

**What did PASS cover?** Each of 500 identities appeared once. The 57% success rate in the file agrees with the episode outcomes. Coverage is still unknown without an expected set. The report also names limits such as episode length and post-terminal rewards.

If 4 of 8 episodes succeeded but the file reports 99%, the [LeRobot audit](docs/audit.md#lerobot-success-rates) shows a `WARN` with a 49 percentage point gap. This warning alone leaves CI green. Use `--json` for the field names and both values.

**Would you make the same decision?** [Two exports both say 4/8](docs/challenge/README.md). See which task you would retrain first. You can check the arithmetic with standard Python.

**Robot Evaluation Clinic** · Try a recent file for up to ten minutes, including setup. No sign-up or CI change. [Tell us what changed your mind or where you got stuck](https://github.com/remote-controlled-man/roborundiff/issues/5). One sentence is enough. Keep your logs private.

### Try the demo

```bash
roborundiff demo
```

```text
2 paired · 0 regressions · 0 gains · 2 new conflicts
Claim coverage 2/2 → 2/2 · Both 2/2
roborundiff-report/index.html
```

**Why two conflicts at the same score?** Neither agent completed either shoe task. Only the candidate reported success.

```bash
roborundiff report --open
```

Select `place_shoe-randomized-016` in the report to compare [events 142 and 136](docs/evidence.md#can-an-agent-report-success-when-the-robot-failed).

![Offline RoboRunDiff report with two failed shoe tasks. The evidence pane separates the evaluator verdict, agent claim, end reason and source event.](docs/review.png)

On a remote machine, copy `roborundiff-report/` and open `index.html` locally. For another demo, choose a fresh directory with `--out`.

## Audit CSV and JSONL

Both policies won one trial out of two, but they won different trials. Should CI pass?

| What should CI check? | Flags | Result here |
| --- | --- | --- |
| **Evaluation integrity only.** Different policies may win different trials. | `--plan` | Pass. Both planned trials have valid results. |
| **Integrity and performance regressions.** Every previous win must hold. | `--plan` and `--baseline` | Block. One trial went from success to failure. |

Export `starts.csv` from the scheduler with one `task,init` pair per trial. Both result files have those columns and a `won` column (0 or 1). Pick one command.

```sh
# Check evaluation integrity only
roborundiff audit episodes.csv --plan starts.csv --id task,init --success won

# Also block per-trial regressions
roborundiff audit episodes.csv --plan starts.csv --id task,init --success won --baseline previous.csv
```

An independent plan catches a trial missing from both runs. Include a replicate ID in `--id` for intentional repeats. Use a comparable baseline. One success turning into a failure can block CI even when the overall rate improves. Estimating policy quality takes repeated evaluations.

[Run the two-trial example](docs/audit.md#choose-what-blocks-a-pull-request) · [Choose the same check in pytest and GitHub Actions](docs/audit.md#pytest-and-github-actions)

**How could 512 episodes miss 116 planned starts?** A [replay of a historical RLinf scheduler](docs/rlinf-coverage.md) covered 384 of 500 starts and counted 128 repeats. RLinf has fixed the bug. [Recount every trial with standard Python](docs/rlinf-coverage.md#recount-offline).

[When project checks catch more](docs/challenge/checks.md) · [Column mapping and group rules](docs/tables.md) · [Results across 12 projects](docs/validation-0.7.md)

### Did the same trials start from the same poses?

When workers finish out of order, a rollout number can point to a different pose. If each task and start occur once, pair by those stable fields. For a strict reproduction, require a matching label and a compared outcome for every baseline trial.

```sh
roborundiff audit current.jsonl --baseline previous.jsonl \
  --id task_idx,init_idx --scenario task_idx,init_idx --min-pair-coverage 100
```

**What if the label disappears?** In a paired LeRobot audit, losing a previously recorded `metrics.init_state_id` blocks CI even if 37 of 38 pairs still meet a 95% minimum. The audit skips that outcome. If neither side supplies labels, matching episode IDs and seeds leave the starts unverified.

[See the 8-episode reports](docs/scenarios.md#why-eight-pairs-can-give-0-coverage) · [Check a fixed protocol](docs/audit.md#compare-runs-under-the-same-protocol) · [Try a slot swap](docs/scenarios.md#when-slots-move)

## Audit a pull request

**Would you block a change that took success from 100% to 25%?** In a [Meta-World regression test](docs/validation-0.6.md), the old evaluator counted only the fastest environment's three wins. The fix counted all twelve episodes. A comparison against the old run alone flagged nine unexpected cases.

Save the evaluation schedule as `roborundiff.toml` before running the test. This example assumes the evaluator writes stable IDs such as `goal-1/episode-1`.

```toml
version = 1
[matrix]
pattern = "goal-{goal}/episode-{episode}"
goal = [1, 2, 3, 4]
episode = [1, 2, 3]
```

```sh
roborundiff audit runs/current --baseline runs/base --plan roborundiff.toml
```

```text
RoboRunDiff audit · PASS · 12 episodes · 3 paired
0 blocking · 0 warnings · 0 inherited · 9 resolved · 0 new
12 recorded · 12 unique · 0 duplicates
Coverage vs plan · 12/12 identities · 0 missing · 0 unexpected
Plan · `roborundiff.toml`
Outcome comparison · 3 pairs vs `base`
```

The report lists each restored ID. A planned case missing on both sides still blocks. Omit `--baseline` to check evidence without gating on stochastic outcomes. If a complete reference already exists, `roborundiff plan runs/base` saves its IDs for review.

| PR result | Exit | Example |
| --- | --- | --- |
| `pass` / `warn` | 0 | No findings, an inherited issue or a LeRobot percentage warning |
| `block` | 1 | Missing planned seed or newly missing required metric |
| `invalid` | 2 | Duplicate identity or inconsistent success count |

[Set up pytest or the Action](docs/audit.md) · [Plan formats](docs/native-audit.md) · [Seven-project validation](docs/validation-0.6.md)

### Verify an evaluation report

A [paired OpenPI reproduction](docs/validation-0.6.md) reported a **+50 percentage point** change. The episode archives showed 8/10 baseline wins and 3/10 world-model wins, a **−50 point** change. Check the controller labels, denominators and paired counts before comparing policies.

```sh
python -m pip install 'roborundiff[npz]'
roborundiff reconcile experiments/test
```

This checks [one specific NPZ and CSV layout](docs/native-audit.md#paired-reports). A lower score alone passes.

## Replay in pytest and GitHub Actions

**Can your exporter still report a known failure correctly?** In [PR #1](https://github.com/remote-controlled-man/roborundiff/pull/1), we removed one confirmed success claim from [four public RoboTwin examples](tests/robot/README.md). The evaluator still scored 0/4. Both [pytest and the Action failed](https://github.com/remote-controlled-man/roborundiff/actions/runs/51380043012) on `shake_bottle-randomized-013`, event 28. [Restoring that one field](https://github.com/remote-controlled-man/roborundiff/actions/runs/51380245831) passed the same snapshot.

Try a shortened case in **an empty directory** with Python 3.11+ and Bash or Zsh.

```bash
python -m pip install 'roborundiff[pytest]'
mkdir -p tests/robot
printf '%s\n' '{"case_id":"shake/13","success":false,"claim":"success"}' > tests/robot/episodes.jsonl
roborundiff record tests/robot
python -m pytest -q tests/robot.rrd.json
```

Delete `,"claim":"success"` from the JSONL row and run `python -m pytest -q` again. Look for **`claim` · `success → missing`**. Restore the field and the test passes. `roborundiff replay tests/robot` runs the same comparison without pytest. `roborundiff check tests/robot` still flags the known conflict.

In your project, review and commit the sample and `tests/robot.rrd.json` once. Add these steps to a PR job with `contents: read`.

```yaml
- uses: actions/checkout@v7
  with:
    persist-credentials: false
- uses: actions/setup-python@v7
  with:
    python-version: '3.12'
- uses: remote-controlled-man/roborundiff@v0.9.0
```

Replay rereads saved data offline. To test **your code change**, [export to a temporary file and call `assert_replay`](docs/workflows.md#offline-replay), or generate the current run before the Action. To assess a new policy, evaluate it first and [compare runs](#check-your-own-runs).

## Check your own runs

**Have one run?** Start with `roborundiff check runs/candidate`. For a LeRobot CI directory, leave `metrics.json` next to `eval_info.json`. RoboRunDiff recognizes a capped smoke test and keeps it out of policy comparisons. A confirmed false success returns **1**. A missing evaluator outcome returns **2**.

**Comparing a change?** Keep a reviewed baseline. After changing the policy, prompt or controller, rerun the same scenarios with your evaluator. Pass **baseline first, candidate second**.

```bash
roborundiff check runs/baseline runs/candidate --expect 10
```

`check` writes no files. It prints up to five flagged cases and their source locations. Here `--expect 10` also catches two runs that both stopped after nine episodes.

| Input | How to compare |
| --- | --- |
| [LeRobot](docs/workflows.md#lerobot) | Pass a directory with per-episode seeds. A named `eval_info.json` also reads adjacent task descriptions and CI metrics. For anonymous logs, verify the task and supply its name with `--task`. |
| [JSON or JSONL](docs/formats.md#portable-episode-format) | Log a stable `case_id` and the evaluator's boolean `success`. Add `claim` only for explicit agent verdicts. |
| [RoboTwin, LIBERO Imitation Study, Inkling](docs/formats.md#native-inputs) | Pass supported shards. For RoboTwin install `roborundiff[parquet]`. Use `--model` for one run and both model selectors for a comparison. |
| [OpenPI LIBERO](docs/workflows.md#openpi) | `roborundiff audit client.log --format openpi --seed 7` with the actual seed. |
| [RobotUse](docs/workflows.md#robotuse) | `roborundiff audit sessions --format robotuse` reads paired summary and verifier files. |
| [ManiSkill and robomimic](docs/native-audit.md) | Audit a trajectory file or a mapping of stable rollout IDs to per-episode statistics. |
| [Upstream LIBERO](docs/workflows.md#libero) | Use the experimental save hook for vector outcomes. |

### One success each. What broke?

Run this example in a fresh directory with Bash or Zsh. The rows change order between runs.

```bash
printf '%s\n' '{"case_id":"drawer/07","success":true,"claim":"success"}' \
  '{"case_id":"cup/12","success":false,"claim":"failure"}' > base.jsonl
printf '%s\n' '{"case_id":"cup/12","success":true,"claim":"success"}' \
  '{"case_id":"drawer/07","success":false,"claim":"success"}' > next.jsonl

roborundiff check base.jsonl next.jsonl --expect 2
```

```text
2 paired · 1 regression · 1 gain · 1 new conflict
Claim coverage 2/2 → 2/2 · Both 2/2
Successes 1 → 1 · Explicit claims 2 → 2
No recorded conditions. Verify the evaluation settings separately.
`regression, new_conflict` · `drawer/07` · `base.jsonl:1` → `next.jsonl:2`
`gain` · `cup/12` · `base.jsonl:2` → `next.jsonl:1`
```

The cup improved. The drawer regressed and the agent still claimed success. Both flags point to `next.jsonl:2`. This example exits with **1** as expected.

## Use it in code review

**Did the agent change, or did the logs change?** Claim coverage shows how many matched cases have an explicit verdict on each side. `Both` counts cases with verdicts in both runs. With no candidate claims, the report says `not assessable`.

| What happened on one case | Finding | `check` |
| --- | --- | --- |
| The candidate claims success despite failure. The baseline succeeded or explicitly reported failure. | New conflict | 1 |
| Same candidate conflict, but the baseline failed without an explicit claim. | First observed conflict | Advisory |
| The baseline had an explicit claim. The candidate omitted it or reported `unknown`. | Claim loss | 1 |

A task regression also returns **1**. With no blocking findings, `check` returns **0**. Invalid input, incomplete pairing, an unexpected count or an I/O error take precedence and return **2**.

### Why did a claim disappear?

[38 RoboTwin cases lost a verdict](docs/evidence.md#where-did-the-claims-go). In 29 the benchmark stopped on success. Seven hit the context cap and two ran out of steps. The default check still flags all 38. Use `roborundiff check runs/baseline runs/candidate --integrity` to keep these endings visible as advisories. Regressions, new conflicts and unexplained losses still block. [Policy details](docs/workflows.md#claim-coverage)

**A tool request can be missing its return value.** For [one shake-bottle episode](docs/evidence.md#the-missing-receipt), the Parquet trace ended at event 28 with an empty response. With `--meta`, RoboRunDiff found the matching acknowledgment for observation `o16`. The agent reported success. The evaluator recorded failure.

Use `check --markdown` for a [GitHub Actions summary](docs/workflows.md#github-actions). For noisy policies, keep findings advisory while blocking invalid comparisons. To inspect the example above, save the full report and open it locally.

```bash
roborundiff diff base.jsonl next.jsonl --out review
roborundiff report review --open
```

`diff` writes HTML, Markdown and [JSON](docs/architecture.md#json-contract-v1). Use a fresh output directory. [Choose gates](docs/workflows.md#claim-coverage) with `--fail-on`, including `claim-loss` and `first-observed-conflict`. Check reports for sensitive data before sharing.

## What the public logs show

| Question | Finding | Offline sample |
| --- | --- | --- |
| Can the same score hide a regression? | [LIBERO Imitation Study](docs/evidence.md#can-identical-success-rates-hide-regressions) · Two ACT evaluations scored 99/100 on one seed and failed different cases. | `roborundiff demo regression --out libero` |
| Can an agent claim success on a failed task? | [RoboTwin](docs/evidence.md#can-an-agent-report-success-when-the-robot-failed) · Of six candidate conflicts in 300 pairs, three were new and three were first observed. | `roborundiff demo claims --out shoes` |
| Can a call limit reverse the result? | [Inkling](docs/evidence.md#can-a-model-call-limit-change-the-preferred-decoder) · Across 2,000 pairs, the candidate gained 31 successes overall and lost 123 under a 130-call limit. | `roborundiff demo budget --out inkling` |

Each demo reconstructs two selected pairs. [Recheck all three comparisons](docs/evidence.md#reproduce-with-the-original-files) or [replay PushT](docs/workflows.md#replay-pusht).

**Limits.** Missing claims remain unknown. Matching seeds cannot prove identical simulator state. RoboRunDiff locates evidence. Finding the [53 mm unit error](docs/evidence.md#what-can-you-learn-from-the-underlying-tool-call) took human review.

## Contributing

From a source checkout, install the Parquet and pytest extras and run the tests.

```bash
python -m pip install -e '.[parquet,pytest]'
python -m pytest -q
```

Adding a reader? Follow the [identity and evidence contract](docs/architecture.md). Include a collision test, missing evidence and a verified comparison. Keep raw logs and private reports out of Git.

[Apache-2.0](LICENSE) covers the software. [Dataset terms](docs/evidence.md#source-credit-and-scope) apply separately.
