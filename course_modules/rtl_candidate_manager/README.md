# 题目二 · 形式 C　RTL 修复候选选择与回退

本模块基于 R3E 的 `course` 分支提交 `7d00194161f6fc27c47d6c614c3a4e17bd627706`。
[课程任务](../../experiments/course_t2/TASK.md)要求在规定测试与配置下保留通过版本，并减少回放验证请求。

## 运行

从仓库根目录执行。使用 Python 3.11 或更高版本，仅需标准库。输入为课程的
[七组公开记录](../../experiments/course_t2/fixtures/records.json)，无需下载模型或运行仿真器。

```bash
mod=course_modules/rtl_candidate_manager
python3 -B -m unittest discover -s "$mod" -p test_course_t2.py
python3 -B "$mod/check_replay.py"
```

第一条 Python 命令运行 14 项回归测试。第二条命令在临时目录调用原评分器，列出每组请求数和所选 ID，
并将两次完整输出与保存的结果逐项对照。仅排除随运行波动的 `policy_replay_ns`。

要单独复查原策略、默认策略和继续验证模式，依次运行以下命令。每次运行请使用新的输出目录。

```bash
mod=course_modules/rtl_candidate_manager
bash run.sh t2 quickstart
bash run.sh t2 baseline --out t2-before
bash run.sh t2 compare --impl "$mod/my_method.py" --out t2-after
bash run.sh t2 compare --impl "$mod/latest_mode.py" --out t2-rollback
```

每个输出目录的 `summary.json` 给出汇总，`per_group.json` 给出逐组选择、理由和验证顺序。
各次 `compare` 同时运行正式基线和末项对照。直接使用同一轮结果即可比较。

## 回放结果

| 策略 | 保留组数 | 误接受 | 丢失 | 请求 | 重复请求 | 策略总耗时（微秒） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 正式基线 latest_verified | 4/7 | 0 | 0 | 25 | 5 | 38.7 |
| 默认 my_method | 4/7 | 0 | 0 | 17 | 2 | 40.6 |
| 末项对照 last_candidate_control | 2/7 | 0 | 2 | 25 | 5 | 26.2 |
| 继续验证 latest_mode | 4/7 | 0 | 0 | 20 | 3 | 39.3 |

前三行来自[默认对照](evidence/compare/summary.json)，对应[逐组记录](evidence/compare/per_group.json)。
末行来自另一次[继续验证对照](evidence/latest/summary.json)，对应[逐组记录](evidence/latest/per_group.json)。
共 7 组 25 条候选，其中 3 组为工具记录，4 组为人工边界样例。两种模式都保留了全部 4 个存在合格候选的组。
默认模式跳过 3 个不符合条件的候选，并在首次通过后少请求 5 次，共减少 8 次请求（32%）。
这里的计时为评分器的策略调用总耗时，包含回调和决策构造。回放没有启动编译与仿真，不能据此推算工具耗时降幅。教师留出集未评测。

## 策略和边界

- `my_method.choose` 只读候选元数据及 `verify(candidate_id)` 的实际回执。先过滤测试、配置不符的项。
  目标是保留至少一个合格版本，按序验证至首次通过，后续仅整理原因，不推断其验证状态。
- `latest_mode.choose` 继续验证其他候选。后续失败或未决时保留最近直接通过的 ID。通过回执只在同组 RTL、测试、
  配置完全一致时复用，副本沿用原 ID。失败或未知允许重试，避免跳过唯一通过者。
- `adder_8bit` 首次通过后有两次功能失败。默认模式在第 2 项停止，继续验证模式观察到失败后回退到 `reference`。
  `traffic_light` 复用已通过回执，`changed_environment` 拒绝跨条件复用，`unknown_only` 返回空 ID 和
  `no_verified_pass`。
- 若合格项只出现在末尾或整组没有通过项，可能无法节省请求。例如 `adder_32bit` 的两种模式都验证 4 次。
  需要优先选择较新版本时可运行继续验证模式。

使用 Codex 辅助实现、测试与复核。课程原始评分器、样例和基线保持不变。
