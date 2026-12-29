# Can you trust a 50% robot success rate?

Two tasks, four episodes each. Both exports say **4 out of 8**. If you had time to collect more demonstrations for just one task, which would you pick?

These are **synthetic** fixtures. You can solve them in your browser or use your own validator. No installation, sign-up or upload needed.

| Round | Open the evidence | Make a call before reading the answers |
| --- | --- | --- |
| A | [LeRobot-style JSON](A/eval_info.json) | Which task had fewer successes? |
| B | [Another export](B/eval_info.json) | Would the reported percentages send you to the same task? |
| C | [First run](C/base.csv) · [Second run](C/next.csv) | Do the runs list the same starts? Does either file cover the full schedule? Now open the [pre-run list](C/plan.csv). |

For a local copy, run these commands in a fresh directory with Git. All examples below start in `docs/challenge`.

```sh
git clone --depth 1 https://github.com/remote-controlled-man/roborundiff.git
cd roborundiff/docs/challenge
```

<details>
<summary><strong>Reveal the answers</strong></summary>

**A** · Task 0 succeeded once (25%). Task 1 succeeded three times (75%). Task 0 looks weaker in this small sample. Four trials per task give little confidence about future performance.

**B** · The same episodes are present. Only the two task percentages were swapped. Acting on those percentages alone would send you to task 1. Even averaging the percentages gives the correct overall score.

**C** · Both runs have the same three IDs and the same outcomes in a different order. Both lack `push,12`. You can establish the first fact from the two runs. The second needs the independent schedule. Copying either run to make the schedule would hide the gap. The files do not tell you whether that trial never ran or its result got lost.

</details>

<details>
<summary><strong>Recount with standard Python</strong></summary>

Run this from a shell in the challenge directory. This small check assumes these fixtures use boolean outcomes, exact percentages and one planned attempt per identity.

```sh
python - <<'PY'
from collections import Counter
import csv
import json
from pathlib import Path

for name in ("A", "B"):
    run = json.loads(Path(name, "eval_info.json").read_text())
    for task in run["per_task"]:
        episodes = task["metrics"]["per_episode"]
        wins = sum(row["success"] for row in episodes)
        print(name, task["task_id"], "reported", task["pc_success"],
              "counted", 100 * wins / len(episodes))

def starts(name):
    with open(f"C/{name}.csv", newline="") as f:
        return Counter((row["task"], row["seed"]) for row in csv.DictReader(f))

plan = starts("plan")
print("same starts", starts("base") == starts("next"))
for name in ("base", "next"):
    print(name, "missing", plan - starts(name), "extra", starts(name) - plan)
PY
```

</details>

<details>
<summary><strong>Compare your check with RoboRunDiff 0.8.0</strong></summary>

Use a Python 3.11+ virtual environment. Run the commands individually. The last one intentionally exits with code 1.

```sh
python -m pip install roborundiff==0.8.0
roborundiff audit A/eval_info.json
roborundiff audit B/eval_info.json
roborundiff audit C/next.csv --baseline C/base.csv --id task,seed
roborundiff audit C/next.csv --baseline C/base.csv --id task,seed --plan C/plan.csv
```

| Input | Result | Exit | What to look for |
| --- | --- | ---: | --- |
| A | PASS | 0 | Counts and percentages agree. Coverage is unknown. |
| B | WARN | 0 | Two `pc_success_mismatch` warnings, each 50 percentage points. A green job can still have warnings. |
| C against the first run | PASS | 0 | Three paired outcomes. |
| C with the plan | BLOCK | 1 | One inherited `missing_case` for seed 12. |

</details>

## What happens in a real workflow?

We ran LeRobot’s [CI parser](https://github.com/Nagisa-3000/lerobot/blob/54e2cfb1e4728c10b80ac9f2a433121cc7d1d2d5/scripts/ci/parse_eval_metrics.py#L61-L80) on A and B. Both calls exited 0 and exported 50% across eight episodes. The parser reads the overall rate for its dashboard. Checking task percentages requires going back to the episodes. This experiment only exercises that parser with fabricated inputs. It says nothing about how often a real evaluator writes a bad rate.

With an existing checkout of [the pinned source](https://github.com/Nagisa-3000/lerobot/tree/54e2cfb1e4728c10b80ac9f2a433121cc7d1d2d5), set `LEROBOT` to its root. This writes the generated `metrics.json` files in temporary directories.

```sh
for run in A B; do
  scratch=$(mktemp -d) || exit 1
  cp "$run/eval_info.json" "$scratch/" || exit 1
  python "$LEROBOT/scripts/ci/parse_eval_metrics.py" --artifacts-dir "$scratch" --env pusht --task pusht --policy local/dummy
done
```

[Compare checks across ten projects](checks.md), including cases only the project’s own validator caught. For a historical example, [recount the starts in RLinf's fixed scheduler bug](../rlinf-coverage.md). The replay uses the scheduling code with simulated completions.

## Try an export of your own

Before running another check, write down what you would do based on your current results. [Pick the command for your file](../../README.md#use-your-own-file). Did the additional check change your decision? If your script already caught it, that is useful to know too. [Share a one-line observation or ask a question](https://github.com/remote-controlled-man/roborundiff/issues/5). Keep files and logs local.
