# 逐案例对照（48 例）

| 案例 | 类型 | MEIC | 轮数 | 单次修复 | 差异 |
|---|---|---|---|---|---|
| accu_syn_declared_var | syn | ✅ | 1 | ❌ | **MEIC 独有** |
| accu_syn_improper_data_type | syn | ✅ | 4 | ❌ | **MEIC 独有** |
| adder_32bit_syn_declared_module | syn | ❌ | 9 | ❌ | 都失败 |
| adder_32bit_syn_improper_data_type | syn | ❌ | 9 | ❌ | 都失败 |
| adder_8bit_syn_improper_data_type | syn | ❌ | 9 | ❌ | 都失败 |
| adder_8bit_syn_nonprintable | syn | ❌ | 9 | ❌ | 都失败 |
| adder_64bit_syn_declared_var | syn | ✅ | 1 | ✅ | 都成功 |
| adder_64bit_syn_improper_data_type | syn | ✅ | 1 | ✅ | 都成功 |
| alu_syn_improper_data_type | syn | ✅ | 1 | ✅ | 都成功 |
| alu_syn_nonprintable | syn | ✅ | 4 | ✅ | 都成功 |
| asyn_fifo_syn_assign_sub-exprs | syn | ✅ | 1 | ✅ | 都成功 |
| asyn_fifo_syn_declared_var | syn | ✅ | 1 | ✅ | 都成功 |
| div_16bit_syn_declared_var | syn | ❌ | 9 | ❌ | 都失败 |
| div_16bit_syn_improper_data_type | syn | ❌ | 9 | ❌ | 都失败 |
| freq_div_syn_declared_var | syn | ✅ | 2 | ✅ | 都成功 |
| freq_div_syn_improper_data_type | syn | ✅ | 1 | ✅ | 都成功 |
| booth4_mul_syn_declared_var | syn | ✅ | 1 | ✅ | 都成功 |
| booth4_mul_syn_improper_data_type | syn | ✅ | 1 | ✅ | 都成功 |
| multi_pipe_8bit_syn_declared_var | syn | ✅ | 1 | ✅ | 都成功 |
| parallel2serial_syn_declared_var | syn | ✅ | 1 | ❌ | **MEIC 独有** |
| radix2_div_syn_declared_car | syn | ✅ | 2 | ❌ | **MEIC 独有** |
| serial2parallel_syn_declared_var | syn | ✅ | 1 | ✅ | 都成功 |
| traffic_light_syn_assign_sub-exp | syn | ❌ | 8 | ✅ | **单次独有（回归）** |
| width_8to16_syn_declared_var | syn | ✅ | 1 | ✅ | 都成功 |
| accu_func_improper_sensignal | func | ✅ | 2 | ✅ | 都成功 |
| accu_func_insufficient_bitwidth | func | ✅ | 0 | ✅ | 都成功 |
| adder_32bit_func_insufficient_bitwidth | func | ❌ | 9 | ❌ | 都失败 |
| adder_32bit_func_logical_error | func | ❌ | 9 | ❌ | 都失败 |
| adder_8bit_func_logical_error | func | ❌ | 9 | ❌ | 都失败 |
| adder_8bit_func_missing_port_connection | func | ❌ | 9 | ❌ | 都失败 |
| adder_64bit_func_blocknonblock | func | ✅ | 1 | ✅ | 都成功 |
| adder_64bit_func_improper_sensignal | func | ✅ | 0 | ✅ | 都成功 |
| alu_func_improper_senlist | func | ✅ | 1 | ❌ | **MEIC 独有** |
| alu_func_insufficient_bitwidth | func | ✅ | 0 | ✅ | 都成功 |
| asyn_fifo_func_improper_sensignal_ | func | ✅ | 1 | ✅ | 都成功 |
| asyn_fifo_func_insufficient_bitwidth | func | ✅ | 1 | ✅ | 都成功 |
| div_16bit_func_improper_sen | func | ❌ | 9 | ❌ | 都失败 |
| div_16bit_func_insufficient_bitwidth | func | ❌ | 9 | ❌ | 都失败 |
| freq_div_func_improper_senlist | func | ✅ | 0 | ✅ | 都成功 |
| freq_div_func_insufficient_bitwidth | func | ✅ | 1 | ❌ | **MEIC 独有** |
| booth4_mul_func_improper_senlist | func | ✅ | 0 | ✅ | 都成功 |
| booth4_mul_func_insufficient_bitwidth | func | ✅ | 1 | ✅ | 都成功 |
| multi_pipe_8bit_func_improper_senlist | func | ✅ | 0 | ✅ | 都成功 |
| parallel2serial_func_improper_sen | func | ✅ | 0 | ✅ | 都成功 |
| radix2_div_func_blocknonblock | func | ✅ | 1 | ✅ | 都成功 |
| serial2parallel_func_improper_sen | func | ✅ | 0 | ✅ | 都成功 |
| traffic_light_func_improper_sens_signal | func | ✅ | 0 | ✅ | 都成功 |
| width_8to16_func_improper_sen | func | ✅ | 0 | ✅ | 都成功 |

- 总计 **48** 例，MEIC 成功 **35**，单次修复成功 **30**
- 两者都成功 **29** 例
- 仅 MEIC 成功 **6** 例：accu_syn_declared_var, accu_syn_improper_data_type, parallel2serial_syn_declared_var, radix2_div_syn_declared_car, alu_func_improper_senlist, freq_div_func_insufficient_bitwidth
- 仅单次修复成功（MEIC 回归）**1** 例：traffic_light_syn_assign_sub-exp
- 两者都失败 **12** 例
- 0 轮即通过（测试台未捕捉缺陷）**10** 例