# RTL 修复候选选择与回退

第 2 大任务，题目二，形式 C。基于 [R3E 课程分支](https://github.com/ShenShan123/R3E/tree/7d00194161f6fc27c47d6c614c3a4e17bd627706/experiments/course_t2)，提交 `7d00194161f6fc27c47d6c614c3a4e17bd627706`。

## 公开回放结果

使用同一评分器和全部 7 组 25 条记录。原基线逐条验证，保留最近一个在规定条件下通过的候选。默认方法先比对测试和配置，再用完整 RTL、测试和配置摘要复用已取得的通过证据。返回 ID 始终指向实际取得回执的来源。

| 无验证上限 | 请求 | 重复身份请求 | 保留通过 | 误接受 | 丢失 |
|---|---:|---:|---:|---:|---:|
| 课程 latest_verified | 25 | 5 | 4/7 | 0 | 0 |
| 仅范围筛选 | 22 | 5 | 4/7 | 0 | 0 |
| 仅通过复用 | 23 | 3 | 4/7 | 0 | 0 |
| 默认组合 | 20 | 3 | 4/7 | 0 | 0 |

3 组教师工具记录从 12 次减到 11 次，4 组课程人工边界从 13 次减到 9 次。20% 指请求数降幅。选择最后一项的边界对照仍需 25 次验证，保留 2 组。未使用教师留出集，未新调用编译器、仿真器或生成模型。

## 复跑

使用 Python 3.11 及以上，在项目根目录运行。下列结果目录均应尚不存在。课程 Bash 入口要求 LF 换行与可用的 python3。

~~~bash
bash run.sh t2 quickstart
bash run.sh t2 baseline --out t2-before
bash run.sh t2 compare --impl ./my_method.py --out t2-after
bash run.sh t2 compare --impl ./my_method_uncached.py --out t2-disabled
python3 -m unittest discover -s tests -p test_student_method.py -v
~~~

数值实验与回归可一键完成，只使用标准库。Bash 执行 `bash run_all.sh t2-rerun`，Windows PowerShell 执行 `./run_all.ps1 -Python python -OutDir t2-rerun`。选其中一种。结果见新目录的 `compare/summary.json`、`compare/per_group.json`、`checks/`、`analysis/ablation_summary.csv`、`analysis/budget_summary.csv`、`analysis/analysis.md` 和 `unittest.log`。

最小输入直接取公开 traffic_light 组。默认验证 3 次，基线验证 4 次，返回已通过的 reference。

~~~bash
python3 experiments/course_t2/replay.py compare --records examples/minimal_records.json --impl ./my_method.py
~~~

## 怎样切换配置

课程评分器调用 `my_method.choose`，它在每次调用时读取模块旁的 `student_config.json`。文件缺失时启用内置默认值。现有文件必须使用整数版本 2。重复键、未知键、负数预算、错误类型均会报错。改配置后用上面的单独 compare 命令和一个新目录观察效果。一键实验和回归针对论文默认配置运行，复跑前可用 `configs/default.json` 恢复。

| 文件 | 范围筛选与复用 | 每组上限 | 重试规则 | 实际请求 | 保留通过 |
|---|---|---:|---|---:|---:|
| configs/default.json | 开启 | 无 | 不预留 | 20 | 4/7 |
| configs/disabled.json | 关闭 | 无 | 顺序 | 25 | 4/7 |
| configs/fifo_b3.json | 开启 | 3 | 顺序 | 18 | 3/7 |
| configs/reserve_b3.json | 开启 | 3 | 预留 | 18 | 4/7 |

`python3 scripts/check_configs.py --out check-configs.json` 在临时目录加载同一个模块一次，分别写入上述四份配置，再通过原评分器回放。检查脚本不会切换工作目录里的默认配置。显式接口 `choose_with_options` 只使用参数，便于独立消融。只把 cache_enabled 设为 false 仍会筛选范围。完整恢复用 disabled 或 my_method_uncached.py。

## 机制与边界

每组独立维护证据。仅当目标测试和配置匹配，且选中 ID 曾实际得到 pass 时才能接受。失败与未知保留重试机会。没有证据时返回空 ID 和 no_verified_pass。默认 cache_failures 关闭。my_method_conclusive.py 是复用确定失败的独立风险对照，失败后可恢复的重复候选会使该假设失效。

有限预算只按实际回调扣减，耗尽后仍可命中已有回执。reserve_novel 预扫描批量输入中的可见摘要，若重试会占用未验证身份的名额便跳过。调用顺序始终向前。fifo 支持单遍处理。两者都无法读取未来验证状态。稳定身份上预留可覆盖前 min(B,U) 种合格身份，但如果重复失败后转为通过，预留可能错失恢复。无预算上限时不做预扫描。

`scripts/check_coverage.py` 按首次出现重命名，穷举长度 1 至 6、最多 3 种合格身份、1 个域外符号、3 类稳定结果和预算 0 至 4。78,375 次同预算比较中，预留多保留通过的有 2,346 次，其余持平。这是有限范围模块检查。另有 336 组自建压力序列，含重复构造的状态转移边界，均与公开组分开统计。

## 计时与图表

`scripts/student_analysis_v2.py` 默认对每项比较进行 30 对预热和 500 对交替计时。用 timing.json 的 configured_entry 核对实际入口，full 为显式传参内核。ablation 与 budget 中的原始时间包含观察器开销。计时覆盖完整 7 组的策略和内存回调，重跑时间随机器和文件系统而变化。

在执行过 t2-after 对照后，以下命令可在新目录重新生成数据表和图。无绘图依赖时跳过第一行，并给第二行加上 `--no-figures`。

~~~bash
python3 -m pip install -r requirements-figures.txt
python3 scripts/student_analysis_v2.py --compare t2-after/per_group.json --out t2-plots
~~~

`student_results/v2_compare/` 保存原始课程对照，`student_results/v2_checks/` 保存配置与覆盖检查。完整提交包另收录 `v2_logs/`、`v2_baseline/`、`v2_disabled/` 及 `v2/` 内的原始样本、追踪记录、图与索引。仓库补丁仅保留关键逐组结果、紧凑汇总和可再生成全部分析的脚本。上游课程材料与许可证沿用原仓库，参见 LICENSE 和 experiments/course_t2/README.md。
