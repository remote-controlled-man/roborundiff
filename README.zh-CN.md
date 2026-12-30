<h1 align="center"><img src="docs/mark.svg" width="38" height="38" align="absmiddle" alt=""> RoboRunDiff</h1>

<p align="center"><strong>机器人 Agent 回归测试</strong><br>
从逐局记录中找出漏跑、重复和成功变失败的场景。支持 CSV、JSONL、pytest 和 GitHub Actions。</p>

<p align="center">
  <a href="https://github.com/remote-controlled-man/roborundiff/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/remote-controlled-man/roborundiff?color=0d7668&amp;label=release"></a>
  <a href="https://github.com/remote-controlled-man/roborundiff/actions/workflows/test.yml"><img alt="Tests" src="https://github.com/remote-controlled-man/roborundiff/actions/workflows/test.yml/badge.svg?branch=main"></a>
  <a href="pyproject.toml"><img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-32638a"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="#快速开始">快速开始</a> · <a href="#检查-csv-和-jsonl">CSV / JSONL</a> · <a href="#检查一次-pr">PR 检查</a> · <a href="#用-pytest-和-github-actions-回放">pytest 与 CI</a> · <a href="docs/workflows.md">接入指南</a> · <a href="docs/formats.md">格式</a> · <a href="docs/evidence.md">案例</a>
</p>

