# Tarsel 与 Wit-HW：10 个 RTL 缺陷案例的定位对照

## 实验设置

- 系统：Ubuntu 24.04（WSL）
- Python：3.12.3
- Verilator：5.030（2024-10-27）
- Wit-HW：每例 `--iter 10`
- Tarsel：每例 `delta_F=2`、`delta_f=1`
- 超时：每例 180 秒；本批次未发生超时或错误。
- 案例：ALU 4 例、Counter 3 例、FSM 3 例，共 10 例。

两种方法都接收同一个 `bug-info` 配置文件及其中指定的初始 bug-trigger 输入。后续测试由各自原始算法生成：Tarsel 对触发输入截断采样，Wit-HW 生成 witness 测试；因此二者的生成测试集合不相同。这是算法机制差异，不是向任一算法输入人工真值。

## 真值与命中规则

真实缺陷位置由人工逐项比对正确 RTL 与错误 RTL 的语义差异得到，仅用于运行完成后的评估，未提供给 Tarsel 或 Wit-HW。

命中定义：若排名前 K 的候选 AST 节点的源代码位置或 `S:` 所列源行范围覆盖任一真实错误行，则该案例 Top-K 命中。多行缺陷以“覆盖任一真实错误行”计一次案例命中。无排名或超时计为未命中，并单独记录状态。

| case_id | design_id | 错误 RTL / 人工真值行 | 语义差异摘要 |
|---|---|---|---|
| alu_1 | alu | alu_buggy_1.v: 12, 13 | ADD 与 SUB 的运算符互换 |
| alu_2 | alu | alu_buggy_2.v: 22 | default 输出从 0 改为 1 |
| alu_3 | alu | alu_buggy_3.v: 26 | zero 标志从 1 改为 0 |
| alu_4 | alu | alu_buggy_4.v: 32 | overflow 标志从 1 改为 0 |
| counter-1 | counter | first_counter_overflow_buggy_1.v: 44 | 计数增量从 +1 改为 +2 |
| counter-2 | counter | first_counter_overflow_buggy_2.v: 50 | overflow_out 从 1 改为 0 |
| counter-3 | counter | first_counter_overflow_buggy_3.v: 39 | reset 时 counter_out 赋值被注释掉 |
| fsm_16-1 | fsm_16 | fsm_16_buggy_1.v: 79 | 状态转移 S0 改为 S1 |
| fsm_16-2 | fsm_16 | fsm_16_buggy_2.v: 101 | 状态转移 S7 改为 S6 |
| fsm_16-3 | fsm_16 | fsm_16_buggy_3.v: 88 | 转移条件 `!input1 & input2` 改为 `input1 & input2` |

## 逐例结果

| case_id | Tarsel 首命中排名 | Tarsel Top-1 | Tarsel Top-5 | Tarsel 状态 / 耗时 | Wit-HW 首命中排名 | Wit-HW Top-1 | Wit-HW Top-5 | Wit-HW 状态 / 耗时 |
|---|---:|---|---|---|---:|---|---|---|
| alu_1 | 7 | 否 | 否 | success / 29 s | 2 | 否 | 是 | success / 3 s |
| alu_2 | 1 | 是 | 是 | success / 29 s | 1 | 是 | 是 | success / 3 s |
| alu_3 | 1 | 是 | 是 | success / 29 s | 4 | 否 | 是 | success / 2 s |
| alu_4 | 5 | 否 | 是 | success / 28 s | 6 | 否 | 否 | success / 3 s |
| counter-1 | 2 | 否 | 是 | success / 29 s | 1 | 是 | 是 | success / 3 s |
| counter-2 | 9 | 否 | 否 | success / 28 s | 1 | 是 | 是 | success / 3 s |
| counter-3 | 无排名命中 | 否 | 否 | success / 29 s | 无排名命中 | 否 | 否 | success / 3 s |
| fsm_16-1 | 43 | 否 | 否 | success / 29 s | 7 | 否 | 否 | success / 3 s |
| fsm_16-2 | 52 | 否 | 否 | success / 29 s | 2 | 否 | 是 | success / 3 s |
| fsm_16-3 | 48 | 否 | 否 | success / 29 s | 9 | 否 | 否 | success / 3 s |

## 汇总

| 方法 | 成功 / 超时 / 错误 | Top-1 | Top-5 | 平均外层运行耗时 | 总外层运行耗时 |
|---|---|---:|---:|---:|---:|
| Tarsel | 10 / 0 / 0 | 2/10（20%） | 4/10（40%） | 28.8 s | 288 s |
| Wit-HW | 10 / 0 / 0 | 3/10（30%） | 6/10（60%） | 2.9 s | 29 s |

首命中排名仅在出现至少一个命中候选时计算：Tarsel 为 18.67，Wit-HW 为 3.67。该数值不应将 Counter-3 的无命中案例当作某个任意的大排名值。

## 两个案例分析

1. **alu_1：Wit-HW 的 Top-5 命中而 Tarsel 未命中。** 真值为第 12、13 行。Wit-HW 将第 12、13 行排为第 2、3 名；Tarsel 将第 12 行排为第 7 名、第 13 行排为第 12 名。该差异表明在本次有限参数下，Wit-HW 生成的 witness 测试使 ADD/SUB 分支比 Tarsel 的截断采样更早进入候选范围。
2. **counter-2：Wit-HW Top-1 命中而 Tarsel 排第 9。** 真值为第 50 行 `overflow_out` 赋值。Wit-HW 的第 1 名候选覆盖第 48--50 行；Tarsel 的第 9 名才覆盖该行。该例体现时序逻辑中触发窗口与测试构造方式会显著影响频谱区分度。

## 边界与解释

- 本批次采用 `iter=10`，低于 Wit-HW 默认的 100 次迭代，因此只应解释为课程最低规模复现，不能直接与论文的全预算数字横向比较。
- Tarsel 与 Wit-HW 的“外层耗时”包含当前脚本、文件系统、编译缓存和仿真开销，不应直接解释为算法内部计算复杂度的严格比较。
- Counter-3 两种方法均未覆盖真实第 39 行；它是有效的失败案例，不应从分母中剔除。
- 真值表只用于离线评估；算法运行时只使用 `bug-info` 中的设计、testbench、初始触发输入和自身生成的测试。
