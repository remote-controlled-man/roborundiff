# RoboRunDiff · 机器人 Agent 回归测试

RoboRunDiff 是一个离线 Python 命令行工具。它按同一起始场景逐局对齐两批机器人评测日志，找出哪些任务从成功变成了失败，检查 Agent 自评是否与裁判一致，并比较给定调用额度内的完成数。

[English](README.md) · [四个框架的接入指南](docs/workflows.md) · [输入格式](docs/formats.md) · [复算 3,200 对记录](docs/evidence.md) · [架构设计](docs/architecture.md)

**两次评测都得了 0 分，还能发现什么？** 在 [RoboTwin 摆鞋任务](docs/evidence.md#can-an-agent-report-success-when-the-robot-failed)中，两次运行都以 `agent_end` 结束。第一位 Agent 在事件 142 报告失败，第二位在事件 136 报告成功。如果系统会根据自评触发下一步，这个差异就值得在合并前检查。

## 快速体验

在安装了 Git 和 Python 3.11 或更高版本的 macOS、Linux 上，进入一个新目录后执行以下命令。安装完成后，演示可以离线运行，无需 GPU、模型、模拟器、API 密钥或额外数据集。

```bash
git clone https://github.com/remote-controlled-man/roborundiff.git
cd roborundiff
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
roborundiff demo
roborundiff report --open
```

Windows 可以用 `py -m venv .venv` 创建环境，在 PowerShell 中运行 `.venv\Scripts\Activate.ps1` 激活。没有图形界面时，可复制整个 `roborundiff-report/` 目录，在本地打开 `index.html`。

![两组 RoboTwin 摆鞋任务的裁判结果、自评和工具事件对照](docs/review.png)

内置演示每组重建两对精选案例。下表的数字来自三个项目各自的完整仿真对照，分母分别计算。

| 场景 | 离线演示 | 完整对照结果 |
| --- | --- | --- |
| 自评与裁判冲突 | `roborundiff demo claims --out shoes` | RoboTwin 的 300 对中有 13 对出现冲突，其中 6 对任务成败没变。 |
| 同分下的退步 | `roborundiff demo regression --out libero` | LIBERO 的 900 对中有 15 对从成功变成失败，8 对反向变化。同一种子下，ACT 两次都是 99/100，失败场景却换了。 |
| 调用额度影响排名 | `roborundiff demo budget --out inkling` | Inkling 的 2,000 对中，候选解码器多成功 31 次。假设每局最多调用 130 次，则少成功 123 次。 |

## 每次改完代码怎么用

保留一份经过评审的基线。修改策略、提示词、控制器或重置逻辑后，用原来的评测器跑同一批小场景。以固定 10 局的 LeRobot 多任务评测为例，直接比较两次输出目录。

```bash
roborundiff check runs/reference runs/candidate --expect 10
```

命令可重复执行，不写文件。0 表示已配对记录里没有退步或新增自评冲突，1 表示至少有一条，2 表示输入、覆盖率或数量有问题。`--expect` 可选。加 `--markdown` 就能把结果写进 [GitHub Actions 任务摘要](docs/workflows.md#github-actions)。需要完整证据时再用 `diff`。

在 [LeRobot PushT 的 500 对公开记录](docs/workflows.md#replay-pusht)中，候选策略净增 36 次成功，但丢掉了基线能解决的 88 个场景。另一份同样有 500 局的日志因为种子完全不重合被拒绝比较。LeRobot 可直接读取，OpenPI、官方 LIBERO 和 RobotUse 目前提供[实验性导出方法](docs/workflows.md)，尚未用各自完整的真实配对记录验证。

## 对比自己的运行日志

每个场景需要一个两侧一致的 `case_id` 和布尔型裁判结果 `success`。Agent 的声明单独填入 `claim`。下面的例子会得到 1 条新增自评冲突、0 条成败退步。

```bash
printf '%s\n' '{"case_id":"shelf/19","success":false,"claim":"failure","model_calls":8}' > baseline.jsonl
printf '%s\n' '{"case_id":"shelf/19","success":false,"claim":"success","model_calls":9}' > candidate.jsonl
roborundiff diff baseline.jsonl candidate.jsonl --out review
roborundiff report review --open
```

支持 JSON 数组、JSONL 文件及由同一批运行分片组成的目录。在仓库根目录执行 `python -m pip install '.[parquet]'` 可增加 Parquet 支持。[输入指南](docs/formats.md)列出通用字段和原生数据格式。用 `conditions` 记录评测条件。两侧都有 `model_calls` 时，可以加 `--max-calls 130` 统计调用数不超过 130 的成功记录。

## 代码评审

- `index.html` 可以搜索场景、筛选问题并查看两侧证据。
- `report.md` 列出最多十对重点案例，适合检查隐私后用于 PR 说明。
- `report.json` 保留全部配对、条件差异和未匹配 ID。

`diff` 默认只生成报告。可使用 `--fail-on regression` 和 `--fail-on new-conflict` 让所选问题影响退出码。0 表示未触发所选检查，1 表示发现所选问题，2 表示输入、覆盖率或输出异常。部分记录缺失仍会保留报告，重复键或完全没有交集时会拒绝比较。每次使用新的输出目录。

[53 毫米的案例](docs/evidence.md#what-can-you-learn-from-the-underlying-tool-call)展示了如何从告警回到原始工具事件，通过人工复核发现单位换算错误。工具不会自动验证自然语言推理，也不能据此判定真实物理原因。现有验证覆盖公开仿真记录，尚未验证真机和独立团队接入情况。

软件采用 [Apache-2.0](LICENSE)。第三方数据适用各自的[署名及使用条件](docs/evidence.md#source-credit-and-scope)。
