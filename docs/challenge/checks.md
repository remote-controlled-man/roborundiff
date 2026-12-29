# What does a green robot evaluation check actually cover?

**In untouched results, we found no new scoring defect that the original checks missed and RoboRunDiff 0.8.0 caught.** We did reproduce a loss of context in a draft comparison tool and a case where 50 different episode numbers request one reset seed. Both require care when interpreting a score.

[Try the three small cases](README.md) · [Inspect the 55-file sample](exports.tsv) · [Replay a historical scheduling bug](../rlinf-coverage.md)

## Two cases worth testing in your own evaluator

### Could a smoke run be read as a benchmark score?

At [LeRobot #5672](https://github.com/huggingface/lerobot/pull/5672), revision [54e2cfb](https://github.com/Nagisa-3000/lerobot/blob/54e2cfb1e4728c10b80ac9f2a433121cc7d1d2d5/src/lerobot/scripts/lerobot_benchmark.py#L69-L118), the five new benchmark tests passed. We also ran the comparison writer and [evaluation functions](https://github.com/Nagisa-3000/lerobot/blob/54e2cfb1e4728c10b80ac9f2a433121cc7d1d2d5/src/lerobot/scripts/lerobot_eval.py#L929-L989) offline with fixed actions. We intercepted the subprocess, mapped the forwarded flags into a test configuration and supplied scripted transitions. This bypasses real CLI parsing, policy loading and simulation.

| Two episodes per label | Success | Action calls |
| --- | ---: | ---: |
| Succeed on step two | 100% | 4 |
| Same fixture with `--eval.max_episode_steps=1` | 0% | 2 |
| Fail naturally on step one, uncapped | 0% | 2 |

The last two `eval_info.json` files matched after removing three timing fields. Neither the table nor `comparison.json` identified the cap. A paired audit against the first run reported two success-to-failure changes. Attributing those changes to a policy would be wrong. When we ran the **separate** CI parser with the cap explicitly supplied, its `metrics.json` marked the smoke run and the audit compared zero outcomes.

Record the effective step cap after resolving configuration and CLI overrides. A low action count alone cannot identify truncation.

### Do different episode numbers request different resets?

In [wm-delay-robustness](https://github.com/redabens/wm-delay-robustness/blob/189e973f9c55e2b85f2a5e640c9933ec9c1f7ed2/src/wmdelay/config.py#L73-L75), the seed formula multiplies both terms by the base seed. With explicit `--seed 0`, a probe at [reset](https://github.com/redabens/wm-delay-robustness/blob/189e973f9c55e2b85f2a5e640c9933ec9c1f7ed2/src/wmdelay/policy_eval.py#L130-L132) captured 50 zeros across 50 episode indices. Base seeds 1 and 5 each produced 50 distinct arguments. You can check the arithmetic independently.

```python
for seed in (0, 1, 5):
    resets = {(seed * seed + i * seed) % (2**32 - 2) for i in range(50)}
    print(seed, len(resets))
```

The probe stopped at reset. It cannot establish identical trajectories or any impact on published results. Decide whether the protocol requires distinct starts. If it does, audit the reset seed within the environment. Including a unique row number in the identity would mask this particular repetition. Intentional repeats need their own replicate IDs.

## Ten project checks compared

We selected accessible checks and reporting functions, including ones previously studied. We tested their individual paths offline, without running entire CI suites. Each row describes a **controlled change** unless marked historical. A plan gives the auditor more evidence than the results alone. Nothing here estimates how often these failures occur.

| Check and input | What the original path did | What the extra audit saw or missed |
| --- | --- | --- |
| [LeRobot dashboard parser](https://github.com/Nagisa-3000/lerobot/blob/54e2cfb1e4728c10b80ac9f2a433121cc7d1d2d5/scripts/ci/parse_eval_metrics.py#L61-L80), synthetic A and B | Exported 50% for both | Two task warnings in B. An isolated wrong `per_group` success count in another test passed both checks. |
| [action-chunk-reobserve](https://github.com/2181385109/action-chunk-reobserve/blob/4a4e60a0dd3810e5ca28256d53da031d018db8d9/scripts/summarize.py), 50 rows | Recomputed summary still matched when seed 7049 became 7000 | Detected the duplicate. Only the original check caught a stale mean step count. |
| [wm-delay-robustness](https://github.com/redabens/wm-delay-robustness/blob/189e973f9c55e2b85f2a5e640c9933ec9c1f7ed2/src/wmdelay/pusht_report.py#L109-L139), two 10-row files | Still paired by episode after one candidate seed changed | A seed schedule exposed the substitution. A standalone audit passed. |
| [replan-every-k](https://github.com/ATHARVA-87/replan-every-k/blob/83e9eb3b98045615a65eaf0bb4409dedae81c8d6/src/replan/analysis_v21.py), two 300-row files | Matched after both lost the last row | Only a plan found the joint omission. The project also compared continuous coverage, which the audit missed. |
| [codec-in-the-loop](https://github.com/codebymov/codec-in-the-loop/blob/365b1a6f80a2f699b3574da05019b8a23784821f/cil/runner/policy.py), reconstructed inputs from 2,000 rows with synthetic stream metadata | Counted the remaining nine tasks for one condition after removing all 50 rows of the tenth | A ten-task plan found the gap. Only the original check caught a missing camera record. |
| [microVLA](https://github.com/KhushiJ2911/microVLA/blob/efbb84d8d5073bfeb1fe197ae22eb3e71c5064bd/bench/eval_libero.py#L100-L137), 800 dev rows | Removing the same start in eight arms left 792 rows and zero incomplete pairs | The audit alone passed. The six-arm parent exposed six gaps. A list frozen before deletion exposed eight. Only the original check rejected mixed environment seeds. |
| [Modo-Sim](https://github.com/CLICKPCLICK/modo-sim/blob/96c50dcddf775206989b0a8c6fa4f1497283308f/modo_sim/real/protocol.py#L188-L248), 200 synthetic rows from its protocol | Detected missing poses, duplicates, wrong seed, inconsistent coverage and verdict | With policy and pose IDs plus the plan, detected the first two only. Keep the geometry checks. |
| [RLinf](../rlinf-coverage.md), historical scheduler replay | Before the fix, 512 counted entries. After it, 500 | A 500-start plan exposed 128 repeats and 116 missing starts before the fix. All 500 matched after it. |
| [RoboTwin XPolicyLab](https://github.com/RoboTwin-Platform/RoboTwin/blob/11702113eb0ef07d57222e2de88770d020b925c5/scripts/eval_policy_xpolicylab.py#L506-L515), controlled completion messages | Rejected two completions out of three. Accepted three with a repeated ID | The mapped trial list plus plan exposed both the repeat and the missing case. |
| [CARLA leaderboard](https://github.com/carla-simulator/leaderboard/blob/8ee0dcb720224c11eacf9af5493fc0f307aebedb/scripts/merge_statistics.py#L7-L37), route ID checks | A second repetition of route 0 in place of route 1 passed both uniqueness and gap checks | Only an explicit one-pass plan distinguished the schedules. The original gap check caught a jump to route 2 without a plan. |

CARLA input used route IDs from BLUE [run 00](https://github.com/George-Ling3/BLUE/blob/6970cb69e05ef904b37f4264207ea0e1dab35ef2/evaluation_logs/longest/00_res.json) and [run 01](https://github.com/George-Ling3/BLUE/blob/6970cb69e05ef904b37f4264207ea0e1dab35ef2/evaluation_logs/longest/01_res.json) and the [devtest IDs](https://github.com/carla-simulator/leaderboard/blob/8ee0dcb720224c11eacf9af5493fc0f307aebedb/data/routes_devtest.xml) as a test plan. The original IDs matched. We tested the two merge guards and a CSV projection, without assuming those runs used that plan.

## How often could we read an existing LeRobot file?

We took 55 GitHub code search hits for `pc_success` and `per_episode` in `eval_info.json` files, pinned each revision and verified the Git blob. All 55 had distinct bytes. They came from seven repositories, with 26 from a single producer. The [manifest](exports.tsv) records individual outcomes. These are convenience samples and the 974 rows can include reused trials. This file survey is separate from the ten checks above. For each file, we saved an isolated copy as `eval_info.json`, ran the single-file audit before creating any sidecar, then ran the parser on the same bytes.

- Recounting boolean outcomes agreed with all 55 overall and 67 task percentages within 0.0001 percentage points. These files carry no independent proof of full coverage.
- RoboRunDiff 0.8.0 could read 29 files (714 rows) in isolation. We supplied a file-local task label for anonymous exports and did no cross-file matching. The other 26 used `episode_index`. Renaming just that field to `episode_ix` in copies let all 26 pass. Count those as assisted conversions.
- The pinned LeRobot parser accepted 19 files. The other 36 lacked a summary episode count required by this parser. These exports span different schemas. Running the parser offline does not imply that the authors used it.

Keep project checks for protocol semantics. Add a separate expected list when the question is whether every intended start contributed exactly once. For a proposed CI check, rerun the exporter on a fresh change and compare what each check would have changed in review.
