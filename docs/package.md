# RoboRunDiff

Check one robot evaluation or compare two runs offline. Find episodes that went from success to failure, even if the aggregate score improved. When a log includes an agent claim, check it against the evaluator's verdict.

**New in 0.9.0** · [Check which trials share a recorded starting label](https://github.com/remote-controlled-man/roborundiff/blob/v0.9.0/docs/scenarios.md), require enough comparable pairs and [pin the evaluation protocol](https://github.com/remote-controlled-man/roborundiff/blob/v0.9.0/docs/audit.md#compare-runs-under-the-same-protocol). A paired audit blocks when a baseline start label disappears, even if the coverage minimum is met. Matching labels cannot prove the physical starts were identical.

```sh
python -m pip install roborundiff
roborundiff audit eval_info.json
```

**Check integrity only** when policy outcomes can vary. Export a schedule with one `task,init` pair per trial. The result file also needs a `won` column.

```sh
roborundiff audit episodes.csv --plan starts.csv --id task,init --success won
```

**Also block per-trial regressions** when each previous win must hold, even if the total score improves.

```sh
roborundiff audit episodes.csv --plan starts.csv --id task,init --success won --baseline previous.csv
```

An independent schedule catches a trial missing from both runs. Use a comparable baseline. For single-task LeRobot files, supply the actual task with `--task`. [Read the 12-project replay](https://github.com/remote-controlled-man/roborundiff/blob/v0.9.0/docs/validation-0.7.md).

[Plan coverage before you run](https://github.com/remote-controlled-man/roborundiff/blob/v0.9.0/docs/native-audit.md) and see which cases a PR restored. Audit RobotUse sessions, OpenPI LIBERO logs, robomimic rollout statistics and ManiSkill recordings directly.

```sh
roborundiff audit runs/current --baseline runs/base --format robotuse
roborundiff audit client.log --format openpi --seed 7
```

Supply the actual OpenPI seed. Use `--plan roborundiff.toml` to detect missing cases even when the reference also skipped them. For the paired OpenPI reproduction layout, install `roborundiff[npz]` and use `roborundiff reconcile experiments/test` to check CSV reports against labelled transition archives. [Read the seven-project validation](https://github.com/remote-controlled-man/roborundiff/blob/v0.9.0/docs/validation-0.6.md).

**Offline replay** · Turn reviewed episodes into offline pytest tests. Install `python -m pip install 'roborundiff[pytest]'`. Put a small reviewed run in `tests/robot`, then run these commands.

```bash
roborundiff record tests/robot
python -m pytest -q tests/robot.rrd.json
```

Commit the reviewed snapshot beside the sample. For every code change, [test a fresh export with `assert_replay`](https://github.com/remote-controlled-man/roborundiff/blob/v0.9.0/docs/workflows.md#offline-replay) or regenerate the current output before [the GitHub Action](https://github.com/remote-controlled-man/roborundiff/blob/v0.9.0/docs/workflows.md#github-actions). Use `roborundiff replay tests/robot` without pytest. Replay checks saved evidence offline. Evaluating a new policy requires a fresh run.

After installation, run the bundled example without a model, GPU or simulator.

```bash
roborundiff demo
roborundiff report --open
```

Start with `roborundiff check runs/candidate`. A single run needs no baseline and reports confirmed false success claims, unverified receipts and missing evidence. A LeRobot smoke run is checked only for pipeline health.

For a fixed suite of ten cases, compare two LeRobot evaluation directories with per-task episode evidence, or two portable JSONL runs.

```bash
roborundiff check runs/reference runs/candidate --expect 10
```

The coverage line counts explicit claims on each side and on both sides of a match. A failed baseline with no claim leaves the onset of a candidate conflict unknown. This first observation is advisory. A previously explicit claim that disappears or becomes unknown is flagged even if total coverage stays flat.

Add `--integrity` to a paired check to treat a benchmark ending on success or a failed run reaching its context or step limit as advisory explanations for a missing verdict. Unexplained losses still block. With the Parquet extra, use `--meta` to recover empty terminal RoboTwin assessment receipts from matching local metadata. [See the shake-bottle evidence](https://github.com/remote-controlled-man/roborundiff/blob/main/docs/evidence.md#the-missing-receipt).

By default, paired exit 1 flags a regression, new claim conflict or claim loss. Exit 2 indicates a missing case, unexpected count, invalid input or output error. Use `--markdown` for a CI summary. Run `roborundiff diff runs/reference runs/candidate --out review` for HTML, Markdown and JSON reports.

[Project and installation](https://github.com/remote-controlled-man/roborundiff) · [Log formats](https://github.com/remote-controlled-man/roborundiff/blob/main/docs/formats.md) · [LeRobot, OpenPI, LIBERO and RobotUse workflows](https://github.com/remote-controlled-man/roborundiff/blob/main/docs/workflows.md)
