# Three reproducible robot evaluation comparisons

RoboRunDiff was checked against 3,200 paired episodes across three independent public simulation projects. Each row below has a different question and denominator. There is no pooled performance score. All results are retrospective. No new policy, robot or simulator was run.

| Source | Baseline and candidate | What changed |
| --- | --- | --- |
| [Agent-as-Policy · RoboTwin](https://huggingface.co/datasets/Agent-as-Policy/agent-as-policy-sim/blob/0286d531c69037c3a23f25784cc010a58eb20375/README.md) | Qwen3.8-Flash-Next → AGP_Qwen3.6 (SFT) | 144 → 187 successes in 300 pairs. Seven baseline and six candidate success claims conflicted with the evaluator. The sets were disjoint. |
| [LIBERO Imitation Study](https://github.com/NishanthSundaran/libero-imitation-study/commit/23b6695552fb7226ba2a73afa625314dd02cd63c) | Old evaluation → deterministic evaluation | 857 → 850 successes in 900 pairs. Eight gains and 15 losses. |
| [Inkling-MuJoCo](https://huggingface.co/datasets/kratikl/Inkling-MuJoCo/tree/26348aa682bbb4405d0c9ea7b0a214d162774ceb/evaluation/official) | Run 2 → Run 3 at checkpoint 8104 | 1,826 → 1,857 successes in 2,000 pairs. Within 130 calls the counts were 1,826 → 1,703. |

## Can an agent report success when the robot failed?

Yes, relative to the recorded evaluator. The RoboTwin tool acknowledges an agent declaration separately from the benchmark result. Six of the 13 pairs containing conflicts have unchanged task outcomes. Two also have the same end reason and matching recorded conditions.

In 0.2.1, three of the six candidate conflicts qualify as new. The stamp task had succeeded on the baseline, and the baseline had explicitly reported failure on the two shoe tasks. The microwave, fan and phone stand tasks had failed without an explicit baseline claim. Those three are first observed. The 0.2.0 count of six combined both categories. Claim coverage is 47/300 → 32/300, with explicit claims on both sides for nine cases. There are 38 losses of explicit evidence.

The **claims** demo selects these two randomized shoe tasks. In `place_shoe-randomized-016`, seed 100022, both evaluators recorded zero. The baseline reported failure at event 142 in [shard 0012](https://huggingface.co/datasets/Agent-as-Policy/agent-as-policy-sim/blob/0286d531c69037c3a23f25784cc010a58eb20375/robotwin/data/eval-0012.parquet). The candidate reported success at event 136 in [shard 0005](https://huggingface.co/datasets/Agent-as-Policy/agent-as-policy-sim/blob/0286d531c69037c3a23f25784cc010a58eb20375/robotwin/data/eval-0005.parquet). For `place_dual_shoes-randomized-016`, seed 100023, the baseline receipt is truncated after an explicit failure field. Treat that evidence separately.

The 115 pairs matching the recorded caps have 34 → 31 successes. The remaining 185 ran with different cap settings. The authors describe selective reruns. Restricting to the matching subset can bias the ranking. The two models differ in additional ways. The comparison describes two configurations with multiple differences.

## What can you learn from the underlying tool call?

One RoboTwin conflict led to a unit conversion error. For `place_a2b_left-randomized-015`, seed 100019, the task required a bell and a loaf of bread to be less than 50 mm apart along the forward axis. In [shard 0011](https://huggingface.co/datasets/Agent-as-Policy/agent-as-policy-sim/blob/0286d531c69037c3a23f25784cc010a58eb20375/robotwin/data/eval-0011.parquet), events 61 and 62 refer to the same observation, `o77`.

| Evidence | Forward separation |
| --- | ---: |
| Tool measurement using the bell point and the bread pose centre | (0.3029 − 0.2501) m = 52.8 mm |
| Rounded coordinates in the final assessment | (0.303 − 0.250) m = 53 mm |
| Agent's stated result | 5.3 mm |

The agent declared success at 194 of 400 actions. The evaluator recorded failure. RoboRunDiff flags the disagreement and locates the final event. The arithmetic check was manual. Another point in the same measurement would yield 40.7 mm, so the calculation alone cannot establish the actual physical separation or the cause of failure.

## Can identical success rates hide regressions?

The **regression** demo selects ACT task 4, initial state 11 and task 6, initial state 15 at seed 3001. Both evaluations scored 99/100 for that seed. The first task changed to failure and the second to success. Refer to the [earlier records](https://github.com/NishanthSundaran/libero-imitation-study/tree/e6fa39f3adc801e40a186f61a21ed819b708b4d2/results/eval) and [updated evaluation log](https://github.com/NishanthSundaran/libero-imitation-study/blob/23b6695552fb7226ba2a73afa625314dd02cd63c/results/log.md). A changed evaluator can cause changes without a policy update.

## Can a model-call limit change the preferred decoder?

The **budget** demo selects Long task 0, trials 0 and 7. The candidate succeeds in both, requiring 137 and 259 calls. The scenario limit of 130 is the largest observed baseline count. It is an illustrative assumption. Counts use completed trajectories and do not predict adaptation to a different budget. Calls do not measure token cost or latency.

After removing four [fixture-history tasks](https://huggingface.co/kratikl/Inkling-MuJoCo/blob/main/METHODOLOGY.md), 1,800 pairs remain. The change is +25 without the added limit and −71 within it.

## Reproduce with the original files

The [manifest](sources.tsv) pins 27 source files by revision and SHA-256. The download is optional, approximately 191 MB. Review the source terms first. From this checkout, with Python 3.11+, a virtual environment and curl, choose an empty data directory outside the repository.

```bash
python -m pip install '.[parquet]'
data=$(mktemp -d)
tail -n +2 docs/sources.tsv | while read -r file digest url
do
  mkdir -p "$data/$(dirname "$file")"
  curl -fsSL --retry 2 "$url" -o "$data/$file" || exit 1
done
python tests/check_snapshots.py "$data"
```

To keep the three reports, run these commands in the same shell with fresh destination names.

```bash
roborundiff diff "$data/robotwin" "$data/robotwin" --baseline-model Qwen3.8-Flash-Next --candidate-model 'AGP_Qwen3.6 (SFT)' --out review-shoes
roborundiff diff "$data/before" "$data/after" --out review-libero
roborundiff diff "$data/run2" "$data/run3" --max-calls 130 --out review-inkling
```

## Source credit and scope

The bundled examples reconstruct selected observations and shorten their identifiers. They contain no images, video, weights, complete trajectories or copied evaluator code. The Agent-as-Policy authors publish their records and tables under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) as described in the linked data card. Original benchmark assets and third-party files remain subject to their respective terms. The RoboRunDiff software license does not relicense those materials.
