# Check robot evaluations after a code change

Run the project's own evaluator first. Keep one reviewed reference outside the working directory. Decide [when a failed trial should block the change](audit.md#choose-what-blocks-a-pull-request) before comparing results. A useful first suite includes a stable success, a known failure and a previously fixed case. Choose a size your team will actually rerun.

| Evaluation | Keep | Integration | Evidence here |
| --- | --- | --- | --- |
| LeRobot | `eval_info.json`, optional `task_descriptions.json` | Direct `check` or `diff` | [Two public PushT comparisons](#replay-pusht), multi-task contract tests |
| OpenPI with LIBERO | One client log and its seed per run | [`audit --format openpi`](#openpi) | Client loop with a test policy |
| Upstream LIBERO | Final vector outcomes and selected initial states | [Experimental save hook](#libero) | Synthetic vector tests |
| RobotUse | Each episode's summary and verifier | [`audit --format robotuse`](#robotuse) | Runtime writer with controlled outcomes |

See [direct inputs and paired reports](native-audit.md) for ManiSkill, robomimic and OpenPI reproduction projects. The optional JSONL export scripts below require the source checkout and an installed RoboRunDiff. Use a separate Python 3.11+ environment for RoboRunDiff. No training libraries, models or simulators run inside the comparison.

## PR evidence audit

Start with a [reviewed schedule](audit.md#start-with-the-evaluation-schedule). Choose the command that fits your job.

| CI requirement | Command |
| --- | --- |
| Check planned trials and required evidence. Allow outcomes to vary. | `roborundiff audit runs/current --plan roborundiff.toml` |
| Also block a success turning into a failure on a comparable trial. | `roborundiff audit runs/current --plan roborundiff.toml --baseline runs/base` |

The baseline alone cannot reveal shared omissions. For [pytest and the Action](audit.md#pytest-and-github-actions), omit the baseline for integrity only. Keep exact replay for reviewed fixtures.

## Offline replay

For deterministic readers, exporters and evaluators, keep a tiny reviewed set of successes, failures and evidence gaps. Use `roborundiff record tests/robot` once on the current directory of episodes. Inspect the generated `tests/robot.rrd.json` before committing it. Use `roborundiff replay tests/robot` or run `python -m pytest -q` with `roborundiff[pytest]` installed. To change the expectation deliberately, record to `--out proposed.json` outside the run, review the diff, then replace the old snapshot yourself.

**Test the producer.** Replaying the same static files tests only the reader and recorded evidence. Exercise changed project code before the assertion. For example, from a source checkout with a complete, sanitized [RobotUse directory](#robotuse) in `tests/session`, prepare an expectation once.

```bash
python examples/export.py robotuse tests/session --out reviewed.jsonl
roborundiff record reviewed.jsonl --out tests/expected.json
```

Save this test in `tests/test_export.py` and run `python -m pytest -q`. The exporter must write a fresh result on every invocation.

```python
import subprocess
import sys

from roborundiff import assert_replay


def test_export(tmp_path):
    current = tmp_path / "robot.jsonl"
    subprocess.run(
        [sys.executable, "examples/export.py", "robotuse", "tests/session", "--out", current],
        check=True,
    )
    assert_replay(current, snapshot="tests/expected.json")
```

| Question | Behavior |
| --- | --- |
| Which files does pytest collect? | One test per `*.rrd.json` under the selected paths. `tests/x.jsonl.rrd.json` reads `tests/x.jsonl`. Reserve the suffix for companions. Choose another filename for explicit assertions. If plugin autoload is disabled, load `-p roborundiff.pytest_plugin` explicitly. |
| Which fields can change? | Order and source locators can change freely. The snapshot compares evaluator outcomes, claims, endings, counts, conditions, initial state, receipt status and smoke limit by ID. A known conflict passes replay when preserved. Use `check` to flag the conflict itself. |
| What do exit codes mean? | Replay CLI and Action return 0 for identical evidence, 1 for changed fields, 2 for invalid data or a different case set. Both failure categories fail a pytest item. A blank run cannot pass. |
| How do selectors work? | Record with `--task` for anonymous LeRobot inputs or `--model` for RoboTwin. The snapshot retains the selector. For snapshots recorded with `--meta DIR`, provide the local directory again with `replay --meta DIR`, `assert_replay(..., meta=...)` or `pytest --roborundiff-meta DIR path/to/run.rrd.json`. Select those snapshots separately. Install `roborundiff[parquet,pytest]` for Parquet tests. |
| What leaves the machine? | The tool reads local data. Snapshots can contain case IDs, instructions and conditions. Logs and job summaries can expose values and source references. Review them before sharing. |

The [four-case fixture](../tests/robot/README.md) includes a recovered conflict. Its expected fields were independently extracted with version 0.3.0. The [first PR run](https://github.com/remote-controlled-man/roborundiff/actions/runs/51380043012) deliberately dropped a claim. The [second run](https://github.com/remote-controlled-man/roborundiff/actions/runs/51380245831) restored it with no change to the snapshot. These are retrospective controls. No policy inference or simulation runs during replay.

## Check a single run

Run `roborundiff check runs/candidate --expect 10` right after evaluation. Omit the count if the plan is open-ended. Add `--markdown` for a job summary. One run has no baseline, so every confirmed false success is a finding (exit 1). A failed task alone is not a regression. Missing claims, unknown verdicts, cap endings and missing assessment receipts remain visible. Missing or invalid evaluator results, empty inputs, duplicate identities and count mismatches return 2. The summary shows up to ten conflicting episodes and three examples per receipt status.

For a single RoboTwin model, install `python -m pip install 'roborundiff[parquet]'` and supply `--model`. Add `--meta PATH` to recover empty receipts from the matching local shards. [Reproduce the shake-bottle case](evidence.md#the-missing-receipt).

## Daily loop

1. Pin task selection, seed, initial states, reset mode, environment and evaluator revisions, control mode and budgets. Record the policy version and intentional change. Retain the raw inputs privately.
2. On a small change, rerun the same short suite. Compare **reference first**. Use the count you planned before the evaluation. Example for ten cases in prepared directories with only supported files.

```bash
roborundiff check runs/reference runs/candidate --expect 10
```

3. If a case changed, go to the two source locations. For all cases run `roborundiff diff runs/reference runs/candidate --out review-42` and open `review-42/index.html`. Look at changed conditions, missing claims and unpaired IDs before attributing a change to the policy.
4. Rerun unstable cases together with an unchanged control. Use the full benchmark and repeated seeds for performance decisions. Promote a new baseline through review and keep the old one available.

`check` returns **0** for full observed overlap without regressions, new conflicts or claim loss, **1** for any of these findings and **2** for invalid evidence, mismatched coverage, an unexpected count or an I/O error. A gain cannot cancel a regression. A first observed or persistent conflict, changed condition or call-budget overrun alone is advisory. `--expect` checks cardinality. Replacing the same case on both sides with another case still requires an independent case list to detect.

## Claim coverage

For a paired review, `roborundiff check runs/reference runs/candidate --integrity` keeps raw loss counts but only blocks unexplained losses, regressions and new conflicts. The default remains strict. In a saved comparison use `--fail-on unexplained-claim-loss` instead of `--fail-on claim-loss` to select the narrower loss gate.

| Candidate without a claim | Integrity mode |
| --- | --- |
| Independent success with `ended_by=benchmark_end` and `end_reason=success` | Advisory |
| Evaluator failure with `end_reason=context_cap` or `step_limit` | Advisory, inspect the budget |
| Unknown verdict, unverified terminal assessment or other missing claim | A lost explicit verdict blocks |

The classifications explain how the run ended. They cannot establish the cause of missing telemetry. A regression still blocks even if the candidate hit a cap. Use the default if a final verdict is required on every case.

Read the counts before comparing conflicts. For example, `Claim coverage 47/300 → 32/300 · Both 9/300` means only nine cases have explicit agent verdicts in both runs. On 38 cases an existing verdict disappeared. The net decrease of 15 hides 23 newly recorded claims on other cases. [RoboTwin evidence](evidence.md#can-an-agent-report-success-when-the-robot-failed)

Starting with 0.2.1, `check` treats each lost explicit verdict as a finding. This also applies when a task improves. Check the logger and any explicit abstentions before attributing a loss to the agent. Missing or `unknown` on both sides leaves the task comparison usable. A missing evaluator result still invalidates the input.

If a candidate claims success despite failure, a successful baseline or an explicit baseline failure claim rules out a previous conflict. If the baseline failed without an explicit claim, the conflict is first observed. Review it even when `check` returns 0. To require review of all four findings, use a fresh report directory and repeat the flag.

```bash
roborundiff diff runs/reference runs/candidate --out review-42 \
  --fail-on regression --fail-on new-conflict \
  --fail-on claim-loss --fail-on first-observed-conflict
```

For the 0.2.0 finding policy, select regression, new-conflict and first-observed-conflict only. `diff` checks unmatched keys automatically. Use `check --expect` separately to verify a planned count.

## LeRobot

Since 0.3.0 both a directory and a file named `eval_info.json` read adjacent `metrics.json` and `task_descriptions.json`. The [CI metrics writer](https://github.com/huggingface/lerobot/blob/main/scripts/ci/parse_eval_metrics.py#L129-L151) records checkpoint revision, simulator tag, commit and step cap. A [smoke evaluation](https://github.com/huggingface/lerobot/blob/main/docs/source/adding_benchmarks.mdx#L139-L146) checks the pipeline. Inspect it with a one-run check. A paired comparison involving smoke data returns 2 before calculating policy differences. Our replay used public PushT episodes with constructed CI metadata.

[Training](https://github.com/huggingface/lerobot/blob/e536ac5e4b6f692a05f69b40078ea16ce2faa8fd/src/lerobot/scripts/lerobot_train.py#L970-L1008) can log periodic metrics. The [standalone evaluator](https://github.com/huggingface/lerobot/blob/e536ac5e4b6f692a05f69b40078ea16ce2faa8fd/src/lerobot/scripts/lerobot_eval.py#L975-L987) writes per-run JSON. Keep it alongside the [CI artifacts](https://github.com/huggingface/lerobot/blob/e536ac5e4b6f692a05f69b40078ea16ce2faa8fd/.github/workflows/benchmark_run.yml#L122-L139) before the [metrics parser](https://github.com/huggingface/lerobot/blob/e536ac5e4b6f692a05f69b40078ea16ce2faa8fd/scripts/ci/parse_eval_metrics.py#L62-L77) reduces the result to aggregate values.

For a short LIBERO run in an already configured LeRobot environment, use a fixed task and a single batch per task. Set `POLICY` and a fresh `OUT` for each run. The flags follow the [upstream evaluation guide](https://github.com/huggingface/lerobot/blob/e536ac5e4b6f692a05f69b40078ea16ce2faa8fd/docs/source/libero.mdx#L139-L147).

```bash
lerobot-eval --policy.path="$POLICY" --output_dir="$OUT" \
  --env.type=libero --env.task=libero_object --env.task_ids='[0]' \
  --env.init_states=true --seed=7 --eval.batch_size=2 --eval.n_episodes=2

# After running both evaluations, in the RoboRunDiff environment
roborundiff check runs/reference runs/candidate --expect 2
```

Tasks can finish [out of order](https://github.com/huggingface/lerobot/blob/e536ac5e4b6f692a05f69b40078ea16ce2faa8fd/src/lerobot/scripts/lerobot_eval.py#L1231-L1244). The multi-task reader pairs recorded task group, task ID, episode index and seed. The adjacent description file supplies instructions for named evaluation files and directories. A matching instruction says nothing about reset equivalence. LIBERO’s [initial-state selection](https://github.com/huggingface/lerobot/blob/e536ac5e4b6f692a05f69b40078ea16ce2faa8fd/src/lerobot/sim/integrations/libero.py#L375-L382) depends on the sub-environment and reset stride. Missing seeds and success-only arrays are insufficient. If a single-task file has no task name in the metrics, verify task identity externally and supply `--task`.

## Replay PushT

These public files have 500 episodes each. VQ-BeT and the original Diffusion Policy evaluation share indices and seeds 100000–100499. Their recorded successes go from 285 to 321. **88 successes became failures and 124 failures became successes.** The other 197 pairs succeeded twice and 91 failed twice. These are different policies with incomplete environment metadata. The direction is chosen for illustration.

The other Diffusion Policy file has the same indices and seeds 1000–1499. Its 327 successes cannot be compared episode by episode with VQ-BeT. The second check rejects all 500 apparent row matches.

```bash
data=$(mktemp -d)
tail -n +2 docs/pusht.tsv | while read -r file digest url
do
  curl -fsSL --retry 2 "$url" -o "$data/$file" || exit 1
  printf '%s  %s\n' "$digest" "$data/$file" | shasum -a 256 -c - || exit 1
done

# Expected status 1, with 500 pairs
roborundiff check "$data/vqbet.json" "$data/diffusion.json" --task pusht --expect 500

# Expected status 2, no shared case IDs
roborundiff check "$data/vqbet.json" "$data/other-seeds.json" --task pusht
```

The [manifest](pusht.tsv) pins all three Hugging Face LeRobot files by revision and SHA-256. Source terms apply separately. The [other 3,200 pairs](evidence.md) are independent comparisons.

## OpenPI

OpenPI separates the [policy server and the evaluation client](https://github.com/Physical-Intelligence/openpi/blob/215abfb217dbac7d5f1273282331b9b1866c0479/examples/libero/README.md#L39-L63). A change in a server checkpoint, preprocessing or action chunk can affect the outcome. The [LIBERO client](https://github.com/Physical-Intelligence/openpi/blob/215abfb217dbac7d5f1273282331b9b1866c0479/examples/libero/main.py#L81-L103) selects `initial_states[episode_idx]` and restarts its displayed episode counter at one per task. Capture the client's stderr too. Use a fresh log and video directory on each run.

```bash
# Server environment, separate terminal
uv run scripts/serve_policy.py --env LIBERO

# Client environment. Repeat for the second policy with a new OUT.
mkdir -p "$OUT"
python examples/libero/main.py --seed 7 --video-out-path "$OUT/videos" > "$OUT/client.log" 2>&1
```

If the runs used the same verified seed, use one command. The log omits the seed.

```bash
roborundiff audit runs/next/client.log --baseline runs/base/client.log --format openpi --seed 7
```

For portable JSONL files, supply the actual seed to each export independently.

```bash
python examples/export.py openpi runs/base/client.log --seed 7 --out base.jsonl
python examples/export.py openpi runs/next/client.log --seed 7 --out next.jsonl
roborundiff check base.jsonl next.jsonl
```

The [exporter](../examples/export.py) expects one default-format client log with suite, repeated task, episode, success and final total. It rejects caught exceptions, missing totals, repeated ordinals and unsupported verdicts. The [writer](https://github.com/Physical-Intelligence/openpi/blob/215abfb217dbac7d5f1273282331b9b1866c0479/examples/libero/main.py#L160-L186) can still print a verdict after catching an exception. Video names reuse the task and outcome across trials. Keys include suite, exact task text, zero-based state index and declared seed. Verify that the task text is unique and the initial-state files are the same. Line numbers count carriage returns in progress output as line breaks.

## LIBERO

Upstream continual training saves [result matrices](https://github.com/Lifelong-Robot-Learning/LIBERO/blob/8f1084e3132a39270c3a13ebe37270a43ece2a01/libero/lifelong/main.py#L177-L214). The [standalone evaluator](https://github.com/Lifelong-Robot-Learning/LIBERO/blob/8f1084e3132a39270c3a13ebe37270a43ece2a01/libero/lifelong/evaluate.py#L245-L296) saves loss and success rate. Neither summary recovers which vector slot failed. RoboRunDiff never deserializes PyTorch files. The separate [LIBERO Imitation Study](evidence.md) already exports per-episode outcomes.

For future runs copy [libero_export.py](../examples/libero_export.py) beside `libero/lifelong/evaluate.py` in a local checkout. Import `save_episodes` from that module. Insert this call at the same indentation as `success_rate = num_success / env_num` just before that line.

```python
from libero_export import save_episodes

save_episodes(
    save_folder,
    suite=args.benchmark,
    task_id=args.task_id,
    task_file=task.bddl_file,
    seed=cfg.seed,
    indices=indices,
    dones=dones,
    max_steps=cfg.eval.max_steps,
)
```

Run the existing evaluator with separate `--save_dir` directories. Use `roborundiff check runs/base runs/next --expect 20` for one task with the pinned evaluator's 20 slots. The helper creates one fresh JSONL file beside each stats file. Repeated initial states stay distinct through the vector slot. Each outcome is the accumulated done flag. Batch-wide steps cannot establish a per-episode completion time. Keep task ordering and state files fixed.

## RobotUse

The [RoboLab launcher](https://github.com/robotuse-team/RobotUse/blob/60bdf7b31b9a9a45dbc4809d678c008c724f465b/README.md#L63-L69) uses one new output directory per episode. A dry run validates configuration only. Keep the results of full tasks, whether launched directly or through the [UI wrapper](https://github.com/robotuse-team/RobotUse/blob/60bdf7b31b9a9a45dbc4809d678c008c724f465b/src/ui/runner.py#L226-L259). Compare a single directory, a UI run with an `episode/` subdirectory, or a parent containing only immediate run directories.

```bash
roborundiff audit runs/next --format robotuse --baseline runs/base
```

For portable JSONL files, run the following from the source checkout.

```bash
python examples/export.py robotuse runs/base --out base.jsonl
python examples/export.py robotuse runs/next --out next.jsonl
roborundiff check base.jsonl next.jsonl
```

The [runtime](https://github.com/robotuse-team/RobotUse/blob/60bdf7b31b9a9a45dbc4809d678c008c724f465b/src/runtime/episode.py#L240-L251) separates session termination from Prime's [explicit finish](https://github.com/robotuse-team/RobotUse/blob/60bdf7b31b9a9a45dbc4809d678c008c724f465b/src/backend/controller.py#L672-L675). A session can complete with a failed claim. The exporter uses `summary.json` → `orchestrator_result.status` for the claim and [`verifier.json`](https://github.com/robotuse-team/RobotUse/blob/60bdf7b31b9a9a45dbc4809d678c008c724f465b/src/runtime/episode.py#L290-L301) → `task_success` for the independent outcome. Missing claims remain unknown. A successful grasp, reward or tool call cannot substitute for task completion.

Keys include environment, robot profile, task and seed. When present, the exporter preserves motion speed, task runner, multiview, model, provider and the manipulation playbook's version and SHA-256 as conditions. Review restart history, GPU selection and simulator budgets separately. When upgrading the exporter, regenerate both sides with the same version and review added conditions before replacing a snapshot. Export fails on incomplete verdicts, inconsistent summaries, partial task modes and duplicate identities. Use a fresh destination for each export and stop if the producer or exporter fails.

## GitHub Actions

Use this workflow with a reviewed `tests/robot.rrd.json` and a corresponding `tests/robot` directory. The composite action uses its own source and the runner's Python 3.11+. It installs nothing and needs no write token. Add your exporter step before the action when testing the producer. Keep trusted expectations under review, especially when the PR can edit both inputs.

```yaml
name: Robot evidence
on: pull_request
permissions:
  contents: read
jobs:
  replay:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
      - uses: remote-controlled-man/roborundiff@v0.9.0
```

For another layout set `with.run` to the current run and optionally `with.snapshot` to the reviewed JSON. On Parquet inputs install `duckdb>=2.0.1,<3` in the runner's Python first. Pass a local `meta` path for receipt recovery. For a single evaluation, choose `mode: check` with `run` and optionally `model`. With two prepared runs, replace the last step above with this one.

```yaml
- uses: remote-controlled-man/roborundiff@v0.9.0
  with:
    mode: check
    baseline: runs/reference
    run: runs/candidate
    expect: "10"
```

The [action inputs](../action.yml) also support `integrity: true` for paired checks, `task` for anonymous LeRobot files and both RoboTwin model selectors. The step writes a summary, sets the numeric `exit-code` output and fails on 1 or 2. Branch protection is managed by your repository.

### Advisory comparisons

In an existing evaluation job, install a reviewed RoboRunDiff wheel and fetch the fixed reference from a trusted artifact. Keep policy evaluation in its own environment. The comparison needs only the two result sets. Use a [job summary](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands#adding-a-job-summary) when case IDs, task text and file names are appropriate for everyone who can see that run. No PR write permission is needed.

```yaml
- name: Compare ten fixed robot cases
  shell: bash
  run: |
    status=0
    summary=$(roborundiff check runs/reference runs/candidate --expect 10 --markdown) || status=$?
    printf '%s\n' "$summary" >> "$GITHUB_STEP_SUMMARY"
    if [ "$status" -eq 1 ]; then
      echo "Review changed episodes in the job summary"
    else
      exit "$status"
    fi
```

This advisory step keeps invalid comparisons blocking. For a reviewed deterministic suite, replace the entire `if` block with `exit "$status"` to block on findings too. Avoid `continue-on-error` here because it also hides broken evaluations. Keep noisy policy comparisons advisory.

## Evaluate adoption

Try two consecutive changes in one team's existing PR workflow. Record time from finishing evaluation to locating a changed trial, any manual conversion, invalid comparisons, and whether the reviewer used the tool again without a reminder. Compare against the same team's existing metrics view. A useful result is a concrete case that changed a review decision. Track false alarms separately. No usage telemetry is built in.
