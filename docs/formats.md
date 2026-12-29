# Input formats and identity

For **custom CSV and JSONL** use [explicit column mapping in audit and plan](tables.md). The automatic readers below apply when no mapping is supplied.

Use trusted local UTF-8 files. A path can be a file or a directory of immediate `.json`, `.jsonl` and `.parquet` files. Keep unrelated files with those extensions elsewhere. JSON files contain an array of objects or one supported LeRobot evaluation. JSONL files contain one object per nonblank line. The optional Parquet reader uses local files without glob characters.

## Portable episode format

```json
{
  "case_id": "shelf/blue/seed-19",
  "success": false,
  "claim": "success",
  "end_reason": "agent_end",
  "steps": 73,
  "model_calls": 12,
  "conditions": {"seed": 19, "step_limit": 200, "lighting": "dim"}
}
```

Only `case_id` (nonblank string) and `success` (boolean) are mandatory. In Parquet use the equivalent native columns. Optional fields accept null. Claim values are `success`, `failure` and `unknown`. Steps and model calls are nonnegative integers. End reasons are strings. Conditions are a flat map with string keys and finite numeric, boolean or string values. In portable JSON and JSONL, optional `source_ref` is a nonblank string appended to the generated location for provenance. Extra columns are ignored.

An optional `evaluated` must be true. Set `ended_by` only if the producer records who ended the run. An explicit `benchmark_end` with successful outcome and `end_reason` of `success` qualifies for the [integrity policy](workflows.md#claim-coverage). A portable `conditions.initial_state` string or integer identifies a recorded start for the single-run summary. Include that identity in `case_id` as well. A seed alone does not verify a reset.

Choose an ID that stays the same when the intended intervention changes. Include every independent scenario dimension such as task, seed, initial state, perturbation and replicate. Distinguish policies if several policies share the same file. An episode UUID that changes on every attempt cannot serve as a common ID. The tool never pairs by row number.

Use the independent task result for `success`. Use an explicit agent verdict for `claim`. Leave it absent if it was never recorded. A successful tool call alone cannot establish either outcome.

## Native inputs

For the explicit `audit --format` readers and paired report layout see [native evaluation audits](native-audit.md). Automatic input detection below still applies to `check` and `diff`.

| Format | Match key | Conditions checked |
| --- | --- | --- |
| LeRobot `per_task` | task_group, task_id, episode_ix, seed | instruction and CI metadata when available |
| LeRobot single-task `per_episode` | agreed task from `--task` or CI metrics, episode_ix, seed | CI metadata when available |
| LIBERO Imitation Study JSON | policy path, suite, task_id, init_state, seed | env_mode, reseeded |
| Inkling-MuJoCo JSONL | suite, task_id, trial | instruction, checkpoint when supplied by the run directory |
| Agent-as-Policy RoboTwin evaluation Parquet | episode, task, task_config, init_index, seed | step_limit, protocol, instruction, task_note, context_cap, image_cap |

Native keys are prefixed JSON tuples preserving integer and string types. An explicit `case_id` on a JSON row selects the portable reader. LIBERO policy paths are treated as identity, so use portable IDs to compare different checkpoint paths deliberately. Seed equality cannot verify simulator determinism.

For LeRobot, pass the [standalone evaluation](workflows.md#lerobot) or its directory. When `eval_info.json` is present, the sibling `task_descriptions.json` supplies instructions. A sibling `metrics.json` must report a boolean `smoke` consistent with a positive integer step cap for smoke runs and a null or absent cap otherwise. In that sidecar, supplied counts, the success percentage (within 0.005 percentage points) and shared task descriptions must agree. For percentages embedded in the evaluation itself, [`audit` reports discrepancies as warnings](audit.md#lerobot-success-rates). The reader retains the available environment, task, policy, policy revision, simulator tag, commit, smoke flag and cap as conditions. The reader checks zero-based episode indices, boolean success, integer seed and any supplied task or overall `n_success` and `n_episodes` counts. Older single-task files lack a task name. Verify both files before declaring a shared task. A seed alone cannot certify identical initial states.

[OpenPI, RobotUse and standalone LIBERO](workflows.md) have experimental recipes that produce portable JSONL.

For Inkling directories, pair `episodes.jsonl` with `summary.json` containing `checkpoint`. Supplying the JSONL file alone omits that check. The documented fixture-history cases on Long tasks 3, 8 and 9 and Spatial task 4 receive a caution. Model samples per request and model-call frequency may change independently.

For RoboTwin, supply both model selectors against directories containing only evaluation shards. The reader projects the evaluator score, end reason, conditions and last trace event. For a direct `assess` event it checks the accepted response against the requested outcome and observation ID. It can identify a known truncated nested failure prefix in the published split, marked at the source. Other missing or unverified receipts stay unknown. It does not execute trace code, infer claims from prose, or scan earlier attempts for superseded claims. Code versions, coordinate conventions and reasoning settings require independent review.

### Optional RoboTwin metadata

Pass `--meta DIR` with the model selector(s) to inspect local `DIR/eval-NNNN.jsonl.gz` for the corresponding `eval-NNNN.parquet`. Only an empty response on the final direct `assess` call is eligible for recovery. The matching episode must agree on identity, attempt, seed, initial state, configuration and independent verdict. A terminal assessment must have one accepted acknowledgment matching the observation and outcome in both the assessment and native tool records. A request by itself is insufficient. No earlier calls are substituted.

Missing shards or absent matching rows leave the assessment unverified. Contradictory or ambiguous matches invalidate the input. Existing nonempty receipts are not rewritten. [Recorded example and replay](evidence.md#the-missing-receipt)

## Reading an evidence locator

`episodes.jsonl:17` uses a one-based physical line number. `run.json[4]` and portable Parquet positions use a zero-based row index. RoboTwin points to the shard, published episode ID, trace step and observation when available. A trace event number is different from a simulator action count.

`report.json` retains normalized metadata, including supplied conditions and task text. Keep reports local until reviewed for sensitive data. The Markdown table lists up to ten flagged pairs. Use the offline HTML search or JSON file for all pairs.
