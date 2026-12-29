# 形式 C 提交材料说明

本目录是题目二形式 C 的报告与实验原始材料；策略代码、测试、配置与逐组结果快照位于上级目录 `experiments/course_t2/`。

## 1. 目录内容

| 路径 | 内容 |
|---|---|
| `report/题目二形式C_项目报告.pdf` | 课程项目报告（提交版 PDF） |
| `改动说明.md` | 一页式改动说明：问题证据、改动规则、对照结果、边界与无收益案例 |
| `results/raw/` | 公开集与重采集记录的原始输出与日志（详见下表） |

上级目录文件：

| 路径 | 内容 |
|---|---|
| `my_method.py` | 策略实现 `choose(requests, required, verify)` |
| `test_my_method.py` | 20 条回归测试（18 条单元测试 + 公开集集成测试 + 500 组随机序列测试） |
| `demo_form_c.py` | 最小样例（`adder_8bit` → `reference/pass`，2 次请求） |
| `ablation_form_c.py` | 机制拆解脚本与结果 |
| `run_t2c_experiment.py` | 统计脚本：官方回放、逐组 CSV/JSON、1000 次重复计时、工具耗时回放 |
| `verify_recollection.py` | 重采集记录与 fixtures 核对脚本 |
| `t2c_config.json` | 实验配置 |
| `t2c_results/` | 结果快照（summary / per_group / timing / ablation） |

## 2. `results/raw/` 说明

| 路径 | 内容 |
|---|---|
| `baseline/summary.json`、`baseline/per_group.json` | 官方基线 `latest_verified` 与 `last_candidate_control` 的结果与逐组记录 |
| `compare/summary.json`、`compare/per_group.json` | 官方 `run.sh compare --impl ./my_method.py` 的输出 |
| `experiment/summary.json`、`summary.csv`、`per_group.csv`、`per_group.json`、`timing.json`、`ablation.csv`、`tool_time_analysis.json` | 统计脚本与机制拆解的输出 |
| `collected/records.json`、`tool_runs.json` | 用 `iverilog/vvp` 重新采集的真实工具记录与逐候选运行日志 |
| `collected_baseline/`、`collected_compare/`、`collected_experiment/` | 在重新采集记录上运行基线、本策略与统计脚本的输出 |
| `recollection_comparison.json` | 重采集记录与冻结 fixtures 的候选 ID、状态、哈希核对结果（`all_ok: true`） |
| `ablation.log`、`baseline.log`、`collect.log`、`compare.log`、`demo_form_c.log`、`experiment.log`、`quickstart.log`、`recollection_comparison.log`、`tests.log` | 对应命令的完整运行日志 |

## 3. 关键结果

公开集 7 组 / 25 条候选记录：

- 官方基线 `latest_verified`：accepted 4、false_accept 0、lost_pass 0、验证请求 25、重复身份请求 5。
- 边界对照 `last_candidate_control`：accepted 2、false_accept 0、lost_pass 2、验证请求 25。
- 本策略：accepted 4、false_accept 0、lost_pass 0、验证请求 15、重复身份请求 0，`estimated_requests_avoided = 10`，`meets_course_improvement = true`。

机制拆解（验证请求数）：baseline 25 → 仅作用域过滤 22 → 仅身份缓存 20 → 缓存+作用域 17 → 完整策略 15；各变体 accepted 均为 4、false_accept/lost_pass 均为 0。

真实工具重采集：12 个工具候选状态与冻结记录一致；按实测逐候选耗时回放 3 个工具组合计 108.45 ms → 61.44 ms（少 47.01 ms，约 43.3%，为耗时回放估计，不是独立端到端计时）。

## 4. 说明

- 公开集对照为离线记录回放，结论限于模块行为与验证请求成本，不声称真实修复成功率提升。
- `unknown_only` 组 3 个候选都在 required 作用域内且为超时/缺日志/工具异常，必须逐个验证，请求数 3→3 无收益，结果仍为 `no_verified_pass`、未误接受。
- 报告与材料中所有数字均来自本目录与上级目录的结果文件可追溯。

## 5. 运行命令（在 R3E 仓库 `experiments/course_t2/` 下执行）

```bash
# 测试与最小样例
python -m unittest -v test_my_method
python demo_form_c.py

# 改前：官方基线（latest_verified 与 last_candidate_control）
bash run.sh quickstart
bash run.sh baseline --out /tmp/t2-baseline

# 改后：本策略
bash run.sh compare --impl ./my_method.py --out /tmp/t2-compare

# 如何得到对照表：compare 生成的 /tmp/t2-compare/summary.json 与 per_group.json；
# 统计脚本另外生成逐组 CSV 与 1000 次重复计时（仅标准库）
python run_t2c_experiment.py --impl ./my_method.py --out /tmp/t2-experiment --timing-repeats 1000

# 机制拆解（baseline / scope_only / cache_only / cache_scope_latest / full）
python ablation_form_c.py --out /tmp/ablation.json
```
