# 相对课程基准的改动说明

课程基准为 R3E `course` 分支 `7d00194161f6fc27c47d6c614c3a4e17bd627706`。补丁新增独立目录 `experiments/course_t2/student_verification_reuse/`，不修改课程评分器、公开集记录与官方基线。

| 文件 | 改动与作用 |
| --- | --- |
| `my_method.py` | 实现范围预过滤、风险分级验证复用（`always`/`guarded`/`compile_only`/`never`）、直接证据回退、有限预算新颖性预留（`reserve_novel`/`fifo`）及无通过时的四级下一步建议版本。 |
| `no_reuse.py` | 将复用与范围过滤开关同时关闭，适配评分器三参数接口，逐组恢复官方基线。 |
| `evaluation_config.json` | 声明固定数据、对照模块入口与重复计时轮次（预热 10 轮、重复 100 轮）。 |
| `run_evaluation.py` | 一键串联官方样例、基线、改进对照、关闭改动核验、5 档消融、固定预算对照、压力测试、100 轮计时与 19 项回归测试，并输出相对路径环境清单。 |
| `export_evidence.py` | 重建 `summary.csv`、`per_group.csv`、`candidate_trace.csv`（区分 `verified`/`reused`/`skipped_out_of_scope`）及 `teacher_stage_costs.csv`，程序化断言关闭改动恢复基线。 |
| `study_ablation_budget.py` | 运行公开集 5 档机制消融、固定预算 `B=1,2,3,4,unlimited` 同预算对照以及 3 组人工压力测试（非确定性波动、未知重试饥饿、越界洪泛）。 |
| `benchmark_replay.py` | 轮换执行顺序测量 100 轮内存回放耗时，输出中位数与四分位距（IQR）。 |
| `examples/minimal.json` | 人工最小样例，演示先通过、重复提交、后续失败与回退。 |
| `tests/test_my_method.py` | 16 项边界单元测试，覆盖越界跳过、风险分级缓存、预算预留、四级下一步建议与跨序列隔离。 |
| `tests/test_course_integration.py` | 3 项官方评分器集成测试，验证公开集 `25→17`、固定预算 `B=3` 提升通过组 `3→4` 及连续未知后通过复用。 |
| `README.md`、`CHANGES.md` | 复跑指南、书面阅卷核查索引与逐文件改动清单。 |
