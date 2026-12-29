# 形式 C 提交材料说明：基于验证反馈的 RTL 修复候选选择与回退

- 课程：人工智能辅助电路设计（AI for IC）
- 选题：题目 2（张丹阳）· 题目二「基于验证反馈的 RTL 修复候选选择与回退」· 形式 C「方法改进与代码实现」
- 目标仓库：`ShenShan123/R3E`，`course` 分支；基准提交 `7d00194161f6fc27c47d6c614c3a4e17bd627706`
- 运行环境：Python 3.11（回放、测试与统计仅使用标准库）；可选 `iverilog/vvp 13.0`（真实工具重采集）

本目录（`experiments/course_t2/`）中的新增文件构成完整提交材料；课程原有 `replay.py`、`run.sh`、`collect.py`、`fixtures/`、`references/`、`teacher_results/` 均未修改。

## 1. 提交材料清单

| 路径 | 内容 |
|---|---|
| `my_method.py` | 候选选择与回退策略 `choose(requests, required, verify)` |
| `test_my_method.py` | 20 条回归测试（18 条单元测试 + 公开集集成测试 + 500 组随机序列测试） |
| `demo_form_c.py` | 最小样例：`adder_8bit` → `reference / pass`，2 次请求 |
| `ablation_form_c.py` | 机制拆解：逐项启用作用域过滤、身份缓存、命中即提交 |
| `run_t2c_experiment.py` | 统计脚本：官方回放、逐组 CSV/JSON、1000 次重复计时、工具耗时回放 |
| `extended_validation.py` | 扩展验证：97,655 组穷举序列 + 5,000 组随机序列不变量检查 |
| `run_validation.sh` | 一键验证脚本：测试、样例、quickstart、基线、对照、统计、消融、扩展验证 |
| `verify_recollection.py` | 对比重新采集记录与 fixtures 的候选 ID、状态、哈希 |
| `t2c_config.json` | 实验配置与口径 |
| `submission/README.md` | 本说明 |
| `submission/改动说明.md` | 一页式改动说明 |
| `submission/report/题目二形式C_项目报告.pdf` | 课程项目报告（30 页，含目录、15 篇参考文献） |
| `submission/results/raw/` | 全部原始日志、基线/对照输出、逐组记录、计时、消融、重采集与扩展验证结果 |
| `t2c_results/` | 公开集结果快照（summary / per_group / timing / ablation） |

## 2. 研究问题与基线证据

问题聚焦于候选补丁的选择、回退与验证成本控制：大语言模型或自动修复流程会连续产生多个候选补丁，每个候选都需要编译与功能验证；如果重复验证相同身份、验证不能用于接受的作用域外候选，或者回退时以未通过候选覆盖已通过候选，就会浪费时间甚至丢失有效修复。

在公开集（7 组、25 条候选记录）上，官方基线 `latest_verified` 的实际运行结果为：保留通过 4/7、`false_accept=0`、`lost_pass=0`、回放验证请求 25 次、重复身份请求 5 次。逐组检查可得三类具体问题（均来自 `results/raw/baseline/` 的实际输出）：

1. **重复身份重复验证**：25 次请求中 5 次的 `(rtl_sha256, tests_sha256, config_sha256)` 在此前已经出现（如 `logical/repeat_logical`、`width/repeat_width`、`reference/repeat_reference`）。
2. **作用域外候选仍被验证**：3 条候选的 `tests_sha256` 或 `config_sha256` 与 `required` 不同，结果不能用于接受，却被请求验证；其中 `other_suite`、`only_small_pass` 还是 `pass`，存在误接受风险。
3. **简单取最后候选会丢失通过结果**：边界对照 `last_candidate_control` 在 `adder_8bit`、`traffic_light` 中丢失已通过的 `reference`，`lost_pass=2`。

## 3. 方法设计

模块接口：

```python
choose(requests, required, verify) -> {
    "candidate_id": str | None,
    "status": "pass" | "no_verified_pass",
    "reason": str,
}
```

- `requests`：按时间顺序排列的候选请求，每条包含 `candidate_id`、`rtl_sha256`、`tests_sha256`、`config_sha256`。
- `required`：要求的 `tests_sha256` 与 `config_sha256`。
- `verify(candidate_id)`：返回验证状态（`pass`、`compile_fail`、`functional_fail`、`timeout`、`missing_log`、`tool_error` 等）。

处理规则：

1. **完整身份缓存**：以 `(rtl_sha256, tests_sha256, config_sha256)` 三元组为键缓存验证状态；同一身份只调用一次 `verify`。
2. **作用域门控**：仅当 `(tests_sha256, config_sha256) == required` 时允许输出 `pass`；作用域外候选直接跳过，不调用 `verify`，也不接受其 `pass`。
3. **顺序扫描、命中即提交**：按请求原顺序处理；首次在 required 作用域内验证为 `pass` 时立即返回该候选，后续失败、超时或重复不会覆盖已通过结果。
4. **显式无通过**：扫描完仍无作用域内 `pass` 时返回 `candidate_id=None, status="no_verified_pass"`，`reason` 明确包含“无已验证通过候选”；失败、超时、缺日志、工具异常、未知状态、作用域外结果均不标为通过。

