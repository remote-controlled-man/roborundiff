# How 512 LIBERO results covered only 384 of 500 planned starts

A counter can reach 512 while **116 planned starts are still missing**. In a controlled replay of an older RLinf scheduler, the last batch repeated the first. [RLinf fixed the scheduling issue in #1289](https://github.com/RLinf/RLinf/pull/1289). The lesson for any parallel evaluator is to compare the IDs that contributed to the score with the IDs it promised to evaluate.

[Recount offline](#recount-offline) · [Replay upstream code](#replay-upstream-code) · [Check your own run](#check-your-own-run) · [Discuss an evaluation](https://github.com/remote-controlled-man/roborundiff/issues/5)

![For 1, 2, 4 and 8 ranks, different regions of the same 500-start schedule are missing. After the fix every start counts once.](rlinf-coverage.svg)

Each horizontal position is one planned start, ordered by trial index and then task. In each historical run, **128 IDs counted twice, 256 once and 116 never**. Only **18** of the missing IDs were common to all four partitions. Identical coverage percentages can hide different test sets.

## Where the last batch went

The [DreamZero evaluation configuration](https://github.com/RLinf/RLinf/blob/5d75412a245847a2b293a7498574dc67b46dea78/evaluations/libero/libero_spatial_dreamzero_eval.yaml#L37-L51) specifies 128 parallel environments and 1,920 steps with a 480-step horizon. In this replay every slot completes together, giving four waves. The suite has ten tasks with 50 starts each.

With one rank, positions in [the interleaved pool](https://github.com/RLinf/RLinf/blob/5d75412a245847a2b293a7498574dc67b46dea78/rlinf/envs/libero/libero_env.py#L420-L430) are zero-based.

| Wave | Requested | Old positions counted | New distinct starts | Cumulative coverage |
| ---: | ---: | --- | ---: | ---: |
| 1 | 128 | 0–127 | 128 | 128/500 |
| 2 | 128 | 128–255 | 128 | 256/500 |
| 3 | 128 | 256–383 | 128 | 384/500 |
| 4 | 128 | 0–127 again | 0 | 384/500 |

There were 116 positions left, too few for a full request. [The old selector](https://github.com/RLinf/RLinf/blob/5d75412a245847a2b293a7498574dc67b46dea78/rlinf/envs/libero/libero_env.py#L455-L468) rewound before serving the request. Subtracting 500 from 512 gives a surplus of 12 records. It hides **128 repeats minus 116 omissions**.

After the fix, [the scheduler distributes starts across ranks](https://github.com/RLinf/RLinf/blob/888c76fa1ead1d7cf28cd035ec4b64910a6b0cd3/rlinf/envs/libero/utils.py#L200-L247) and [the counting mask](https://github.com/RLinf/RLinf/blob/888c76fa1ead1d7cf28cd035ec4b64910a6b0cd3/rlinf/envs/libero/libero_env.py#L792-L825) tells the collector which completions contribute. The final wave adds 116 starts and excludes 12 slots. A later [exhausted-slot fix](https://github.com/RLinf/RLinf/pull/1934) illustrates why a physical reset can legitimately repeat. Audit the scored attempts.

## Recount offline

Use Python 3.11 or later. If you already have a checkout, skip the first two lines and run from the repository root. Once you have the files, this path needs only the standard library.

```sh
git clone --depth 1 https://github.com/remote-controlled-man/roborundiff.git
cd roborundiff
python examples/rlinf_coverage.py
```

For each rank count (1, 2, 4 and 8), expect the same pair of totals.

```text
ranks version recorded unique repeats missing unexpected
1 before 512 384 128 116 0
1 after 500 500 0 0 0
```

The [trace](rlinf-trials.csv) contains the eight outputs of the replay. Each row is a zero-based wave and global slot. For `r` ranks, each rank owns `128 / r` consecutive slots. Columns such as `before_4` store a counted ID (`t3/i38` means task 3, initial-state index 38) or `-` for an excluded slot. Compare the first slot in waves 0 and 3. The single-rank case returns to `t0/i0` before the fix and advances to `t4/i38` after it.

To independently check the overlap in the figure, paste this into Python at the repository root.

```python
import csv
from pathlib import Path

with Path("docs/rlinf-trials.csv").open() as stream:
    rows = list(csv.DictReader(stream))
plan = {f"t{t}/i{i}" for i in range(50) for t in range(10)}
gaps = [plan - {r[f"before_{n}"] for r in rows} for n in (1, 2, 4, 8)]
assert [len(g) for g in gaps] == [116] * 4
assert len(set.intersection(*gaps)) == 18
```

## Replay upstream code

This optional path compares **every counted ID and excluded slot** with the trace. It executes selected methods from local copies of two fixed RLinf revisions. Review the [replay script](../examples/rlinf_coverage.py) before running it. The script refuses any source whose SHA-256 differs from its pinned value. It makes no network calls.

In a clean Python 3.12 virtual environment on macOS or Linux, run the following from the repository root. Downloading NumPy and the four files requires network access once.

```sh
python -m pip install numpy==2.5.5
src=$(mktemp -d)
before=https://raw.githubusercontent.com/RLinf/RLinf/5d75412a245847a2b293a7498574dc67b46dea78
after=https://raw.githubusercontent.com/RLinf/RLinf/888c76fa1ead1d7cf28cd035ec4b64910a6b0cd3
curl -fsSL "$before/rlinf/envs/libero/libero_env.py" -o "$src/base.env.py"
curl -fsSL "$after/rlinf/envs/libero/libero_env.py" -o "$src/fix.env.py"
curl -fsSL "$after/rlinf/envs/libero/utils.py" -o "$src/fix.utils.py"
curl -fsSL "$before/evaluations/libero/libero_spatial_dreamzero_eval.yaml" -o "$src/libero_spatial_dreamzero_eval.yaml"
python -I examples/rlinf_coverage.py --sources "$src"
```

Expect `Verified all eight traces with both constant outcomes.` The harness uses RLinf's ID allocation, trial lookup and reset methods. It supplies a ten-by-fifty task inventory, substitutes an in-memory reset for the simulator and completes all slots together. It runs each partition once with all verdicts false and once with all true. The counted identities are unchanged.

[The original report](https://github.com/RLinf/RLinf/issues/1273) motivated this replay. These are **reconstructed scheduling events**. We had no original rollout logs, ran no model or physics, and cannot infer the impact on a checkpoint's score. The results apply only to these two revisions and the modeled settings.

## Inspect the individual findings

Optional, in a fresh directory name such as `trial-audit`. The exported JSONL uses a constant false outcome solely to exercise coverage. The expected list comes from the suite inventory.

```sh
python -m pip install roborundiff==0.7.0
python examples/rlinf_coverage.py --out trial-audit
roborundiff audit trial-audit/before_1.jsonl --plan trial-audit/plan.toml --json
```

The last command deliberately exits **2**. Check `coverage` and the `duplicate_case` and `missing_case` findings. The first repeated ID is on lines 1 and 385. Then run the fixed case separately.

```sh
roborundiff audit trial-audit/after_1.jsonl --plan trial-audit/plan.toml
```

Expect **500/500** and exit **0**. Removing repeats before auditing would discard the evidence of repetition. Without an independent plan, 384 distinct rows alone cannot identify the 116 missing starts.

## Check your own run

1. Keep a list of intended identities from the launcher. Include a pass or replicate ID for planned repeats.
2. Capture the actual task and start ID at reset, then retain the corresponding counting decision. A seed or a row number alone cannot prove the physical start.
3. Count extra occurrences and compare the observed set with the planned set in both directions. Check this before interpreting changes in success rate.

[Read a CSV or JSONL directly](tables.md) · [Audit a native export](native-audit.md) · [Ask about your file layout without uploading it](https://github.com/remote-controlled-man/roborundiff/issues/5)
