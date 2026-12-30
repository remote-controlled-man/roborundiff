# Audit native robot evaluations

Use `audit` to check one run or compare the same scenarios across commits. Use [`reconcile`](#paired-reports) to check whether a paired report tells the same story as the episodes. Both run offline. Keep the evaluator's own tests and exit status.

## Plan before evaluation

Use the same task IDs, trial counts and seeds you pass to the evaluator. The configuration below describes one task with 500 trials. Save it as `suite.toml`.

```toml
version = 1
[matrix]
kind = "lerobot"
task_group = "pusht"
task_ids = [0]
n_episodes = 500
start_seed = 100000
```

```sh
roborundiff audit runs/current/eval_info.json --plan suite.toml
roborundiff plan --config suite.toml --out expected.toml
```

The second command is optional. It writes a sorted case list and preserves evidence requirements. It refuses to overwrite existing files. Review changes to the configuration or expanded plan independently from the output. A run-derived list can preserve omissions in the original run.

In Python, reuse the parameters from your test directly. This example assumes a single anonymous LeRobot task. The task name becomes the selector.

```python
from roborundiff import assert_audit


def check_push(path, n_episodes, start_seed):
    schedule = {
        "kind": "lerobot",
        "task": "push",
        "n_episodes": n_episodes,
        "start_seed": start_seed,
    }
    return assert_audit(path, plan={"version": 1, "matrix": schedule})
```

A plan accepts one `[matrix]` or an explicit `cases` list. The matrix uses a small, explicit set of parameters. Extract these from your launcher or test. Arbitrary framework configuration files, imports and expressions are unsupported.

| `kind` | Required matrix fields | Identity |
| --- | --- | --- |
| `lerobot` | `task_group` and `task_ids`, or `task` alone, plus `n_episodes` and `start_seed` | Task scope, zero-based episode index, start seed plus index. Check the actual seed schedule. |
| `robotuse` | `environment`, `robot_profile`, `tasks`, `seeds` | One case for every task and seed in the specified environment and robot profile |
| `openpi` | `suite`, `tasks`, `num_trials_per_task`, `seed` | Exact task text, suite, zero-based initial-state index and one client seed |
| `transitions` | `suite`, `task_ids`, `n_episodes_per_task`, `seed` | Compact JSON tuple of suite, task ID, zero-based episode index and seed |
| `pattern` (default) | `pattern` with simple `{name}` placeholders and one array per name | Cartesian product of string and integer values. Use the [README example](../README.md#audit-a-pull-request) with explicit portable IDs. |

Matrices reject empty axes, unused parameters, duplicate IDs and expansions larger than 100,000 cases. Use `cases` for irregular sets or nonconsecutive native seed schedules. Place `require` and `files` before the matrix header in TOML. See [evidence requirements](audit.md#require-evidence).

## Direct inputs

The explicit format applies to both sides. Only use `--baseline` for comparable inputs. Model, task and metadata selectors for automatic readers cannot be combined with `--format`.

```sh
roborundiff audit runs/next --baseline runs/base --format robotuse
roborundiff audit client.log --format openpi --seed 7
roborundiff audit rollouts.json --format robomimic
roborundiff audit run.json --format maniskill
```

- [RobotUse](workflows.md#robotuse) reads a session or a directory of sessions. Keep `summary.json` and `verifier.json` together. Incomplete attempts or inconsistent verdicts are invalid. Session completion alone is insufficient to establish an agent claim.
- [OpenPI LIBERO](workflows.md#openpi) reads one default-format client log. Supply the actual seed. Caught evaluator exceptions, missing totals and inconsistent final success rates invalidate the input. The log cannot establish video uniqueness.
- [robomimic](https://github.com/ARISE-Initiative/robomimic/blob/d309eaecc18acf4152a830a895a6984b8ac71b05/robomimic/utils/train_utils.py) accepts a JSON object or a Python dictionary keyed by your stable rollout IDs. Example `{"training/terminal":{"Success_Rate":0.0,"Horizon":3,"Return":1.0}}`. Pass one statistics dictionary per rollout, before averaging. Only numeric 0 or 1 can supply success. `Horizon` supplies `steps` and `Return` supplies `metrics.reward`. In-memory input cannot use file rules.
- [ManiSkill](https://github.com/mani-skill/ManiSkill/tree/62ff3a5896b4d5b4cf0ac4c8d79afe600c9404a3/mani_skill) uses `env_id/episode_seed`. Each episode needs a unique integer seed in that environment, episode ID, elapsed steps and boolean success. JSON alone checks metadata. For **trusted local HDF5** use `python -m pip install 'roborundiff[maniskill]'` and `roborundiff audit run.h5 --format maniskill` beside `run.json`. This checks trajectory groups, action lengths, optional rewards, success and fail columns and final flags. A column present on only some trajectories triggers `inconsistent_column`. If every trajectory lacks rewards, add `require = ["reward"]` to require a finite last reward. The loader's indexing and intermediate values are outside this check.
- Meta-World needs stable IDs emitted by the evaluator or a controlled test. Task names shared across environments and episode returns alone cannot identify individual cases.

## Paired reports

Use the layout from the [OpenPI LIBERO reproduction](https://github.com/Jinfeng50/openpi-libero-reproduction/tree/ee13540b841a17716fd1d9c390cf39501bb28bf9). This differs from the official OpenPI client's text log.

```text
experiments/test/
  transitions/
    baseline/*.npz
    world_model/*.npz
  paired_counts.csv
  sr_summary.csv       (optional)
```

```sh
python -m pip install 'roborundiff[npz]'
roborundiff reconcile experiments/test --markdown
roborundiff audit experiments/test/transitions/baseline --format transitions
```

Each NPZ must have scalar Unicode `controller` and `suite`, integer `task_id`, `episode_idx`, `seed` and boolean `episode_success`. Role names must match their directories. Only these six small NPY v1/v2 members are read, each at most 64 KiB. Duplicate identities, conflicting roles and malformed values invalidate the input. The reader ignores image arrays and never enables pickle.

`paired_counts.csv` needs one row per `suite` and an `aggregate` row. The check recomputes `episodes`, `baseline_success`, `world_model_success`, `both_success`, `baseline_only`, `world_model_only`, `both_failure` and `delta_pp` (world model minus baseline, in percentage points). When present, `sr_summary.csv` needs `controller`, `suite`, `episodes` and fractional `success_rate` for every controller and suite. Rates and deltas allow absolute error up to 0.000001 in the reported unit. Extra columns including p-values are ignored.

Different controller case sets block and skip the numerical comparison. Supply `--plan` with only `version` and `cases` or a matrix to detect symmetric omissions. Without it, two identically truncated sets can agree with a truncated report. A consistent score decrease passes. Swapping labels everywhere, including the raw evidence, cannot be detected from these files.

## pytest and GitHub Actions

```python
from roborundiff import assert_audit, assert_reconcile


def check_outputs(sessions, experiment):
    assert_audit(sessions, format="robotuse")
    assert_reconcile(experiment)
```

The [Action](workflows.md#github-actions) uses the runner's Python. Install optional dependencies in that interpreter first. Use `mode: audit` with `format` and, for OpenPI, `seed`. The paired check uses its own mode.

```yaml
- run: python -m pip install 'roborundiff[npz]==0.9.0'
- uses: remote-controlled-man/roborundiff@v0.9.0
  with:
    mode: reconcile
    run: experiments/test
```

Both commands support `--json` or `--markdown`. Exit 0 permits review to continue, 1 indicates a blocking finding, and 2 indicates invalid or unreadable evidence. Inspect `reports_checked` in reconciliation JSON before interpreting the reported pair count.
