<h1 align="center"><img src="docs/mark.svg" width="38" height="38" align="absmiddle" alt=""> RoboRunDiff</h1>

<p align="center"><strong>Regression testing for robot agents</strong><br>
An offline CLI that compares evaluation logs and flags regressions and false success claims.</p>

<p align="center">
  <a href="https://github.com/remote-controlled-man/roborundiff/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/remote-controlled-man/roborundiff?color=0d7668&amp;label=release"></a>
  <a href="https://github.com/remote-controlled-man/roborundiff/actions/workflows/test.yml"><img alt="Tests" src="https://github.com/remote-controlled-man/roborundiff/actions/workflows/test.yml/badge.svg?branch=main"></a>
  <a href="pyproject.toml"><img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-32638a"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> · <a href="docs/workflows.md">Guides</a> · <a href="docs/formats.md">Formats</a> · <a href="docs/evidence.md">Cases</a> · <a href="README.zh-CN.md">中文</a>
</p>

[![500 LeRobot PushT episodes. Diffusion Policy gained 124 cases and lost 88 compared with VQ-BeT. The other 288 outcomes were unchanged.](docs/pusht.svg)](docs/workflows.md#replay-pusht)

**The higher-scoring policy failed 88 cases the baseline solved.** Each mark is one [LeRobot PushT pair](docs/workflows.md#replay-pusht). The first minus sign is seed `100000`. VQ-BeT succeeded there. Diffusion Policy failed.

## Quick start

Try the [v0.2.0 release](https://github.com/remote-controlled-man/roborundiff/releases/tag/v0.2.0) in a Python 3.11+ virtual environment. The bundled demo needs no GPU, simulator, API key or dataset download.

```bash
python -m pip install https://github.com/remote-controlled-man/roborundiff/releases/download/v0.2.0/roborundiff-0.2.0-py3-none-any.whl
roborundiff demo
```

```text
2 paired · 0 regressions · 0 gains · 2 new conflicts
roborundiff-report/index.html
```

**Why two conflicts at the same score?** Neither agent completed either shoe task. Only the candidate reported success.

```bash
roborundiff report --open
```

Select `place_shoe-randomized-016` in the report to compare [events 142 and 136](docs/evidence.md#can-an-agent-report-success-when-the-robot-failed).

![Offline RoboRunDiff report with two failed shoe tasks. The evidence pane separates the evaluator verdict, agent claim, end reason and source event.](docs/review.png)

On a remote machine, copy `roborundiff-report/` and open `index.html` locally. For another demo, choose a fresh directory with `--out`.

## Check your own runs

Keep a reviewed baseline. After changing the policy, prompt or controller, rerun the same scenarios with your evaluator. Pass **baseline first, candidate second**.

```bash
roborundiff check runs/baseline runs/candidate --expect 10
```

`check` writes no files. It prints up to five flagged cases and their source locations. Here `--expect 10` also catches two runs that both stopped after nine episodes.

| Input | How to compare |
| --- | --- |
| [LeRobot](docs/workflows.md#lerobot) | Pass `eval_info.json` files with per-episode seeds, or directories to include task instructions. For anonymous logs, verify the task and supply its name with `--task`. |
| [JSON or JSONL](docs/formats.md#portable-episode-format) | Log a stable `case_id` and the evaluator's boolean `success`. Add `claim` only for explicit agent verdicts. |
| [RoboTwin, LIBERO Imitation Study, Inkling](docs/formats.md#native-inputs) | Pass supported shards. RoboTwin Parquet needs DuckDB and both model selectors. |
| [OpenPI](docs/workflows.md#openpi), [upstream LIBERO](docs/workflows.md#libero), [RobotUse](docs/workflows.md#robotuse) | [Experimental exporters](examples/) have fixture tests. Verification with complete paired runs is pending. |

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
Successes 1 → 1 · Explicit claims 2 → 2
No recorded conditions. Verify the evaluation settings separately.
`regression, new_conflict` · `drawer/07` · `base.jsonl:1` → `next.jsonl:2`
`gain` · `cup/12` · `base.jsonl:2` → `next.jsonl:1`
```

The cup improved. The drawer regressed and the agent still claimed success. Both flags point to `next.jsonl:2`. This example exits with **1** as expected.

## Use it in code review

Exit **0** means complete overlap with neither a regression nor a new claim conflict. **1** means either finding is present. **2** means invalid input, incomplete coverage, an unexpected count or an I/O error.

Use `check --markdown` for a [GitHub Actions summary](docs/workflows.md#github-actions). For noisy policies, keep findings advisory while blocking invalid comparisons. To inspect the example above, save the full report and open it locally.

```bash
roborundiff diff base.jsonl next.jsonl --out review
roborundiff report review --open
```

`diff` writes HTML, Markdown and [JSON](docs/architecture.md#json-contract-v1). Use a fresh output directory. Findings only affect its exit code with `--fail-on regression` or `--fail-on new-conflict`. Check reports for sensitive data before sharing.

## What the public logs show

| Question | Finding | Offline sample |
| --- | --- | --- |
| Can the same score hide a regression? | [LIBERO Imitation Study](docs/evidence.md#can-identical-success-rates-hide-regressions) · Two ACT evaluations scored 99/100 on one seed and failed different cases. | `roborundiff demo regression --out libero` |
| Can an agent claim success on a failed task? | [RoboTwin](docs/evidence.md#can-an-agent-report-success-when-the-robot-failed) · Six new claim conflicts across 300 pairs. | `roborundiff demo claims --out shoes` |
| Can a call limit reverse the result? | [Inkling](docs/evidence.md#can-a-model-call-limit-change-the-preferred-decoder) · Across 2,000 pairs, the candidate gained 31 successes overall and lost 123 under a 130-call limit. | `roborundiff demo budget --out inkling` |

Each demo reconstructs two selected pairs. [Recheck all three comparisons](docs/evidence.md#reproduce-with-the-original-files) or [replay PushT](docs/workflows.md#replay-pusht).

**Limits.** Missing claims remain unknown. Matching seeds cannot prove identical simulator state. RoboRunDiff locates evidence. Finding the [53 mm unit error](docs/evidence.md#what-can-you-learn-from-the-underlying-tool-call) took human review.

## Contributing

From a source checkout, install the optional Parquet reader and run the tests.

```bash
python -m pip install -e '.[parquet]'
python -m unittest discover -s tests -v
```

Adding a reader? Follow the [identity and evidence contract](docs/architecture.md). Include a collision test, missing evidence and a verified comparison. Keep raw logs and private reports out of Git.

[Apache-2.0](LICENSE) covers the software. [Dataset terms](docs/evidence.md#source-credit-and-scope) apply separately.
