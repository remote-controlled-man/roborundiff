# Did the same trials start from the same scenarios?

Two runs can cover exactly the same starts and still pair the wrong outcomes. Choose stable trial IDs first, then decide whether every start must match. These examples use RoboRunDiff 0.9.0.

**Only checking that the right starts ran?** Use a [joint identity and a plan](tables.md#check-exact-starts-without-comparing-outcomes) when the assignments must match exactly. Adding `--baseline` also checks per-trial regressions. A pair coverage minimum never suppresses those checks.

For a same-protocol reproduction, [select the conditions that must match](audit.md#compare-runs-under-the-same-protocol). A protocol mismatch skips the outcome and cannot contribute to verified pair coverage.

## Try it with two CSVs

Use the trial ID to pair outcomes and the scenario columns to describe the recorded start. Include the task if different tasks reuse the same pose numbers. For multiple experiments, add `--group-by arm` when arm names identify independent groups.

```sh
printf 'trial,task,pose,success\n0,push,7,1\n1,push,8,1\n' > before.csv
printf 'trial,task,pose,success\n0,push,7,1\n1,push,7,0\n' > after.csv
roborundiff audit after.csv --id trial --scenario task,pose --baseline before.csv
```

Both trials have matching IDs. Only trial 0 has the same recorded pose. Trial 1 changed from 8 to 7. The audit warns and skips the success comparison for that trial. It keeps both rows and their recorded outcomes. A warning alone exits 0.

## When slots move

Here the same two poses ran in a different order. Pose 7 lost a success. If the task and pose together uniquely identify the trial, use them as the key.

```sh
printf 'trial,task,pose,success\n0,push,8,1\n1,push,7,0\n' > swapped.csv
roborundiff audit swapped.csv --baseline before.csv --id task,pose --scenario task,pose --min-pair-coverage 100
```

This blocks with a `regression` for push at pose 7. With `--id trial`, both labels change. The same 100% rule still blocks, but only for inadequate coverage. Neither outcome can be compared by slot. If a pose repeats, add a stable replicate ID to the trial key. Without one, check the population and counts instead.

## Choose what should block CI

- **Observe only.** Use `--scenario task,pose` with `--id trial`. Repeated labels can be intentional. Separate trials still need distinct IDs.
- **Check a fixed number of trials for each observed label.** Add `--repeats 3` for three trials total per label. This cannot catch a label missing entirely.
- **Check the intended population and counts.** Supply a separate reviewed CSV or JSONL with one row per intended trial. Include every group and scenario column. Repeat a row for every planned repetition. Leave the plan outside the results directory. The plan checks the candidate on every run. An identical count violation in a fully labeled baseline is marked inherited and still blocks. A changed count that still violates the plan remains open.

```sh
printf 'task,pose\npush,7\npush,8\n' > starts.csv
roborundiff audit after.csv --id trial --scenario task,pose --scenario-plan starts.csv
```

This exits 1. Pose 8 is missing and there is one extra occurrence of pose 7. Use `--scenario trial,task,pose` and include `trial` in the plan if assignments to particular trial IDs matter. A separate [trial plan](audit.md) can still check trial IDs. Choose only one of `--repeats` and `--scenario-plan`. Invalid inputs exit 2.

## Require enough comparable pairs

Try `roborundiff audit after.csv --baseline before.csv --id trial --scenario task,pose --min-pair-coverage 95` on the example above. Only one of two baseline trials has both a compared outcome and matching scenario labels. The minimum requires both. The command exits 1 with `low_pair_coverage`. This finding says the evidence falls short. It does not count a skipped pair as a policy regression.

The optional minimum accepts a whole percentage from 1 to 100 with a baseline. Omit it to skip the minimum check. For 38 baseline trials at 95%, at least 37 must qualify. The rule applies to the entire baseline across groups. New candidate groups cannot raise the count. Trials missing from both runs require a separate plan.

- Every recorded baseline trial counts in the denominator, including anonymous and smoke trials.
- A trial qualifies only once, with an unambiguous ID on each side, compared outcomes and matching recorded scenario labels. Trial IDs alone cannot satisfy this rule. For tables, select `--scenario` explicitly, even when it uses the same columns as `--id`.
- The gate leaves all other findings intact. Passing this minimum cannot override a missing ID, a lost start label, a confirmed regression or invalid input. Review `pair_coverage` in JSON for the exact counts, minimum and decision. It is null when disabled.

Choose 100 when every baseline outcome must be compared with a matching label. A 95% minimum allows up to five mismatched trials out of 100. A regression in any skipped trial can go undetected. The gate never infers which skipped outcome changed.

If neither run records starting labels, this check can have zero verified pairs even when all trial outcomes were compared. That leaves the starts unknown. Only enable the minimum when the evaluation is supposed to supply those labels.

### Why eight pairs can give 0% coverage

The optional gate separates trial identity from evidence about starts. For example, two LeRobot exports have matching episode IDs and seeds but no recorded start labels.

```text
Candidate pairs · 8/8 baseline trials
Matching start labels · 0/8 matching labels (0%)
Changed start labels · 0/8 candidate pairs
Unverified start labels · 8/8 candidate pairs
Pair coverage · 0% · minimum 95% (8 required)
Counted · 0/8 baseline trials with compared outcomes and matching scenario labels
```

Neither file provides usable start labels. Episode IDs and seeds alone cannot establish equivalent starts. All eight outcomes were compared by ID. None qualifies for the optional minimum.

Now change a single recorded label from 7 to 99 in a fully labeled pair of files. The report shows

```text
Candidate pairs · 8/8 baseline trials
Matching start labels · 7/8 matching labels (87.5%)
Changed start labels · 1/8 candidate pairs
Unverified start labels · 0/8 candidate pairs
Pair coverage · 87.5% · minimum 95% (8 required)
Counted · 7/8 baseline trials with compared outcomes and matching scenario labels
```

Seven outcomes were compared. The changed pair was skipped. Scenario labels describe recorded trials. They do not verify physical starts.

[Download the offline examples](https://github.com/remote-controlled-man/roborundiff/releases/download/v0.9.0/roborundiff-0.9.0-examples.zip) for the full text reports, four synthetic files, a passing control and the Python wheel. No installation is needed to read the reports.

The three start counts partition the candidate pairs. A trial missing a unique counterpart stays in the baseline denominator, outside that partition. Matching labels can also be excluded when a protocol change or smoke evaluation prevents an outcome comparison. The displayed percentage is truncated to two decimal places. The decision uses exact counts.

## Read the evidence

`--json` keeps trial `coverage` separate from `scenarios`. The latter reports the selected fields, distinct labels, occurrences after the first, and rows without usable labels. With a scenario plan, `matched` counts labels seen at least once. Check `missing_trials` and `extra_trials` for count errors even if all labels appear.

With a baseline, `shared` counts distinct labels on both sides, regardless of order. Incomplete evidence leaves the overlap unknown. `paired` counts stable trial matches and `scope.outcome_pairs` counts pairs actually compared. The `scenarios` object counts `matching_pairs`, `mismatched_pairs` and `unverified_pairs`.

| Baseline → candidate on a matched trial | Outcome check | Finding before any optional minimum |
| --- | --- | --- |
| Same usable label | Compare when eligible | None for the label |
| Changed label | Skip | `scenario_changed` warns |
| Usable → missing or unusable | Skip | `scenario_label_lost` blocks |
| Missing → usable | Skip | `scenario_unverified` warns |
| Neither usable | Compare by trial ID when eligible | Start remains unverified |

For example, 37 of 38 trials satisfy a 95% minimum. Losing the remaining LeRobot label still blocks even when its outcome did not change. A missing required table column is invalid input. Checking one file alone cannot establish whether a label disappeared.

There is no automatic rematching. If every pair is skipped, the report warns that it cannot rule out regressions. For shuffled slots with one trial per pose, use `--id task,pose` when those columns are stable and unique in both runs. Repeated poses need a real, stable repetition ID for paired outcome checks.

Native LIBERO rows use `init_state` within policy, suite and task. RoboTwin uses `init_index` within task and configuration for the selected model. LeRobot accepts `episode_ix` or `episode_index` and checks both if present. Only explicit per-episode `metrics.init_state_id` supplies a LeRobot starting label. Support for this proposed metric is experimental. Missing labels remain unknown. Native logs with complete labels support `--repeats`. Scenario plans currently require mapped CSV or JSONL rows.

A seed selected as a column verifies the recorded seed only. Equal labels cannot establish equal physical states. Aggregate scores alone cannot establish which starts counted.

## Use the same rule in a test

```python
from roborundiff import assert_audit

assert_audit(
    "before.csv",
    columns={"id": ["trial"]},
    scenario=["task", "pose"],
    scenario_plan="starts.csv",
)
```

To enforce the pair minimum in Python, pass `baseline="before.csv"` and `min_pair_coverage=95` to `assert_audit` alongside your column and scenario settings.

Here is the strict slot check for the first two CSVs as a GitHub Actions step. It expects a checkout, Python 3.11+ and both files in the working directory. Trial 1 changed pose, so the step fails for insufficient coverage.

```yaml
- uses: remote-controlled-man/roborundiff@v0.9.0
  with:
    mode: audit
    run: after.csv
    baseline: before.csv
    id: trial
    scenario: task,pose
    min-pair-coverage: '100'
```
