# Can a robot evaluation look complete and still miss cases?

**Yes.** In an offline replay of a historical RLinf schedule, 512 counted records covered only 384 of 500 starts. On a separate sample of existing evaluations, 0.7.0 read all 34 flat files with explicit ID columns. Both findings depend on what the evaluator records.

## A fixed upstream defect

[Replay the pinned scheduler or count the individual starts offline](rlinf-coverage.md). Only 18 missing starts were shared across all four rank counts.

[RLinf's contributor](https://github.com/RLinf/RLinf/issues/1273#issuecomment-4733564268) confirmed that repeated states had affected scores. The [original PR workflow](https://github.com/RLinf/RLinf/actions/runs/26795423828) eventually passed after a retry. That does not establish which DreamZero settings it tested. [RLinf fixed the issue](https://github.com/RLinf/RLinf/pull/1289).

We replayed [the old scheduler](https://github.com/RLinf/RLinf/blob/5d75412a245847a2b293a7498574dc67b46dea78/rlinf/envs/libero/libero_env.py#L455-L468) and [the fix](https://github.com/RLinf/RLinf/blob/888c76fa1ead1d7cf28cd035ec4b64910a6b0cd3/rlinf/envs/libero/libero_env.py#L791-L825) using [128 parallel environments](https://github.com/RLinf/RLinf/blob/5d75412a245847a2b293a7498574dc67b46dea78/evaluations/libero/libero_spatial_dreamzero_eval.yaml#L39-L49), four batches, ten tasks and 50 starts per task. We extracted task and trial IDs from the actual scheduling and reset logic, stubbed completion and held outcomes constant. One, two, four and eight process partitions produced the same coverage. These are controlled replays of one known defect. We did not have the original episode logs or run a model.

| Counted records | Unique | Repeats | Missing | With the independent plan |
| ---: | ---: | ---: | ---: | --- |
| 512 | 384 | 128 | 116 | 0.6.0 stopped at the first duplicate. 0.7.0 reported all repeats and omissions together. Both returned 2. |
| 500 | 500 | 0 | 0 | Both passed after the upstream fix. |

Deduplicating first and omitting the plan lets both versions pass 384 IDs. A summary alone cannot recover the missing identities.

### Reproduce the coverage pattern locally

This synthetic example reproduces the counts without importing RLinf. Run it in an empty directory with RoboRunDiff installed.

```python
import json
from pathlib import Path
from roborundiff import assert_audit

expected = [f"task-{t}/trial-{i}" for i in range(50) for t in range(10)]
for name, ids in [("before", expected[:384] + expected[:128]), ("after", expected)]:
    Path(name + ".jsonl").write_text("".join(
        json.dumps({"case_id": key, "success": False}) + "\n" for key in ids
    ))
Path("suite.toml").write_text("version=1\ncases=" + json.dumps(expected))
assert_audit("after.jsonl", plan="suite.toml")
```

```sh
roborundiff audit before.jsonl --plan suite.toml  # expected exit 2
roborundiff audit after.jsonl --plan suite.toml   # expected exit 0
```

## Historical files and integration cost

The [manifest](validation-0.7.csv) fixes commits, parents, GitHub file links, SHA-256 digests, selected identity columns and results. We selected projects with public evaluation files, outside the seven used for 0.6.0. A submission contributes at most one selected file. Of 43 changes in 12 repositories, 38 add files and five update an existing file. All five updates come from microVLA. Some rows recur across revisions. We froze the reference labels before the original 0.6.0 audit. This repeat is a regression test on known data.

| Path | Outcome |
| --- | --- |
| Original files with automatic readers or the existing ManiSkill selector | Both versions rejected all 43. Rejection alone does not identify an upstream bug. |
| Explicit `--id` on 16 CSV and 18 JSONL files | 34/34 across eight projects matched reference identities, row counts and success counts, covering 19,209 rows. No external conversion step. |
| Remaining nine files | Nested summaries, alternative verdicts, or extra identity metadata need project-specific handling. |
| Custom projections for all 43 files | Both accepted 42. Intentional repeats without a row-level replicate ID remained ambiguous. |

To repeat a flat-file check, download the linked file at its pinned SHA, verify the digest and pass `audit_id_columns` to `roborundiff audit FILE --id COLUMNS --json`. Use the default `success` field. Compare `episodes` and `successes` with the manifest. A pass checks the selected projection only. For example, [this single-row video run](https://github.com/redabens/wm-delay-robustness/blob/fd9c10afbb587a55861f8d78a82699883713503d/results/video_jepa_wm_wall_replan2_delay4_comp_seed1_ep4/summary.json) was explicitly partial.

Only three child commits had all visible checks green, including one build/deploy workflow. One had a failure and 39 had no visible checks at collection time. No new defect in this sample was independently confirmed as missed by green CI. We measured file compatibility, not human setup time, adoption or production error rates.

## Adding models without weakening existing checks

In [one microVLA change](https://github.com/KhushiJ2911/microVLA/commit/efbb84d8d5073bfeb1fe197ae22eb3e71c5064bd), six arms became eight. None of the original 600 rows changed. Across five such changes, strict comparison blocked all five expansions. Separating arms manually in 0.6.0 also worked. With 0.7.0, one command handled the original files.

```sh
roborundiff audit current.jsonl --baseline previous.jsonl --group-by arm --id task_id,init_index
```

All five expansions passed. Removing one old trial or a whole old arm while retaining the additions blocked all ten controls. A reviewed exact plan still enforces its complete set.

## Controls

We repeated 100 original audit paths and 186 controls, then checked direct mapping and grouping. Reordering passed on all 34 flat inputs, one of which had a single row. On the other 33, replacing the last row with the first kept the count fixed and triggered a duplicate rejection every time. With a pre-injection case list, 0.7.0 also identified the missing trial in all 33. Removing a trial on one side blocked 33/33. Removing it on both sides passed 33/33 without a list and blocked 33/33 with the list. A pre-injection reference establishes the artificial deletion only. Real omissions shared by both runs still require an independent schedule.
