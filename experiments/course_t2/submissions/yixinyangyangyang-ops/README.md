# 题目二 · 形式 C：基于验证反馈的 RTL 修复候选选择与回退

- **姓名**：杨子川　**学号**：126132024497
- **GitHub**：`yixinyangyangyang-ops`
- **提交位置**：`experiments/course_t2/submissions/yixinyangyangyang-ops/`
- **目标基线**：`ShenShan123/R3E` 的 `course` 分支 `@ 7d00194161f6fc27c47d6c614c3a4e17bd627706`（其上游 `main` 为 `a1f3d61`）
- **改动边界**：全部新增文件均隔离在本目录内，未修改课程既有评分器、基线、固定数据或仓库原有任何文件。

## 公开集统一评分器对照结果（7 组、25 条）

| 策略 | 保留通过组 | 误接受 | 丢失 | 验证请求 | 重复身份请求 | 策略错误 |
|---|---:|---:|---:|---:|---:|---:|
| 正式基线 `latest_verified` | 4/7 | 0 | 0 | 25 | 5 | 0 |
| 末项边界对照 `last_candidate_control` | 2/7 | 0 | 2 | 25 | 5 | 0 |
| 关闭改动 `t2study/off.py` | 4/7 | 0 | 0 | 25 | 5 | 0 |
| **本文策略 `my_method.py` (`guarded`)** | **4/7** | **0** | **0** | **19** | **2** | **0** |

课程评分器判定 `estimated_requests_avoided = 6`、`meets_course_improvement = true`：
- 3 次节省来自验证条件预筛（跳过 `tests_sha256` 或 `config_sha256` 不匹配 `required` 的候选）；
- 3 次节省来自同组三项身份复用（`adder_8bit` 跳过已有回退点后的重复失败，`traffic_light` 与 `changed_environment` 复用已有 `pass` 回执）。

注：上述 6 次节省为公开集回放验证请求计数。3 组真实电路 10 轮 Icarus 配对实测（耗时降幅中位数 17.58%）、128 组扩展回放与 1,080 组状态冲突压力测试保留在配套课程提交压缩包中（未并入本 PR 仓库体积）；教师留出集未参与策略设计或本地评测。

## 复现与验收命令（在 R3E 仓库根目录执行）

仅依赖 Python 3.11+ 标准库，无需模型 API、网络或仿真器。

```bash
# 1. 改前：课程样例与正式基线
bash run.sh t2 quickstart
bash run.sh t2 baseline --out trial-base

# 2. 改后：使用官方评分器运行本文策略
bash run.sh t2 compare --impl ./experiments/course_t2/submissions/yixinyangyangyang-ops/my_method.py --out trial-compare

# 3. 关闭改动开关：逐组恢复为正式基线行为（预期 meets_course_improvement = false）
bash run.sh t2 compare --impl ./experiments/course_t2/submissions/yixinyangyangyang-ops/t2study/off.py --out trial-off

# 4. 一键验收（quickstart + baseline + compare + off + 22 项回归测试）
python3 experiments/course_t2/submissions/yixinyangyangyang-ops/accept.py

# 5. 单独运行 22 项回归与边界测试
python3 -m unittest discover -s experiments/course_t2/submissions/yixinyangyangyang-ops/tests -p test_t2_selection.py -v

# 6. 生成 9 策略公开集消融对照表与决策轨迹
PYTHONPATH=.:experiments/course_t2/submissions/yixinyangyangyang-ops python3 -m t2study.study --out trial-study --sets public
```

（若在 Windows 无 `bash`/`python3`，可直接将 `bash run.sh t2` 替换为 `python experiments/course_t2/replay.py`。）

## 目录说明

| 路径 | 内容 |
|---|---|
| `my_method.py` | 独立候选管理模块，官方接口 `choose(requests, required, verify)` |
| `accept.py` | 一键验收脚本（调用官方 `replay.py`、检查 `off.py` 开关并运行回归测试） |
| `t2study/off.py` | 关闭预筛与复用的开关包装（恢复 `latest_verified` 行为） |
| `t2study/common.py` | 路径定位（自动识别 `REPO_ROOT` 与 `MODULE_ROOT`）及公共工具 |
| `t2study/protocol.json` | 默认策略与实验协议配置 |
| `t2study/study.py` | 9 策略消融、逐组表格、决策轨迹与耗时基准脚本 |
| `t2study/make_cases.py` | 1,080 组人工状态冲突压力序列生成器 |
| `t2study/live.py` | 3 组 ErrorSet 真实 Icarus 配对实测脚本（可选） |
| `tests/test_t2_selection.py` | 22 项回归、边界与蜕变测试 |
| `evidence/official/` | 公开集 `baseline`、`compare`、`off` 原始汇总与逐组输出 |
| `evidence/study/public/` | 9 策略汇总表 `totals.csv` 与 `guarded` 逐步决策轨迹 `trace.json` |
| `report/` | 正式 PDF 报告、可编辑 Markdown 文本与 5 篇文献阅读记录表 |

## 核心选择规则（默认模式 `guarded`）

每组独立清空状态，以 `K = (rtl_sha256, tests_sha256, config_sha256)` 作为组内完整验证身份，仅将 `tests_sha256` 与 `config_sha256` 同时匹配 `required` 且三项摘要均为合法 64 位小写 SHA-256 的请求纳入验证：

1. **跳过条件不符或身份无效项**：不更新回退点或历史回执。
2. **复用通过回执**：`K` 已有本组内 `pass` 回执时直接跳过重复请求，始终保留真正收到直接 `pass` 回执的原候选 ID（不把未请求的新 ID 报为通过）。
3. **有回退点才跳过确定失败**：`compile_fail` 与 `functional_fail` 仅在已存在合格回退点时跳过重复身份；尚无回退点时允许重试，以保留先失败后恢复的机会。
4. **未知结果不缓存**：`timeout`、`missing_log`、`tool_error` 及未识别状态均不构成通过或可复用失败，不覆盖已有回退点，且清除该键旧失败记录。
5. **无合格候选兜底**：返回 `candidate_id=None`、`status="no_verified_pass"`，理由包含“无已验证通过候选”。

| 策略名 | 预筛验证条件 | 重复处理及停止规则 |
|---|---|---|
| `latest_verified` | 否 | 课程正式基线，逐条请求，保留最近合格通过者 |
| `last_candidate_control` | 否 | 课程边界对照，保留末项及其真实状态 |
| `off` | 否 | 不复用，恢复正式基线行为 |
| `filter_only` | 是 | 范围内逐条验证 |
| `reuse_only` | 否 | 仅启用有回退点的复用，范围外仍不可接受 |
| `positive_only` | 是 | 仅复用通过回执 |
| `guarded` | 是 | **默认**：有回退点时跳过同身份确定失败 |
| `stable` | 是 | 始终复用确定失败（冲突场景可能丢失后续通过） |
| `first_pass` | 是 | 首次通过即停（可能错过后续新通过版本） |

## 基准与版本溯源

- R3E 课程分支：`https://github.com/ShenShan123/R3E/tree/course`（`7d00194161f6fc27c47d6c614c3a4e17bd627706`）
- MEIC 固定源码（重采集工具组用）：`https://github.com/SEU-ACAL/reproduce-MEIC-ICCAD-24/tree/5ad0d8a82efdcf8a93fdf99b2cdbbbe4981665c6`
- 课程题目与运行说明：`experiments/course_t2/TASK.md`、`experiments/course_t2/README.md`
