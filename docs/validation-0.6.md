# Robot evaluation audits across seven projects

**A plan made the biggest difference for coverage.** On the same 11 historical missing-case examples, parent-only comparison missed ten. A reviewed case list in 0.5.0 and an independent schedule in 0.6.0 each caught all eleven. The new checks also caught a signed score reversal and mixed trajectory columns on separate controls.

## What changed with the evidence held fixed?

We replayed the [44 direct parent and child pairs](validation-0.6.csv) on CPU. Six projects contributed history. The seventh, official OpenPI, contributed a pinned client test. We ran the original audit paths again, then applied [direct inputs and plans](native-audit.md) to fresh fixture outputs. The first pass reproduced all 61 archived CLI exit codes and previous JSON fields. The second pass tests what changes when the tool sees new evidence.

| Selected evaluator path | Pairs | Comparable | Direct input in the second pass |
| --- | ---: | ---: | --- |
| [LeRobot](https://github.com/huggingface/lerobot/tree/e536ac5e4b6f692a05f69b40078ea16ce2faa8fd) | 12 | 3 | Aggregator with 500 [public PushT episodes](https://huggingface.co/lerobot/vqbet_pusht/resolve/7ce0176df21f24097fec4f1d3ffbb95573eaffc3/eval_info.json), 285 wins |
| [RobotUse](https://github.com/robotuse-team/RobotUse/tree/60bdf7b31b9a9a45dbc4809d678c008c724f465b) | 3 | 3 | Runtime writer, three controlled verdicts and finish states |
| [OpenPI reproduction](https://github.com/Jinfeng50/openpi-libero-reproduction/tree/ee13540b841a17716fd1d9c390cf39501bb28bf9) | 5 | 5 | NPZ writer and paired CSV, one of each pair outcome |
| [robomimic](https://github.com/ARISE-Initiative/robomimic/tree/d309eaecc18acf4152a830a895a6984b8ac71b05) | 8 | 8 | Six keyed rollout statistics from training and checkpoint entry points |
| [ManiSkill](https://github.com/mani-skill/ManiSkill/tree/62ff3a5896b4d5b4cf0ac4c8d79afe600c9404a3) | 8 | 7 | Two trajectories from the recorder with HDF5 and metadata |
| [Meta-World](https://github.com/Farama-Foundation/Metaworld/tree/a7b2ffe547ef957503bc31c09fea43527c24cc38) | 8 | 8 | Two distinct tasks, three trials each, test-only identity markers |
| [Official OpenPI](https://github.com/Physical-Intelligence/openpi/tree/215abfb217dbac7d5f1273282331b9b1866c0479) | 0 | 0 | Two trials with controlled policy output, plus an exception path |

Both approaches produced **zero false blocks on 34 eligible ordinary comparisons**. A RobotUse playbook change raised the only advisory. Nine LeRobot parents lacked per-episode identities. A strict plan blocked eight still-unverifiable children and accepted one restoration. One ManiSkill parent had ambiguous seeds. These ten were ineligible before counting false blocks. See the CSV for each decision. The same upstream code can contribute both an ordinary comparison and a targeted challenge.

## What failed under a targeted challenge?

The 16 extra historical cases reuse two failure mechanisms. They are correlated. They do not measure a production miss rate.

| Scenario | Parent only, either version | 0.5.0 reviewed list | 0.6.0 independent schedule |
| --- | --- | --- | --- |
| Seven Meta-World evaluations count only 3 of 12 planned trials | 7 missed | 7 blocked | 7 blocked, each with 9 inherited missing cases |
| Four robomimic evaluations omit the interrupted rollout | 3 missed, 1 blocked | 4 blocked | 3 inherited gaps and 1 new gap, all blocked |
| Four complete robomimic evaluations | 4 passed | 4 passed | 4 passed |
| [Meta-World restores nine trials](https://github.com/Farama-Foundation/Metaworld/commit/72e9f672f7055ba839e7606fbe3f0b5d01e2373c) | False block | Passed | Passed with nine restored IDs |

The shared-task test uses four environments and three trials per environment. Only the fastest environment succeeds, so the corrected denominator changes 3/3 to 3/12. The test controls identity markers. Real evaluators must retain stable IDs. For robomimic the test schedules six ordinary cases and adds one interrupted training rollout. It captures the exception separately. The audit detects missing output but cannot decide how the evaluator should score an exception.

We also repeated **63 synthetic controls** using nine variants on each of seven normalized inputs. Both versions agreed. For example, the independent list catches a common omission, and a field requirement catches a newly missing step count. Changing an existing step count from 11 to 999 still needs strict replay. Required fields check presence.

## Which checks need the raw artifacts?

- **Paired reports.** Ten controlled pairs gave eight baseline and three world-model wins. Reversing the launch order in the original reproduction swapped the report roles and printed +50 percentage points. Both individual outcome audits passed. `reconcile` recovered −50 points from the labelled archives and flagged the incorrect report. It passed the ordinary order and both orders after the local fix. The ten mismatched cells represent one defect.
- **Trajectory columns.** Mixing two unrecorded rewards and two recorded rewards in ManiSkill made the upstream loader associate 101 and 102 with the first two trajectories and fail on the last two. A projected outcome audit passed unless reward was required. The HDF5 adapter flagged both holes automatically. Uniform presence and uniform absence both passed. Require `reward` if an all-absent run should fail.
- **Client errors.** Both the prior exporter and the OpenPI adapter rejected a caught inference exception. Two successful trials still produced only one video in the fixture. A valid log alone cannot detect overwritten video files.

## Integration cost

On one Apple Silicon machine with Python 3.12.14, we compared each small input with itself. The prior CLI path ran the source exporter twice and then audited the JSONL files. The direct path ran one audit and wrote no intermediate files. We alternated versions, discarded a warm-up and took the median of nine timed comparisons including process startup. This measures command overhead, excluding evaluation and installation.

| Path | 0.5.0 | 0.6.0 |
| --- | ---: | ---: |
| RobotUse, three sessions | 84.8 ms | 44.1 ms |
| OpenPI, two trials | 86.5 ms | 42.5 ms |

On already normalized inputs the seven separate CLI medians ranged from 37.8–44.1 ms in 0.5.0 and 41.3–48.0 ms in 0.6.0. The 500-row in-process comparison took about 5.3 ms in each version. Small timings vary with filesystem caches and process startup. The benefit for the two direct paths came from removing two commands. HDF5 and transition inputs require optional dependencies. We did not measure onboarding time or run new policies.

## Recheck the contracts

From the release checkout run the following commands.

```sh
python -m pip install '.[pytest,npz,maniskill]'
python -m pytest -q tests/test_audit.py tests/test_adapters.py tests/test_reconcile.py tests/test_action.py
```

These tests reproduce the decisions on small fixtures. The linked manifest identifies historical inputs. Running those upstream projects requires their own checkouts and environments. The package contains no upstream models, simulators or captured session directories.
