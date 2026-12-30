# Audit robot evaluation CSV and JSONL files

Run `audit` in the same job that wrote the episode files. It works offline with Python 3.11+ and the base package. Keep the evaluator's own tests and exit status. [Choose what should block CI](audit.md#choose-what-blocks-a-pull-request).

## Choose an identity

Suppose the evaluator writes one row per task and initial state for each model.

```csv
model,task,init,won
small,drawer,0,1
small,drawer,1,0
large,drawer,0,True
large,drawer,1,False
```

```sh
roborundiff audit episodes.csv --id model,task,init --success won
```

One file establishes how many distinct identities were recorded. To check which trials should have run, use a reviewed plan or an identified baseline. Compare paired outcomes only under comparable conditions. Add a replicate column for intended repeats. A row number or a newly generated UUID cannot pair trials across runs. The seed alone cannot verify which physical state the robot started from.

An equivalent JSONL row is `{"model":"small","task":"drawer","init":0,"won":true}`. A mapped directory reads **all immediate .csv and .jsonl files** in sorted order. Keep summary tables and unrelated shards elsewhere. A malformed or empty shard invalidates the audit. Other file extensions in the directory are ignored. Pass a file directly when in doubt.

## Use a schedule without scores

If your scheduler saved `starts.csv` with one `model,task,init` combination per row, keep it separate from the results. A row in the schedule can be missing from both evaluation runs. Comparing them only to one another would miss it.

```sh
roborundiff audit episodes.csv --id model,task,init --success won --plan starts.csv
```

Use [`plan --from-ids`](audit.md#use-an-existing-list-of-trials) to save the mapping and identities for future runs. A row list, like a TOML case list, covers all groups.

### Check exact starts without comparing outcomes

If a fixed slot must get a particular start within an episode, put all three columns in the same identity. Include the slot only when the protocol assigns it in advance.

```sh
roborundiff audit current.csv --id slot,episode,start --plan targets.csv
```

The result needs a `success` column. The plan needs only the three identity columns. Swapping two starts between slots breaks the plan even if the set of starts stays the same. A reviewed reference CSV works here, but only an independent schedule catches omissions shared with that reference. Check that you selected the intended run version separately. Two exports from different checkpoints can share every start.

## Strict suites and growing experiments

```sh
# Require the same identities and block success-to-failure changes.
roborundiff audit current.csv --baseline previous.csv --id model,task,init --success won

# Permit a new model while continuing to check all previous models.
roborundiff audit current.csv --baseline previous.csv --group-by model --id task,init --success won
```

A new group gets its own count. Missing old groups, missing or unexpected trials in an old group, and success-to-failure changes still block. New groups must have valid, distinct identities and scored outcomes. They still undergo claim and evidence checks. They have no baseline to establish expected coverage or performance. Choose a group that persists across commits. Grouping by a changing checkpoint can leave no comparable cases.

A reviewed `cases` list or `matrix` is authoritative for the entire suite, including new groups. Update it deliberately when adding models. Without a baseline, grouping only separates counts. For an exact reference, run this once on a trusted complete input and review it before committing.

```sh
roborundiff plan previous.csv --id model,task,init --success won --out exact.toml
roborundiff audit current.csv --plan exact.toml
```

Identity values are strings or integers. Integers become decimal text, so JSON `1` and CSV `1` pair, while `01` stays distinct. A single key retains its text. Multiple keys use a compact JSON string array, for example `["small","drawer","0"]`. Group columns come first in the specified order, then the other ID columns. Duplicate column names in a selector are invalid. Use `--id` with `--success` or `--group-by`. Omit `--success` for a column named `success`.

## Save settings once

For an expanding baseline, save this as `audit.toml`. It deliberately has no frozen list.

```toml
version = 1
[input]
id = ["task", "init"]
success = "won"
group_by = ["model"]
```

```sh
roborundiff audit current.csv --baseline previous.csv --plan audit.toml --json
```

Use either the TOML input table or CLI columns. The same mapping applies to both files. The mapping replaces automatic format detection and cannot be mixed with native selectors. The `check`, `diff`, `reconcile` and `replay` commands retain their existing formats.

```python
from roborundiff import assert_audit

assert_audit("current.csv", baseline="previous.csv", plan="audit.toml")
# Or pass the input table directly.
assert_audit(
    "current.csv",
    baseline="previous.csv",
    columns={"id": ["task", "init"], "success": "won", "group_by": ["model"]},
)
```

```yaml
- uses: remote-controlled-man/roborundiff@v0.9.0
  with:
    mode: audit
    run: current.csv
    baseline: previous.csv
    plan: audit.toml
```

The Action also accepts `id`, `success` and `group-by` as comma-separated selectors or a single outcome name. Use a trusted mapping and plan when checking an untrusted candidate.

## What the audit can establish

- CSV uses a header, commas, UTF-8 with optional BOM, and standard quoted fields. Initial metadata lines starting with `#` are allowed. JSONL needs one object per nonblank line. A location refers to the physical line where the record ends.
- Success accepts booleans, 0 or 1, and their text equivalents (case-insensitive). Blanks, nulls, other labels and malformed flags are invalid. If present, `valid` and `evaluated` must be true. `aborted`, `skipped`, `timeout` and `timed_out` must be false. Recognized non-decisions in `status` or `end_reason` include `timeout`, `timed_out`, `aborted`, `skipped`, `invalid`, `error`, `pending`, `unscored`, `canceled`, `cancelled` and `incomplete`. Resolve scoring policy upstream. Check project-specific status fields before mapping.
- A `claim` column uses `success`, `failure`, `unknown` or a blank/null. In a mapped table, `require` checks the mapped `case_id` and `success`, the explicit claim and any other fields directly in the input row. Mapping does not infer condition changes or verify separate summary files.
- The JSON `coverage` object counts recorded rows, unique known identities, extra occurrences of repeated identities, expected IDs, matches, missing, unexpected and unverified IDs. Coverage uses the intersection with the reference. A missing denominator is null. Anonymous rows cannot confirm specific planned omissions. A parent with anonymous rows cannot supply a complete reference.
- Repeated identities in an otherwise readable candidate retain exit 2. Each `duplicate_case` has `first_source` and `source`. The audit still lists missing cases, and ambiguous identities do not contribute to paired outcome comparisons. Malformed rows and invalid baselines can stop the read earlier. `successes` is null for duplicate or anonymous results. [Status details](audit.md#read-the-result) · [12-project replay](validation-0.7.md).
