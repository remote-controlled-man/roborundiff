# RoboRunDiff — Regression testing for robot agents

RoboRunDiff is an offline Python CLI for comparing two robot evaluation runs. It pairs episodes by starting scenario, flags successes that became failures, and checks whether the agent’s final claim agrees with the evaluator.

[Quick start](#quick-start) · [Framework workflows](docs/workflows.md) · [Log formats](docs/formats.md) · [Reproduce 3,200 pairs](docs/evidence.md) · [Architecture](docs/architecture.md) · [简体中文](README.zh-CN.md)

**What changed when both runs scored zero?** In a [RoboTwin shoe-placement task](docs/evidence.md#can-an-agent-report-success-when-the-robot-failed), both runs ended with `agent_end`. The first agent reported failure. The second reported success. A diff of scores and exit reasons would have missed it.

```text
place_shoe-randomized-016     Baseline     Candidate
Evaluator                    failed       failed
Agent claim                  failure      success
Evidence                     event 142    event 136
```

## Quick start

With Git and Python 3.11+ on macOS or Linux, run the commands below in a new directory. After installation, the three demos work offline without a GPU, model, simulator, API key or dataset download.

```bash
git clone https://github.com/remote-controlled-man/roborundiff.git
cd roborundiff
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
roborundiff demo
roborundiff report --open
```

On Windows, create the environment with `py -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1` in PowerShell. On a headless machine, copy the generated `roborundiff-report/` folder and open `index.html` locally.

![RoboRunDiff shows two RoboTwin episodes where the evaluator recorded a failure but the candidate agent claimed success](docs/review.png)

Each demo reconstructs two selected pairs. The table gives the results from the full public simulation logs. These are three separate comparisons.

| Question | Offline demo | Full comparison |
| --- | --- | --- |
| Did a robot agent claim success after a failed task? | `roborundiff demo claims --out shoes` | [RoboTwin](docs/evidence.md#can-an-agent-report-success-when-the-robot-failed) · 13 of 300 pairs contained a conflict on one side. Six had unchanged task outcomes. |
| Did the same score hide a regression? | `roborundiff demo regression --out libero` | [LIBERO](docs/evidence.md#can-identical-success-rates-hide-regressions) · Across 900 pairs, 15 successes became failures and 8 failures became successes. Two ACT runs scored 99/100 on the same seed but failed different cases. |
| Does the preferred decoder change under a call limit? | `roborundiff demo budget --out inkling` | [Inkling](docs/evidence.md#can-a-model-call-limit-change-the-preferred-decoder) · Across 2,000 pairs, the candidate gained 31 successes overall and lost 123 under an illustrative 130-call limit. |

## Check each change

Run your usual short evaluation against a fixed set of scenarios. Keep the last reviewed run as a baseline. For a ten-episode LeRobot suite with per-task evidence, pass the two output directories directly.

```bash
roborundiff check runs/reference runs/candidate --expect 10
```

Run this after every change. It prints changed cases and source locations, creates no files and returns **1** on a regression or a new false success claim. **2** means the comparison is invalid or incomplete. Drop `--expect` if the suite size varies. Use `--markdown` for a [GitHub Actions summary](docs/workflows.md#github-actions). Use `diff` to save an interactive review.

In [500 paired LeRobot PushT episodes](docs/workflows.md#replay-pusht), one policy had 36 more successes overall, yet lost 88 cases the other policy solved. A second pair of logs used disjoint seeds. The checker rejected that comparison. See the [LeRobot, OpenPI, LIBERO and RobotUse workflows](docs/workflows.md) for native inputs and experimental exports.

## Compare your own runs

Give each starting scenario a stable `case_id` and record the evaluator's boolean `success`. Include the agent's optional `claim` separately. This minimal example produces one new claim conflict and zero outcome regressions.

```bash
printf '%s\n' '{"case_id":"shelf/19","success":false,"claim":"failure","model_calls":8}' > baseline.jsonl
printf '%s\n' '{"case_id":"shelf/19","success":false,"claim":"success","model_calls":9}' > candidate.jsonl
roborundiff diff baseline.jsonl candidate.jsonl --out review
roborundiff report review --open
```

Use a fresh output directory for each comparison. Pass a file or a directory of run shards. JSON arrays and JSONL work with the standard library. For local Parquet support, run `python -m pip install '.[parquet]'` from the checkout.

The [input guide](docs/formats.md) lists the portable schema and the native readers for LeRobot, Agent-as-Policy RoboTwin, LIBERO Imitation Study and Inkling-MuJoCo. Add `conditions` to compare settings such as step limits. Use `--max-calls 130` to count recorded successes within an inclusive per-episode limit. This calculation requires `model_calls` on both sides.

## Use in a pull request

```bash
roborundiff diff baseline/ candidate/ --out review-pr \
  --fail-on regression --fail-on new-conflict
```

| File | What to do with it |
| --- | --- |
| `index.html` | Search and filter episodes, then inspect both verdicts and source locations offline. |
| `report.md` | Share a PR summary with up to ten flagged pairs after checking for sensitive data. |
| `report.json` | Inspect every paired case, condition difference and unmatched ID in [schema v1](docs/architecture.md#json-contract-v1). |

For `diff`, findings are advisory by default. Exit **0** means no selected gate fired. Exit **1** means a selected finding is present. Exit **2** means invalid input, incomplete coverage or an output error. Partial overlap still writes a report. Duplicate IDs and disjoint runs fail before writing.

A recorded regression can reflect a changed policy, evaluator or environment. A claim conflict tells you where to look. The [53 mm placement example](docs/evidence.md#what-can-you-learn-from-the-underlying-tool-call) shows how human review of the original tool call uncovered a unit error. The CLI does not infer physical causes or validate free-form reasoning.

## Development

```bash
python -m pip install -e '.[parquet]'
python -m unittest discover -s tests -v
```

For the optional integration check, follow the [pinned data and reproduction instructions](docs/evidence.md#reproduce-with-the-original-files). The current evidence covers simulation logs. Hardware deployments and independent team onboarding remain unverified.

To contribute a reader, start with the [identity and evidence contract](docs/architecture.md). Include a collision test, an example of missing evidence and the expected result for a known comparison. Please keep raw logs and generated reports out of contributions.

[Apache License 2.0](LICENSE) applies to the software. [Dataset credits and terms](docs/evidence.md#source-credit-and-scope) apply separately.
