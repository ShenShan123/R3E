# 题目一 · 面向 RTL 修复的缺陷定位与验证反馈

课程基线使用 Wit-HW 作者仓库的 Tarsel 默认配置，在固定的 12 个缺陷、4 个设计上实跑。定位结果按 DUT 源码行评分。A 可用这份基线设计实验。B 在同一批输入上完成 Tarsel 与 Wit-HW 的论文对照。C 用同一评分器比较自己的模块与课程基线。

| 公开集实跑                 |          结果 |
| -------------------------- | ------------: |
| Top-1                      | 4/12（33.3%） |
| Top-5                      | 5/12（41.7%） |
| 生成排序                   |         12/12 |
| 工具失败或超时             |          0/12 |
| 真值至少有一行出现在候选集 |          6/12 |
| 逐例总耗时中位数           |       20.28 s |
| 排序耗时中位数             |      0.834 ms |

逐例记录和机器可读汇总见 `teacher_results/`。完整排序、模拟器日志与原始覆盖率随公开实验包提供。教师另外在整设计留出集上跑过相同基线，留出清单和结果由教师保管。[公开实验包](teacher_results/course_t1_public_20261206.tar.gz) · [课程任务](TASK.md) · [20 个 RTL 设计](rtl_designs/designs.csv)

## 复跑

在 R3E 仓库根目录运行 `bash run.sh t1 quickstart`。脚本准备固定案例并运行 smoke。已有 Verilator 时使用当前环境，缺少 Verilator 时在 Linux x86-64 上安装固定的 OSS CAD Suite。以下分步命令在本目录运行。

参考环境为 Ubuntu 22.04 x86-64、Python 3.11.6、GNU Make 4.3、g++ 11.4.0、Verilator 5.035 devel rev v5.034-106-ge6a997e31。基线和 C 接口只需要 Python 标准库、Git、Verilator、make、g++、Perl 和 Bash。R3E 的可见反馈代码快照随发行包提供。Wit-HW 的作者代码和案例由 `setup` 按固定提交取回，并检查源码与案例 SHA-256。

```bash
# 如果课程机已提供相同版本，可直接用课程机的工具路径。
# 自备 Linux x86-64 环境可用此脚本安装教师使用的 OSS CAD Suite 版本。
bash env/install-oss-cad.sh
export PATH="$PWD/.t1-env/toolchain/oss-cad-suite/bin:$PWD/.t1-env/toolchain/oss-cad-suite/py3bin:$PATH"

bash run.sh t1 setup
bash run.sh t1 smoke
bash run.sh t1 baseline
bash run.sh t1 compare --impl example_method.py
```

`smoke` 的预期为第一位 `buggy_designs/decoder_3_to_8/decoder_3_to_8_buggy_1.v:20`。通常每例需要约 20 秒，公开全量串行实跑约 4 分钟。已有输出目录时用 `--out <新目录>`。评分时用默认的 `--jobs 1`。如已有指定提交的作者仓库，可在运行 `setup` 前设置 `WIT_HW_ROOT`，离线复跑。支持从 R3E 源码树的 `experiments/course_t1` 调用同一入口。

公开集可直接从发行包的逐例结果重算。评分器需要全量清单与原定顺序。

```bash
bash run.sh t1 score --results teacher_results/results.json --out t1-rescore
```