复杂度：设请求数为 n、不同作用域内身份数为 u，则时间开销 O(n)、空间开销 O(u)；模块只使用 Python 内置字典、元组与循环，不依赖第三方库、不读文件、不访问网络、不调用模型。策略的开关方式是 `--impl` 参数：不传 `--impl` 时运行官方原始基线（`latest_verified`），传 `--impl ./my_method.py` 时运行本策略，原策略与评分器均可恢复。

## 4. 实验设置与运行方法

### 4.1 数据与评分口径

- 公开集：`fixtures/records.json`，7 组、25 条记录（3 个真实工具组共 12 条 + 4 个标注的人工边界组共 13 条），覆盖先通过后失败、先失败后通过、编译通过但功能失败、超时/缺日志/工具异常、重复补丁、全部候选无通过六类模式。
- 评分器：课程 `replay.py` 的 `evaluate` / `summarize`，未修改。
- 指标：`accepted`、`false_accept`、`lost_pass`、`verification_requests`、`repeated_identity_requests`、`policy_replay_ns`、`estimated_requests_avoided`、`meets_course_improvement`。

### 4.2 改前怎么运行

```bash
# 在仓库根目录（与题目命令一致）
bash run.sh t2 quickstart
bash run.sh t2 baseline --out /tmp/t2-baseline

# 或在 experiments/course_t2 下
bash run.sh baseline --out /tmp/t2-baseline
```

### 4.3 改后怎么运行

```bash
# 在仓库根目录
bash run.sh t2 compare --impl ./my_method.py --out /tmp/t2-compare

# 或在 experiments/course_t2 下
python -m unittest -v test_my_method
python demo_form_c.py
bash run.sh baseline --out /tmp/t2-baseline
bash run.sh compare --impl ./my_method.py --out /tmp/t2-compare
python run_t2c_experiment.py --impl ./my_method.py --out /tmp/t2-experiment --timing-repeats 1000
python ablation_form_c.py --out /tmp/ablation.json
python extended_validation.py --out /tmp/extended_validation.json
```

### 4.4 如何得到对照表与一键验证

`/tmp/t2-compare/summary.json` 给出基线、边界对照（`last_candidate_control`）与本策略的汇总指标和 `comparison` 字段；`/tmp/t2-compare/per_group.json` 给出逐组决策、验证请求顺序与耗时。`run_t2c_experiment.py` 进一步生成 `summary.json/csv`、`per_group.csv/json`、`timing.json`。

一键运行全部验证并输出到新目录：

```bash
cd experiments/course_t2
bash run_validation.sh
# 输出目录默认 validation_out_<时间戳>/，包含 tests/quickstart/baseline/compare/experiment/ablation/extended_validation 结果
```

## 5. 实验结果

### 5.1 公开集主结果（7 组 / 25 条记录）

| 指标 | 官方基线 `latest_verified` | 边界对照 `last_candidate_control` | 本策略 |
|---|---:|---:|---:|
| accepted | 4 | 2 | **4** |
| false_accept | 0 | 0 | **0** |
| lost_pass | 0 | 2 | **0** |
| verification_requests | 25 | 25 | **15** |
| repeated_identity_requests | 5 | 5 | **0** |
| strategy_errors | 0 | 0 | **0** |
| estimated_requests_avoided | — | — | **10** |
| meets_course_improvement | — | — | **true** |

逐组请求数（基线 → 本策略）：`adder_8bit` 4→2、`adder_32bit` 4→3、`traffic_light` 4→2、`unknown_only` 3→3、`changed_environment` 4→1、`all_fail` 3→2、`pass_outside_required_scope` 3→2。

### 5.2 机制拆解（逐项启用）

| 策略 | 启用规则 | accepted | false_accept | lost_pass | 验证请求数 |
|---|---|---:|---:|---:|---:|
| `baseline` | 官方 `latest_verified` | 4 | 0 | 0 | 25 |
| `scope_only` | 仅作用域门控 | 4 | 0 | 0 | 22 |
| `cache_only` | 仅完整身份缓存 | 4 | 0 | 0 | 20 |
| `cache_scope_latest` | 缓存 + 作用域门控 | 4 | 0 | 0 | 17 |
| `full` | 缓存 + 作用域门控 + 命中即提交 | 4 | 0 | 0 | **15** |

各项规则单独启用都不会造成误接受或丢失；作用域门控减少 3 次请求，身份缓存减少 5 次，命中即提交再减少 2 次。

### 5.3 策略耗时与真实工具重采集

