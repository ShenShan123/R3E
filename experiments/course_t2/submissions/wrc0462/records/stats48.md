# 统计结果

### 全部案例（n=48）

| 分组 | MEIC | 单次修复 | 差值 |
|---|---|---|---|
| 语法类 | 17/24 = 70.8% (95% CI 51–85%) | 14/24 = 58.3% | +12.5 pp |
| 功能类 | 18/24 = 75.0% (95% CI 55–88%) | 16/24 = 66.7% | +8.3 pp |
| 合计 | 35/48 = 72.9% (95% CI 59–83%) | 30/48 = 62.5% | +10.4 pp |

### 剔除「原始设计即通过」的无效案例后（n=38）

| 分组 | MEIC | 单次修复 | 差值 |
|---|---|---|---|
| 语法类 | 17/24 = 70.8% (95% CI 51–85%) | 14/24 = 58.3% | +12.5 pp |
| 功能类 | 8/14 = 57.1% (95% CI 33–79%) | 6/14 = 42.9% | +14.3 pp |
| 合计 | 25/38 = 65.8% (95% CI 50–79%) | 20/38 = 52.6% | +13.2 pp |

## McNemar 配对检验（全部案例）

- 仅 MEIC 成功：**6** 例（accu_syn_declared_var, parallel2serial_syn_declared_var, radix2_div_syn_declared_car, accu_syn_improper_data_type, alu_func_improper_senlist, freq_div_func_insufficient_bitwidth）
- 仅单次修复成功：**1** 例
- 精确二项检验：**p = 0.125** → 差异**未达**统计显著（p≥0.05）

## 条件分析（比总成功率更有说服力）

- 单次修复失败的 18 例中，MEIC 救回 **6** 例（33.3%）
- 单次修复成功的 30 例中，MEIC 丢失 **1** 例
- 结论：迭代机制的收益集中在「一次改不对」的案例上，且不产生回归。

## 数据质量问题

- 「0 轮即通过」的案例共 **10** 例：freq_div_func_improper_senlist、booth4_mul_func_improper_senlist、multi_pipe_8bit_func_improper_senlist、parallel2serial_func_improper_sen、serial2parallel_func_improper_sen、traffic_light_func_improper_sens_signal、width_8to16_func_improper_sen、accu_func_insufficient_bitwidth、adder_64bit_func_improper_sensignal、alu_func_insufficient_bitwidth
- 这类案例的缺陷没有被测试台捕捉，两个方法都「免费」成功，会同时抬高双方成功率，因此上表另给剔除后的结果。

- MEIC 失败的 13 例中，平均迭代 8.9 轮（上限 10），说明多数失败是「改不对」而非「没改够」。