工具归档来自 OSS CAD Suite 的 2025-03-30 Linux x64 发行版。源案例与定位实现固定为 Wit-HW 提交 `0ac47ed716e9a40b30de6a42f0a19a82ef51ed15`。R3E 可见反馈固定为 `03440711708b5fa419f40ebb71db95e97dc703b6`。[OSS CAD Suite 发行版](https://github.com/YosysHQ/oss-cad-suite-build/releases/tag/2025-03-30) · [Wit-HW 源提交](https://github.com/magicYang1573/Wit-HW/tree/0ac47ed716e9a40b30de6a42f0a19a82ef51ed15) · [R3E](https://github.com/ShenShan123/R3E)

## 案例、行号与验证反馈

- `cases.json` 固定作者目录中 decoder、ALU、counter、FSM 各自编号 1–3 的缺陷。按编号选样，未根据命中结果换例。这是作者数据的课程子集，包含组合和时序案例。
- 每例用原作者触发输入、测试平台和 RTL。教师侧将原始触发输入在缺陷版本与参考版本上分别仿真，再用 R3E 的 `compare_traces` 和 `evidence_window` 生成 Blue 可见的失败信号、首个错误采样位置和期望/观测输出。参考 RTL 和真值标签由运行器持有。教师另以整设计留出评估泛化。这里执行了红蓝的验证与信息边界，模型调用数为 0。
- Tarsel 保留作者的首错采样、覆盖矩阵、错误区间判定与可疑度公式，使用 `delta_F=2`、`delta_f=1`。同分按作者覆盖记录次序。先产生原始覆盖点排序，再投影到 DUT 文件的 1-based `l` 行号，过滤测试平台，重复坐标只保留最靠前的一条。覆盖区间 `S` 保留在原始证据中，得分只按 `l`。原作者入口与课程入口在 smoke 样例的 21 个原始覆盖点上顺序与分值一致。
- 标签来自固定提交的 buggy/reference 差异与作者注释，排除空白、格式和上下文行。多位置缺陷按任一真值行首次命中计，缺失语句用缺陷版本的原注释行。Blue 输入中的源码注释以空格遮盖，坐标保持不变。课程分数以所有固定案例为分母，超时、异常、无排序和未命中均记为零命中，状态单独保留。
- 公开集 6 例真值在覆盖锚点候选集中。ALU-1 的两个真值行分别到 DUT 排序第 4、5 位，首个原始覆盖点名次为 7。ALU-3 的真值第 26 行落在第 25 行的覆盖范围内，锚点排序无法直接命中。FSM-3 的真值在候选集，排第 30 位。在本版固定候选集上，排序改进的公开集 Top-5 上限为 6/12。

## C · 方法改进

提交一个可关闭的 Python 模块。模块实现 `rank(evidence)`，返回最多 5 项 `{"file": "...", "line": 20}`，顺序即排名。可从 `example_method.py` 开始。它用于演示接口，双样例对照里 Top-1 下滑。

- 两组共用仿真、触发输入、测试台、期望/观测 CSV、失败窗口和候选集。模块可基于 `rtl`、`expected_trace`、`observed_trace`、`visible_feedback`、`evidence_window`、`interval_coverage` 和 `coverage_points` 重抽取反馈或排序。候选约束以 `candidates` 为准。运行器拒绝重复、越界和非候选坐标，并记录异常、输出不稳定和超时。
- 单例上限 180 秒，公共取证阶段 175 秒，单次排序子进程 5 秒。两组各跑 3 次排序，要求输出相同。排序耗时取方法执行三次的中位数，计入模块导入与排序。子进程启动时间只计入超时。总耗时按公共取证实测加一次中位排序耗时计算。评分器比较同次运行的配对排序耗时，速度观察限于定位环节。
- `summary.json` 给出 Top-1、Top-5 的分子和固定分母、新命中和退步案例、配对耗时以及准确率和速度判定。Top-1 不降的同时 Top-5 增加可得准确率收益。两档命中数均不降且配对总排序耗时下降可得速度收益。速度项以同机可重复差异为依据。公开、留出各按同样的规则判定。
- 教师在干净运行器上执行可信提交并检查方法代码。模块只使用传入的证据，避免读取标注、作者原 RTL 的注释、参考 RTL 或运行路径之外的数据。提交至少一个回归测试和逐例对照结果。课程 PR 入口为 R3E。[R3E](https://github.com/ShenShan123/R3E)

## B · 论文复现

Wit-HW 的 Python 依赖由独立虚拟环境安装，安装需联网并使用 Python 3.11 及其开发头文件。脚本固定 NumPy、SciPy、Cython 与 FastDTW 版本。复现用例沿用 `cases.json`。Wit-HW 的默认迭代数为 100，默认相似性及多样性设置由作者入口提供。

```bash
bash env/setup-wit-hw.sh
source .t1-env/wit-hw-python/bin/activate
bash run.sh t1 wit-hw-smoke
```

这个 smoke 固定 Python 和 NumPy 随机种子为 2026，对同一个 decoder 样例保留作者排名。教师实跑完成 100 次迭代，作者入口记录耗时 28.35 秒，日志见 `teacher_results/checks/wit-hw-smoke/`。完整 B 实验须逐例向作者 `withw/run.py --case_info_file <路径>` 传入与 Tarsel 一致的案例，固定并记录种子与配置。两组都用相同的 DUT `file:l` 投影和标签评分，记录所有失败与超时。课程基线覆盖 Tarsel 组，Wit-HW 全量对照由 B 完成。[Wit-HW 论文](https://arxiv.org/abs/2508.14414) · [Tarsel 论文](https://ieeexplore.ieee.org/document/9978399/)