- 回放策略耗时：对每组重复运行官方 `replay.evaluate(group, choose)` 1000 次，记录 `policy_replay_ns` 中位数（`results/raw/experiment/timing.json`），策略耗时在微秒量级，相对于逐候选 `iverilog+vvp` 的毫秒级耗时可忽略。
- 真实工具重采集：`collect.py` 在本地 `iverilog/vvp 13.0` 上实跑 12 个真实工具候选，状态与冻结 fixtures 一致（`results/raw/recollection_comparison.json` 中 `all_ok=true`）；在重新采集记录上运行同一评分器，结果与公开集一致（请求 25→15、`false_accept=0`、`lost_pass=0`、`meets_course_improvement=true`）。
- 按实测逐候选耗时回放 3 个真实工具组：全部候选合计 108.45 ms，本策略实际请求的候选合计 61.44 ms（少 47.01 ms，约 43.3%）。该数字是实测逐候选耗时的回放估计，不是独立端到端计时，报告与 README 均明确区分。

### 5.4 扩展验证（合成序列不变量检查）

`extended_validation.py` 以官方 `replay.evaluate` 为唯一判定，固定随机种子 `20261229`，构造 5 类候选模板（通过、功能失败、同身份重复通过、超时、作用域外通过）：

- 穷举长度 1–7 的全部序列：**97,655 组**；
- 随机生成 3–6 条候选的序列：**5,000 组**；
- 合计 **102,655 组**，约 3 秒完成。

每组同时运行本策略与 `latest_verified`，检查以下不变量：

1. 无 `strategy_error`；
2. `false_accept == 0`；
3. `lost_pass == 0`；
4. `accepted == bool(eligible_passing_candidates)`（存在合格通过时必保留）；
5. `verification_requests <= latest_verified.verification_requests`；
6. `repeated_identity_requests == 0`；
7. `reason` 非空。

结果：**102,655 组全部通过，0 失败**，输出保存在 `results/raw/extended_validation.json`。

## 6. 测试覆盖

`test_my_method.py` 共 20 条测试：

- 18 条单元测试：先好后坏、先坏后好、重复身份去重、多次通过取首个、作用域外跳过、作用域外通过不接受、同 RTL 不同测试不复用、同测试不同 RTL 不复用、同 RTL 同测试不同配置跳过、未知状态不接受、空请求、全部作用域外、缺日志后通过、超时/缺失日志/工具异常全无通过、全失败含重复身份等；
- 1 条公开集集成测试：官方 `replay.evaluate` 断言 `strategy_errors=0`、`false_accept=0`、`lost_pass=0`、`accepted>=4`、请求 `<25`、重复请求 0；
- 1 条随机序列测试：固定种子 `20261228` 生成 500 组随机候选序列，逐组通过官方评分器检查无策略错误、无 `false_accept`、无 `lost_pass`、存在合格通过必保留、请求数不超过基线。

## 7. 边界、限制与说明

- 公开集对照为离线记录回放，结论限于模块行为、候选选择/回退正确性与验证请求成本，不声称提升真实修复成功率；真实修复率需要在真实修复流程中重新验证最终 RTL，超出本形式范围。
- `unknown_only` 组 3 个候选都在 required 作用域内且为 `timeout`/`missing_log`/`tool_error`，必须逐个验证，请求数 3→3、无收益，正确返回 `no_verified_pass`、未误接受。
- 同一 `(rtl_sha256, tests_sha256, config_sha256)` 视为同一验证对象：固定记录与重新采集记录中重复身份的状态一致；若真实环境的同一输入可能因非确定性得到不同结果，需要把随机种子等纳入配置哈希，或在复用前重新取证。
- 命中即提交满足当前“保留至少一个经规定验证的通过结果”的要求；若要求“最新通过”或“质量最优通过”，需要继续验证后续候选。
- 教师留出集未在本地评测；策略逻辑不依赖公开集标签，仅使用接口传入的候选身份与 `required`。
- 报告 PDF 保持不变（由课程材料另行提交）；本目录只提供其当前版本。

## 8. 原始结果索引

| 路径（`submission/results/raw/` 下） | 内容 |
|---|---|
| `baseline/summary.json`、`baseline/per_group.json` | 官方基线 `latest_verified` 与 `last_candidate_control` |
| `compare/summary.json`、`compare/per_group.json` | `compare --impl ./my_method.py` 输出 |
| `experiment/summary.json`、`summary.csv`、`per_group.csv`、`per_group.json`、`timing.json`、`ablation.csv`、`tool_time_analysis.json` | 统计脚本与机制拆解输出 |
| `collected/records.json`、`collected/tool_runs.json` | 真实工具重采集记录与逐候选运行日志 |
| `collected_baseline/`、`collected_compare/`、`collected_experiment/` | 重采集记录上的基线、对照与统计 |
| `recollection_comparison.json` | 重采集与 fixtures 的候选 ID、状态、哈希核对（`all_ok: true`） |
| `extended_validation.json` | 102,655 组扩展验证结果 |
| `ablation.log`、`baseline.log`、`collect.log`、`compare.log`、`demo_form_c.log`、`experiment.log`、`quickstart.log`、`recollection_comparison.log`、`tests.log` | 全部运行日志 |
| `t2c_results/`（上级目录） | 结果快照：`summary.json/csv`、`per_group.json/csv`、`timing.json`、`ablation.csv` |
