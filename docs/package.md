# RoboRunDiff

Check one robot evaluation or compare two runs offline. Find episodes that went from success to failure, even if the aggregate score improved. When a log includes an agent claim, check it against the evaluator's verdict.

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

In 0.3.0, add `--integrity` to a paired check to treat a benchmark ending on success or a failed run reaching its context or step limit as advisory explanations for a missing verdict. Unexplained losses still block. With the Parquet extra, use `--meta` to recover empty terminal RoboTwin assessment receipts from matching local metadata. [See the shake-bottle evidence](https://github.com/remote-controlled-man/roborundiff/blob/main/docs/evidence.md#the-missing-receipt).

By default, paired exit 1 flags a regression, new claim conflict or claim loss. Exit 2 indicates a missing case, unexpected count, invalid input or output error. Use `--markdown` for a CI summary. Run `roborundiff diff runs/reference runs/candidate --out review` for HTML, Markdown and JSON reports.

[Project and installation](https://github.com/remote-controlled-man/roborundiff) · [Log formats](https://github.com/remote-controlled-man/roborundiff/blob/main/docs/formats.md) · [LeRobot and experimental OpenPI, LIBERO and RobotUse workflows](https://github.com/remote-controlled-man/roborundiff/blob/main/docs/workflows.md)
