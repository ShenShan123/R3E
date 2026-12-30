# 基于验证结果复用的 RTL 修复候选选择与回退

AI for IC 第 2 大题、子题 2、形式 C。基于 R3E 的 `course` 分支固定提交 `7d00194161f6fc27c47d6c614c3a4e17bd627706`。本项目实现**范围预过滤、风险分级验证复用、合格候选回退、固定预算新颖性预留与四级下一步建议**一体化候选管理模块。

**公开集主结果**　7 组、25 条固定候选，实际回放请求 **25→17（降幅 32%）**，保留通过组 **4/7→4/7**，误接受 **0**，丢失 **0**，重复身份请求 **5→0**。19 项回归测试（16 项边界单测 + 3 项官方评分器集成测试）全部通过。关闭改进开关后，7 组的选择、状态和请求顺序逐一回到官方基线。

**消融与固定预算结果**　5 档消融依次为：基线 `25` → 仅越界过滤 `22`（-12%）→ 仅同身份复用 `20`（-20%）→ 风险分级 `guarded` `19`（-24%，且在非确定性功能失败反例上零丢失）→ 完整策略 `17`（-32%）。固定预算 `B=3` 时，正式基线因浪费在 `adder_32bit` 重复失败上仅保留 **3/7** 通过组，而 `guarded + reserve_novel` 与 `strict + reserve_novel` 均保留 **4/7** 通过组。

## 一键复跑

在本 README 所在目录使用 **Python 3.11 或以上版本**（仅依赖标准库）：

```powershell
python -B -X utf8 run_evaluation.py --out reproduced
```

完成后可在 `reproduced/` 查看：
- `summary.csv`、`per_group.csv`、`candidate_trace.csv`：公开集总表、逐组对照与逐候选验证/复用/越界跳过轨迹；
- `ablation_summary.csv`：5 档机制消融对照表；
- `budget_comparison.csv`：固定预算 `B=1,2,3,4,unlimited` 同预算对照表；
- `stress_benchmark.csv`：非确定性波动与预算饥饿人工压力测试对照表（与公开集严格分列）；
- `replay_timing_summary.csv`、`teacher_stage_costs.csv`：100 轮中位数/IQR 内存回放开销与教师历史工具耗时估计。

## 改前、改后和关闭改动

```powershell
# 课程给定样例
python -B -X utf8 reference/replay.py quickstart

# 改前：课程正式基线 latest_verified
python -B -X utf8 reference/replay.py baseline --out baseline_check

# 改后：同一评分器、同一公开集（25 -> 17）
python -B -X utf8 reference/replay.py compare --impl ./my_method.py --out comparison_check

# 关闭改动：同一模块关闭复用与越界过滤，逐组恢复官方基线（25 -> 25）
python -B -X utf8 reference/replay.py compare --impl ./no_reuse.py --out no_reuse_check

# 人工最小样例与 19 项单元测试/官方评分器集成测试
python -B -X utf8 reference/replay.py compare --records examples/minimal.json --impl ./my_method.py
python -B -X utf8 -m unittest discover -s tests -v
```

## 核心机制

- **范围预过滤（`skip_out_of_scope`）**　验收范围由 `(tests_sha256, config_sha256)` 定义。非规定范围候选永不可能被接受，默认前置跳过，避免无效验证请求。
- **风险分级复用（`failure_cache`）**　以 `(rtl_sha256, tests_sha256, config_sha256)` 三项完整哈希标识验证任务。`pass` 与 `compile_fail` 具高确定性；`functional_fail` 支持 `always`（完全复用，25→17）与 `guarded`（仅在组内已有保底通过版本后复用，无保底时允许重验以防非确定性波动丢失）；`timeout`/`missing_log`/`tool_error` 永不缓存且始终允许重验。
- **合格回退与直接证据 ID**　保留最近在规定范围内获得通过证据的直接受验证候选 ID；后续失败、未知或越界候选均不覆盖它，并在 `reason` 中记录后续非合格数量与末项原因。
- **有限预算新颖性预留（`budget_policy="reserve_novel"`）**　在只读取候选哈希（绝不读取标签）的前提下，若当前候选为已见身份重试且剩余预算不足以覆盖后续未测新身份，则优先将预算留给新身份。
- **四级下一步建议版本**　无有效通过候选时返回 `no_verified_pass`，按「规定范围未知 > 规定范围功能失败 > 非规定范围候选 > 规定范围编译失败」四级优先级在 `reason` 中给出建议下一步重试候选 ID。

## 阅卷复核索引

| 核查点 | 可直接核对的结果 | 文件 |
| --- | --- | --- |
| 公开集主结果与 5 档消融 | 基线 25 → 仅过滤 22 → 仅复用 20 → 分级 `guarded` 19 → 完整策略 17；均 4/7 通过、0 误接受、0 丢失 | [消融汇总表](results/ablation_summary.csv)、[主总表](results/summary.csv) |
| 固定预算同预算提升 | `budget=3` 时基线 3/7（21 次请求），`guarded_reserve_novel` 与 `strict_reserve_novel` 均 4/7（18 / 17 次请求） | [固定预算对照表](results/budget_comparison.csv) |
| 先通过后失败与直接证据 ID | `traffic_light` 与 `adder_8bit` 均保留直接受验证的 `reference`，并在 `reason` 中记录后续失败 | [逐候选表](results/candidate_trace.csv)、[逐组表](results/per_group.csv) |
| 越界跳过与未知状态重验 | `changed_environment` 4→1，`pass_outside_required_scope` 3→2，`unknown_only` 3→3；无通过时附带下一步建议 | [逐组表](results/per_group.csv)、[官方逐组结果](results/comparison/per_group.json) |
| 波动反例与预算饥饿压力测试 | `guarded_reserve_novel` 在非确定性 `functional_fail→pass`、未知重试饥饿、越界洪泛三类场景均 100% 保留通过（0 丢失） | [压力测试表](results/stress_benchmark.csv)、[测试日志](results/boundary_tests.log) |
| 关闭改动恢复官方基线 | `no_reuse.py` 的 25 次请求、7 组候选 ID、状态和请求顺序均程序化断言与 `latest_verified` 一致 | [关闭改动记录](results/reuse_disabled/per_group.json)、[正式基线](results/baseline/per_group.json) |

## 应用补丁到 R3E 仓库

```bash
git apply --check /path/to/R3E_course_t2_verification_reuse.patch
git apply /path/to/R3E_course_t2_verification_reuse.patch
bash run.sh t2 quickstart
bash run.sh t2 compare --impl ./experiments/course_t2/student_verification_reuse/my_method.py --out student_compare
```

完整报告见 [`report/`](report/)，逐文件改动说明见 [`CHANGES.md`](CHANGES.md)。
