# RTL 故障定位复现实验：提交说明

本目录对应“Wit-HW 与 Tarsel 十案例对照”实验。实验固定 10 个缺陷实例，覆盖 ALU、Counter、FSM-16 三种设计；案例均在批量运行前由 `案例清单/case_manifest.tsv` 固定。

## 环境

- Ubuntu 24.04（WSL）
- Python 3.12.3（仓库要求：>= 3.11）
- Verilator 5.030（仓库要求：>= 5.027）

## 目录和材料

- `案例清单/case_manifest.tsv`：固定案例清单、来源配置及初始触发输入；`case_manifest.xlsx` 为便于查看的版本。
- `脚本/run_batch.sh`：同批运行 Tarsel 与 Wit-HW 的脚本。
- `脚本/run_case.py`：Tarsel 的单案例参数入口；不改变其定位逻辑。
- `脚本/evaluate_results.ps1`：离线统计脚本。人工真值只在此脚本中用于 Top-K 评价，不被传给任一算法。
- `结果/status.tsv`：每例的状态、耗时和包内原始日志路径。
- `结果/tarsel/*.log`：Tarsel 完整排序日志。
- `结果/withw/*/result.txt`：Wit-HW 完整排序结果。
- `源文件快照/`：每例的 bug-info、正确/错误 RTL、testbench 与初始触发输入。

## 最小运行样例

在 Wit-HW 源码根目录中运行。提交包内的对应脚本位于 `脚本/`，而源码根目录的运行入口仍为 `tarsel/run_case.py` 与 `withw/run.py`：

```bash
python3 tarsel/run_case.py \
  --case_info_file buggy_designs/alu/bug-info-1.json \
  --data_dir example/minimal_alu_1 \
  --delta_F 2 \
  --delta_f 1

python3 withw/run.py \
  --case_info_file buggy_designs/alu/bug-info-1.json \
  --data_dir example/minimal_alu_1 \
  --iter 10
```

Tarsel 的原始日志将显示正确/错误设计均被编译和仿真，并输出 Error Matrix；`True` 表示该输入使正确与错误设计的观测结果不同。

## 十案例批处理与统计重建

在源码根目录中以提交包中的 `脚本/run_batch.sh` 运行批处理；在提交包根目录中，可用以下命令从包内原始结果重建结果表：

```powershell
.\脚本\evaluate_results.ps1 `
  -ArtifactDir .\结果 `
  -OutFile .\结果\rebuilt_results_check.md
```

批处理固定参数：Wit-HW `iter=10`，Tarsel `delta_F=2`、`delta_f=1`，单例外层超时 180 秒。两种方法接收相同 `bug-info` 配置及其初始 bug-trigger 输入；之后的测试由各自算法产生。

## 评价规则

人工比对正确/错误 RTL 形成真实错误位置。候选节点的 `l:` 或 `S:` 覆盖任一真实错误行即记为命中；多行缺陷覆盖任一行即算该案例命中。主结果固定以 10 例为分母；无命中、无排序、超时均不命中，并分别记录状态。

## 补充复现证据

- `VERSION.md`：上游版本参考、Python / Verilator / Python 依赖版本及固定参数。
- `案例清单/selection_record.md`：候选池与在查看结果前固定的选例、排除和重复策略。
- `结果/run_config.txt`：批处理实际使用的参数记录。
- `最小样例/alu_1_tarsel.log`：重新实际运行的 ALU-1 Tarsel 最小样例原始日志。

## 课程仓库提交

将本目录整体提交至课程仓库的 `submissions/Pang-PNG-sketch/format_b_wit_hw/`，再创建指向 `ShenShan123/R3E:main` 的 Pull Request。材料不会修改原始 RTL。
