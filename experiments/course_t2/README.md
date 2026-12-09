# 题目二 · RTL 修复候选选择与回退

本目录提供候选管理基线、固定验证记录和评分器。在仓库根目录运行以下命令。回放只需 Python 3.11 或更高版本的标准库。

~~~bash
bash run.sh t2 quickstart
bash run.sh t2 baseline --out t2-baseline
bash run.sh t2 compare --impl ./my_method.py --out t2-compare
~~~

也可在本目录运行 `bash run.sh baseline --out t2-baseline`。根目录的 `t2` 入口直接进入本目录。

## 教师基线

公开集包含 7 组、25 条候选记录。3 组按预定顺序在 ErrorSet 原缺陷、参考候选及重复候选上实际启动验证，共 12 次编译、9 次仿真。4 组是人工边界记录，覆盖全未知、全失败、相同 RTL 改用测试或工具配置，以及只有其他测试通过。真实组的候选顺序是课程编排，候选不来自模型迭代。教师另外用整序列留出进行检查。

| 公开集回放 | 保留经规定验证的组 | 误接受 | 丢失已通过结果 | 验证请求 |
| --- | ---: | ---: | ---: | ---: |
| 最近一个经规定验证通过的候选 | 4/7 | 0 | 0 | 25 |
| 最后一个候选，边界对照 | 2/7 | 0 | 2 | 25 |

两种策略都向验证回调请求每条候选的结果。最后候选策略保留最后一条记录及其真实验证状态，其他验证条件下的结果标记为 `out_of_scope`。基线在 4 组有合格通过记录的序列中全部成功保留。25 次请求中有 5 次重复完整验证身份，实跑组为 3 次。请求数是回放计数，策略耗时是回放量测。实际编译及仿真耗时见工具日志。[固定记录](fixtures/records.json) · [汇总](teacher_results/summary.json) · [逐组输出](teacher_results/per_group.json) · [实跑日志](teacher_results/tool_runs.json)

## 模块接口

提交独立 Python 文件中的 `choose(requests, required, verify)`。按原序处理请求，在需要验证时调用 `verify(candidate_id)`。该调用返回状态，输入请求隐藏验证结果。每条请求包含 `candidate_id`、`rtl_sha256`、`tests_sha256` 和 `config_sha256`。仅当三个哈希均相同且已有可复用结论时才允许复用，同组内作用域包含测试和工具配置。

返回包含 `candidate_id`、`status`、`reason` 的字典。保留已通过候选用 `status="pass"` 并引用该候选的准确验证结果。无经规定验证通过者用 `candidate_id=None` 和 `status="no_verified_pass"`。运行器依据独立记录及实际发出的回放请求判定误接受和丢失。将失败、未知、未验证或仅在另一测试条件通过的候选标为通过，均记为误接受。选择理由应可追溯到验证记录或完整身份一致的复用。

比较以验证请求数计成本。公开集的有效改进要求误接受为 0，保留通过组数至少为 4，实际发出的回放请求少于 25。验证调用由回放器计数，差值表示预计可少发的请求。若要量化实际加速，须按两种策略重新调用编译与仿真，并把策略开销计入。逐组结果保留候选选择、理由、真实状态、可保留候选、请求顺序及耗时。

## 重新采集工具记录

该步骤需要 Icarus Verilog 的 `iverilog` 和 `vvp`。教师使用同一 OSS CAD Suite 中的 Icarus 13.0 开发版，具体版本与命令记录在工具日志中。采集器检查 MEIC 提交和各输入文件的 SHA-256。固定的 MEIC 提交为 `5ad0d8a82efdcf8a93fdf99b2cdbbbe4981665c6`。[MEIC 固定版本](https://github.com/SEU-ACAL/reproduce-MEIC-ICCAD-24/tree/5ad0d8a82efdcf8a93fdf99b2cdbbbe4981665c6)

~~~bash
git clone https://github.com/SEU-ACAL/reproduce-MEIC-ICCAD-24.git /tmp/meic-course
git -C /tmp/meic-course checkout 5ad0d8a82efdcf8a93fdf99b2cdbbbe4981665c6
bash run.sh t2 collect --meic-root /tmp/meic-course --out t2-collected
bash run.sh t2 baseline --records t2-collected/records.json
~~~

两个加法器的参考实现由课程提供。交通灯参考来自本仓库的 RTLLM clean RTL，采集时将顶层名适配到 ErrorSet 测试台。两个加法器测试台各在刺激循环前加一个 `#0`，确保同一时刻的向量初始化先完成。验证向量、判定表达式及通过条件采用原测试台。测试集合哈希按实际参与编译的测试台计算。遇到无明确结论、超时或工具异常均不会标为通过。本文数据的通过范围为相应提供的测试集。

B 的论文复现使用作者 Framework、ModelSim 和自行配置的模型接口，见课程题目。教师采集和课程回放的模型调用数为 0。[题目二](TASK.md) · [MEIC 论文](https://arxiv.org/abs/2405.06840)