**已有评测结果？** [在本地检查自己的文件](#快速开始) · **手头没有文件？** [直接在浏览器里做三道评测题](docs/challenge/README.md)

[![LeRobot PushT 的 500 对评测记录中，Diffusion Policy 相对 VQ-BeT 新增 124 次成功，丢掉 88 个原本能完成的场景，另 288 对结果不变。](docs/pusht.svg)](docs/workflows.md#replay-pusht)

**多成功了 36 次，却丢掉了原本能完成的 88 个场景。** 每个标记对应一对 [LeRobot PushT 记录](docs/workflows.md#replay-pusht)。左上角的第一个减号是种子 `100000`，VQ-BeT 成功，Diffusion Policy 失败。

## 快速开始

在 Python 3.11+ 虚拟环境中安装。审计在本地读取已有结果，无需重跑模型、启动模拟器或上传文件。

```bash
python -m pip install roborundiff==0.9.0
```

### 用自己的文件

选一行，把示例路径和参数换成自己的。[还没有文件？先跑示例](#试跑内置示例)。

| 手头的文件 | 第一条命令 |
| --- | --- |
| LeRobot，`per_task` 中有逐局结果 | `roborundiff audit eval_info.json` |
| LeRobot 单任务文件，没有 `per_task` 字段 | `roborundiff audit eval_info.json --task pusht` |
| CSV 或 JSONL，每局一行 | `roborundiff audit episodes.csv --id task,init --success won` |
| OpenPI LIBERO 客户端日志 | `roborundiff audit client.log --format openpi --seed 7` |
| RobotUse，同时保存了 `summary.json` 和 `verifier.json` | `roborundiff audit sessions --format robotuse` |

LeRobot 提示需要 `--task` 时，即使只查一个文件，也要填实际任务名。OpenPI 的种子请从启动命令中核实。表格要选出能唯一标识一局的列，计划内重复请加重复编号。裁判结果列叫 `success` 时可省略 `--success`。[其他格式](#接入自己的评测)

**准备接入 CI？** [只检查评测完整性，还是同时拦截性能回归？](#检查-csv-和-jsonl) 先看同一份结果在两种检查下为什么会有不同结论。

用单任务命令检查[公开 PushT 文件](https://huggingface.co/lerobot/vqbet_pusht/resolve/7ce0176df21f24097fec4f1d3ffbb95573eaffc3/eval_info.json)，以下是报告节选

```text
500 recorded · 500 unique · 0 duplicates
Coverage unknown. Supply expected identities or a fully identified baseline.
LeRobot · episode_ix, seed and success
Overall · 285/500 succeeded
Checked where present · aggregated.pc_success
```

**PASS 核验了什么？** 500 个身份各出现一次，逐局重算的 57% 与文件里的成功率相符。没有独立计划，无法确认是否漏跑。报告还会注明未核验的内容，例如每局时长和终止后的奖励。

假如逐局记录是 8 局成功 4 局，文件却写了 99%，[LeRobot 审计](docs/audit.md#lerobot-success-rates)会显示 `WARN`，列出相差的 49 个百分点。仅这项警告不会阻断 CI。用 `--json` 查看字段和数值。

**你会优先补哪个任务的数据？** [两份报告都写着 8 局成功 4 局](docs/challenge/README.md)，按任务拆开看，结论却相反。可以只用 Python 标准库复核。

**Robot Evaluation Clinic** · 用自己最近的评测文件试一次，含安装最多 10 分钟。无需报名或改 CI。愿意的话，[用一句话说说你改变了什么判断，或者卡在哪里](https://github.com/remote-controlled-man/roborundiff/issues/5)。日志留在本地。

### 试跑内置示例

```bash
roborundiff demo
```

```text
2 paired · 0 regressions · 0 gains · 2 new conflicts
Claim coverage 2/2 → 2/2 · Both 2/2
roborundiff-report/index.html
```

**两次都得零分，怎么还多了两条冲突？** 两个 Agent 都没完成摆鞋任务，只有候选 Agent 自报成功。

```bash
roborundiff report --open
```

在报告中选中 `place_shoe-randomized-016`，就能对照[事件 142 和 136 的原始声明](docs/evidence.md#can-an-agent-report-success-when-the-robot-failed)。

![离线报告列出两个摆鞋任务。右侧分别展示裁判结果、Agent 自评、结束原因和原始证据位置。](docs/review.png)

远程运行时，把 `roborundiff-report/` 复制到本地，再打开 `index.html`。再次演示时，用 `--out` 指定新目录。

## 检查 CSV 和 JSONL

假设新旧策略都成功了 1 局、失败了 1 局，但失败的任务换了。CI 应该通过吗？

| 你想检查什么 | 使用的参数 | 这次结果 |
| --- | --- | --- |
| **只检查评测完整性**。允许不同策略在同一场景有不同表现 | `--plan` | 两个计划内的任务都记录了有效结果，通过 |
| **同时检查性能回归**。之前成功的场景必须继续成功 | `--plan` 加 `--baseline` | 一局从成功变成失败，阻断 |

`starts.csv` 由调度器提前导出，每行一组 `task,init`。两份结果都有相同的身份列和一列 `won`（0 或 1）。根据目的选一条命令。

```sh
# 只检查评测完整性
roborundiff audit episodes.csv --plan starts.csv --id task,init --success won

# 同时检查逐局性能回归
roborundiff audit episodes.csv --plan starts.csv --id task,init --success won --baseline previous.csv
```

独立清单能发现两次都漏跑的试验。计划内重复请把重复编号加入 `--id`。基线应来自可比的评测。一次退步就能阻断，判断策略整体是否变差还需要重复评测。

[复制两局示例](docs/audit.md#choose-what-blocks-a-pull-request) · [在 pytest 和 GitHub Actions 中切换](docs/audit.md#pytest-and-github-actions)

**跑了 512 局，为什么还漏了 116 个起点？** 在 [RLinf 历史调度代码的离线重放](docs/rlinf-coverage.md)中，计划覆盖 500 个起点，实际只有 384 个不同起点，另有 128 条重复记录。上游已经修复。[只用 Python 标准库复核逐局记录](docs/rlinf-coverage.md#recount-offline)。

[十个项目的检查对照](docs/challenge/checks.md) · [字段映射与分组规则](docs/tables.md) · [12 个项目的实测结果](docs/validation-0.7.md)

### 两次评测的起点对齐了吗？

并行评测时，同一个序号可能对应不同起点。如果每个任务和起点的组合只出现一次，就用这两列配对。严格复现时，可以要求基线每一局都有相同的起点标签，且实际比较了结果。

```sh
roborundiff audit current.jsonl --baseline previous.jsonl \
  --id task_idx,init_idx --scenario task_idx,init_idx --min-pair-coverage 100
```

**起点标签丢了怎么办？** 用 `audit` 对比两份 LeRobot 记录时，若同一局在基线有 `metrics.init_state_id`，候选却丢了这个字段，即使其余 37/38 局达到 95% 门槛，CI 仍会阻断。工具跳过这一局的成绩比较。两边都没有标签时，仅凭局号和种子无法确认起点。

[看 8 局样例报告](docs/scenarios.md#why-eight-pairs-can-give-0-coverage) · [核对评测条件](docs/audit.md#compare-runs-under-the-same-protocol) · [复现两局错位](docs/scenarios.md#when-slots-move)

## 检查一次 PR

**成功率从 100% 降到 25%，这次 PR 该拦吗？** 在 [Meta-World 的回归测试](docs/validation-0.6.md)里，旧版只统计了最快环境完成的 3 局，恰好全赢。修复后统计了全部 12 局。仅对照父版本，工具会把补回的 9 局判为多跑。

在评测开始前，把任务安排写进 `roborundiff.toml`。这里假设评测器记录了 `goal-1/episode-1` 这样的稳定 ID。

```toml
version = 1
[matrix]
pattern = "goal-{goal}/episode-{episode}"
goal = [1, 2, 3, 4]
episode = [1, 2, 3]
```

```sh
roborundiff audit runs/current --baseline runs/base --plan roborundiff.toml
```

```text
RoboRunDiff audit · PASS · 12 episodes · 3 paired
0 blocking · 0 warnings · 0 inherited · 9 resolved · 0 new
12 recorded · 12 unique · 0 duplicates
Coverage vs plan · 12/12 identities · 0 missing · 0 unexpected
Plan · `roborundiff.toml`
Outcome comparison · 3 pairs vs `base`
```

报告会列出补回的 9 个 ID。两次都没跑的计划用例仍会阻断。如果只想检查证据完整性，可去掉 `--baseline`，避免策略的随机波动影响结果。已有可信的完整样本时，也可以用 `roborundiff plan runs/base` 生成清单后再核对。

| PR 结果 | 退出码 | 示例 |
| --- | --- | --- |
| `pass` / `warn` | 0 | 检查通过、历史问题或 LeRobot 成功率警告 |
| `block` | 1 | 清单里的种子缺失，或本次丢失必需的指标 |
| `invalid` | 2 | 场景 ID 重复或成功次数与逐局结果不符 |

[接入 pytest 或 Action](docs/audit.md) · [清单格式](docs/native-audit.md) · [7 个项目的复验结果](docs/validation-0.6.md)

### 核对评测报告

一次 [OpenPI 第三方复现实验](docs/validation-0.6.md)报告提升了 **50 个百分点**。逐局记录里，基线赢了 8/10，世界模型赢了 3/10，实际下降了 **50 个百分点**。可以在比较策略前检查控制器标签、分母和配对计数。

```sh
python -m pip install 'roborundiff[npz]'
roborundiff reconcile experiments/test
```

该命令支持[指定的 NPZ 和 CSV 目录结构](docs/native-audit.md#paired-reports)。单纯的分数下降不会触发阻断。

## 用 pytest 和 GitHub Actions 回放

**改完导出代码，之前发现的失败还能复现吗？** 在 [PR #1](https://github.com/remote-controlled-man/roborundiff/pull/1) 中，我们从[四条 RoboTwin 公开样本](tests/robot/README.md)里删掉了一条已确认的成功自评。评测分数仍是 0/4，[pytest 和 Action 都报错](https://github.com/remote-controlled-man/roborundiff/actions/runs/51380043012)，指向 `shake_bottle-randomized-013` 的事件 28。[只恢复这一处](https://github.com/remote-controlled-man/roborundiff/actions/runs/51380245831)，同一份快照就通过了。

在**空目录**用 Python 3.11+ 和 Bash 或 Zsh 试试这个精简样本。

```bash
python -m pip install 'roborundiff[pytest]'
mkdir -p tests/robot
printf '%s\n' '{"case_id":"shake/13","success":false,"claim":"success"}' > tests/robot/episodes.jsonl
roborundiff record tests/robot
python -m pytest -q tests/robot.rrd.json
```

删掉 JSONL 中的 `,"claim":"success"`，再运行 `python -m pytest -q`，就能看到 **`claim` · `success → missing`**。恢复后测试通过。不用 pytest 也可以执行 `roborundiff replay tests/robot`。运行 `roborundiff check tests/robot` 仍会报告原有的自评冲突。

在自己的项目里，人工复核一次样本和 `tests/robot.rrd.json`，一起提交。在有 `contents: read` 权限的 PR 任务中加上以下步骤。

```yaml
- uses: actions/checkout@v7
  with:
    persist-credentials: false
- uses: actions/setup-python@v7
  with:
    python-version: '3.12'
- uses: remote-controlled-man/roborundiff@v0.9.0
```

离线回放会重新读取已有产物。要测到**刚改的导出逻辑**，请[在测试中生成临时文件并调用 `assert_replay`](docs/workflows.md#offline-replay)，或在 Action 前生成当前产物。要判断新策略的实际表现，先运行评测，再[对比两次结果](#接入自己的评测)。

## 接入自己的评测

**只有一次运行？** 先用 `roborundiff check runs/candidate`。LeRobot CI 目录里的 `metrics.json` 和 `eval_info.json` 保持原样即可。工具会识别限制步数的冒烟测试，并阻止把它当作策略成绩比较。确认有自评冲突返回 **1**，缺少裁判结果返回 **2**。

**要检查一次改动？** 保留一份评审过的基线。改完策略、提示词或控制器后，用原来的评测器重跑同一批场景。**第一个参数放基线，第二个放候选结果。**

```bash
roborundiff check runs/baseline runs/candidate --expect 10
```

`check` 不写文件，最多列出 5 对重点场景和原始位置。这里的 `--expect 10` 还能发现两边都只跑了 9 局的情况。

| 输入 | 如何比较 |
| --- | --- |
| [LeRobot](docs/workflows.md#lerobot) | 传入含逐局种子的评测目录，或直接传入 `eval_info.json`，两种方式都会读取同目录的任务描述和 CI 指标。匿名日志先确认任务一致，再用 `--task` 声明任务名。 |
| [JSON 或 JSONL](docs/formats.md#portable-episode-format) | 每局记录稳定的 `case_id` 和布尔型裁判结果 `success`。Agent 有明确自评时再写入 `claim`。 |
| [RoboTwin、LIBERO Imitation Study、Inkling](docs/formats.md#native-inputs) | 传入支持的评测分片。RoboTwin 安装 `roborundiff[parquet]`，单次用 `--model`，比较时分别指定两侧模型。 |
| [OpenPI LIBERO](docs/workflows.md#openpi) | `roborundiff audit client.log --format openpi --seed 7`，请替换成真实种子。 |
| [RobotUse](docs/workflows.md#robotuse) | `roborundiff audit sessions --format robotuse`，直接读取配对的 summary 和 verifier。 |
| [ManiSkill 和 robomimic](docs/native-audit.md) | 传入轨迹文件，或用稳定的逐局 ID 对应每局统计数据。 |
| [上游 LIBERO](docs/workflows.md#libero) | 用实验性导出脚本保存向量环境的逐局结果。 |

### 两次都是 1/2，哪一局出了问题？

在新目录中用 Bash 或 Zsh 运行这段示例。两次记录的顺序故意调换了。

```bash
printf '%s\n' '{"case_id":"drawer/07","success":true,"claim":"success"}' \
  '{"case_id":"cup/12","success":false,"claim":"failure"}' > base.jsonl
printf '%s\n' '{"case_id":"cup/12","success":true,"claim":"success"}' \
  '{"case_id":"drawer/07","success":false,"claim":"success"}' > next.jsonl

roborundiff check base.jsonl next.jsonl --expect 2
```

```text
2 paired · 1 regression · 1 gain · 1 new conflict
Claim coverage 2/2 → 2/2 · Both 2/2
Successes 1 → 1 · Explicit claims 2 → 2
No recorded conditions. Verify the evaluation settings separately.
`regression, new_conflict` · `drawer/07` · `base.jsonl:1` → `next.jsonl:2`
`gain` · `cup/12` · `base.jsonl:2` → `next.jsonl:1`
```

杯子任务进步了，抽屉任务却从成功变成失败。候选 Agent 仍然自报成功，两条告警都指向 `next.jsonl` 第 2 行。这条命令按预期返回 **1**。

## 用于代码评审

**是 Agent 变了，还是日志变了？** 报告列出两侧有明确自评的场景数和已配对总数。`Both` 表示两次都有明确自评的场景数。候选侧完全没有明确自评时，报告显示 `not assessable`（无法判断）。

| 同一场景发生的变化 | 判定 | `check` |
| --- | --- | --- |
| 候选任务失败却自报成功。基线任务成功，或基线明确自报失败。 | 新增冲突 | 1 |
| 候选同样存在冲突，但基线任务失败，且没有明确自评。 | 首次观察到冲突 | 仅提醒 |
| 基线有明确自评，候选缺失自评或返回 `unknown`。 | 自评证据丢失 | 1 |

任务退步也返回 **1**。没有阻断项时返回 **0**。输入无效、配对不完整、数量不符或读写错误优先返回 **2**。

### 自评为什么会消失？

[RoboTwin 有 38 个场景缺少原有自评](docs/evidence.md#where-did-the-claims-go)。其中 29 次由基准在成功时结束，7 次耗尽上下文，2 次耗尽步数。默认检查仍会阻断这 38 条。使用 `roborundiff check runs/baseline runs/candidate --integrity` 可将这类情况降为提醒。任务退步、新增冲突、原因不明的自评丢失仍会阻断。[查看规则](docs/workflows.md#claim-coverage)

**工具发出了请求，返回值却是空的。** 在[摇瓶任务](docs/evidence.md#the-missing-receipt)中，Parquet 最后一个事件 28 缺少回执。传入 `--meta` 后，RoboRunDiff 从同局原始记录找到观测 `o16` 的确认回执。Agent 自报成功，裁判判定失败。

用 `check --markdown` 生成 [GitHub Actions 任务摘要](docs/workflows.md#github-actions)。如果策略波动较大，建议先把场景变化作为提醒，无效比较仍然阻止通过。可用下面的命令保存上例的完整证据。

```bash
roborundiff diff base.jsonl next.jsonl --out review
roborundiff report review --open
```

`diff` 会在新目录中生成 HTML、Markdown 和[完整 JSON](docs/architecture.md#json-contract-v1)。默认只报告发现。通过 `--fail-on` [选择阻断项](docs/workflows.md#claim-coverage)，包括 `claim-loss` 和 `first-observed-conflict`。分享前请检查报告中的敏感信息。

## 公开记录中发现了什么

| 开发者关心的问题 | 实际发现 | 离线示例 |
| --- | --- | --- |
| 同分会掩盖退步吗？ | [LIBERO Imitation Study](docs/evidence.md#can-identical-success-rates-hide-regressions) · 同一种子下，ACT 两次都是 99/100，失败的场景却不同。 | `roborundiff demo regression --out libero` |
| 任务失败后，Agent 会自报成功吗？ | [RoboTwin](docs/evidence.md#can-an-agent-report-success-when-the-robot-failed) · 300 对记录中，候选版本有 6 条冲突，3 条确认新增，3 条首次观察到。 | `roborundiff demo claims --out shoes` |
| 限制调用次数，会改变结论吗？ | [Inkling](docs/evidence.md#can-a-model-call-limit-change-the-preferred-decoder) · 2,000 对记录中，候选解码器总体多成功 31 次，限定每局最多调用 130 次后少成功 123 次。 | `roborundiff demo budget --out inkling` |

每个演示只重建两对精选案例。你可以[复算以上三组对比](docs/evidence.md#reproduce-with-the-original-files)，或单独[复算 PushT](docs/workflows.md#replay-pusht)。

**结果的边界**　缺失的自评保留为未知。同一种子也不能证明仿真状态一致。工具能指出从哪一局查起，[摆放距离 53 毫米](docs/evidence.md#what-can-you-learn-from-the-underlying-tool-call)背后的单位换算错误则由人工复核发现。

## 参与开发

从仓库源码目录安装 Parquet 和 pytest 扩展并运行测试。

```bash
python -m pip install -e '.[parquet,pytest]'
python -m pytest -q
```

新增读取器请参考[场景配对与证据约定](docs/architecture.md)，提供场景 ID 冲突、证据缺失的测试和一组复核过的实际对比。请勿提交原始日志和私有报告。

软件采用 [Apache-2.0](LICENSE)。第三方数据适用各自的[使用条款](docs/evidence.md#source-credit-and-scope)。
