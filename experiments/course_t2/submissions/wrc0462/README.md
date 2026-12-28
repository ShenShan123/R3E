# 题目二 · 形式 B（论文实验复现）提交材料

**姓名**：王瑞畅　**学号**：126132024493
**形式**：形式 B（MEIC 论文实验复现，48 例子集 + 适配复现）
**目标分支**：R3E 的 `course` 分支
**基线**：`7d00194`（`course` 分支提交；其上游 `main` 为 `a1f3d61`）

本目录是形式 B 要求"通过 PR 提交复跑脚本、配置、逐轮记录及最后版本的验证证据"的完整材料。

---

## 一、这是什么实验

复现 ICCAD 2024 论文 **MEIC**（`SEU-ACAL/reproduce-MEIC-ICCAD-24@5ad0d8a`）的 RTL 迭代调试流程，并在同一批 48 个案例上比较：

| 实验臂 | 说明 | 预算 |
|---|---|---|
| **单次修复**（基线） | 1 次模型调用，不评分、不回滚 | 1 次调用 |
| **MEIC 迭代**（规定方法） | 保持作者的调试、评分、候选保存与回退机制，最多 10 轮 | ≤20 次调用 |
| **证据门禁**（消融） | 判据改为可观测验证证据（编译/仿真/日志/超时），轮数上限相同 | ≤30 次调用 |

每一臂跑 2 次重复，共 48 × 2 × 3 = 288 次运行。

**主要结果**：单次修复 69.8%，MEIC 70.8%（+1.0 pp，McNemar p = 1.00），证据门禁 74.0%（p = 0.50）。
迭代没有统计显著的优势，token 消耗约 24 倍；同一方法两批运行的自行波动达 3.2 pp，大于方法间差异。

---

## 二、目录结构

```
wrc0462/
├── README.md                    ← 本文件
├── report/                      课程报告 PDF 与附录 D（修复前后记录）
├── scripts/                     复跑脚本（批量/样例/取证/统计），framework_patch/ 为对 MEIC 的改动补丁
├── config/                      环境清单、依赖、配置样例、案例清单与选择规则
├── records/                     逐案例结果、逐轮总表、矩阵统计、偏差证据
└── evidence/                    4 个分析案例的逐轮产物与日志、区分性验证输出
```

---

## 三、怎么复跑（从零）

前置：Python ≥ 3.11、ModelSim SE-64 10.4（`vsim` 在 PATH、`LM_LICENSE_FILE` 有效）、一个 DeepSeek 兼容的模型接口。

```bash
# 1. 取论文作者仓库并固定版本
git clone https://github.com/SEU-ACAL/reproduce-MEIC-ICCAD-24.git
cd reproduce-MEIC-ICCAD-24
git checkout 5ad0d8a82efdcf8a93fdf99b2cdbbbe4981665c6

# 2. 应用本文的适配补丁（4 处实现缺陷修复 + 新增单次修复/证据门禁脚本）
git apply /path/to/scripts/framework_patch/meic_adaptation.patch

# 3. 配置模型（复制模板后填密钥，最多三行）
cp Framework/api.ini.example Framework/api.ini

# 4. 把本目录的 config/ 与 scripts/ 放到 MEIC 仓库根
cp ../wrc0462/config/cases_48.csv .
cp ../wrc0462/scripts/*.py .
cp ../wrc0462/scripts/framework_patch/*.py Framework/   # 若未用补丁，也可直接拷贝这两个新脚本

# 5. 单例复跑（最小样例，约 10 秒）
python demo_case.py --case accu_syn_declared_var

# 6. 完整对照（48 例 × 2 重复 × 3 臂，约 1.5 小时）
python run_batch.py --repo . --method single_shot --cases cases_48.csv --out results_single_shot_r1.csv
python run_batch.py --repo . --method meic        --cases cases_48.csv --out results_meic_r1.csv
python run_batch.py --repo . --method meic_evidence --cases cases_48.csv --out results_meic_evidence_r1.csv

# 7. 统计与验证
python analyze_matrix.py --glob "results_*_r*.csv" --out matrix.md
python compile_sim_stats.py
python verify_reference.py          # 缺陷版 vs 参照版，从零重跑 26 例
python make_per_round.py            # 生成 records/results_per_round.csv
```

---

## 四、对应形式 B 第 5 条要求的材料

| 要求 | 位置 |
|---|---|
| 复跑脚本 | `scripts/`：`run_batch.py`、`demo_case.py`、`verify_reference.py`、`analyze_matrix.py`、`compile_sim_stats.py`、`make_per_round.py`、`make_case_list.py`、`case_study.py`；`framework_patch/meic_adaptation.patch` 与两个新增模块 |
| 配置 | `config/env_manifest.md`（版本与适配清单）、`requirements.txt`、`api.ini.example`、`config_示例.json`、`cases_48.csv`、`cases_48_清单.csv`、`案例选择说明.md` |
| 逐轮记录 | `records/results_per_round.csv`（429 行：每次尝试的编译/仿真/代码哈希/第一条报错）；`records/results_per_round_decisions.csv`（165 条评分与接受/回退决策，来自日志的 original/modified 分数与 Move on / Please fix 行）；`evidence/logs/`（全部 48 份 MEIC 臂日志）；`evidence/evidence_json/`（48 份证据门禁逐轮决策）；`evidence/cases/*/design(0..n)/`（逐轮源码与 `vcompile.txt`、`vsim.txt`） |
| 最后版本的验证证据 | `records/results_reference_check.csv`（48 例，逐例给出缺陷版与参照版、判定与来源）、`records/verify_reference.log`、`evidence/cases/*/design/`（最终产物与验证报告）。注意 `design(0)` 是原始缺陷代码，`design(i)` 是第 i 轮开始时的已接受版本，最后的 `design` 是最终版本 |

## 五、报告与数据的对应

| 报告中的内容 | 对应文件 |
|---|---|
| §3.1 表 1 缺陷版/参照版可区分性 | `records/results_reference_check.csv` |
| §4 表 2–表 7 全部数字 | `records/results_*.csv`、`records/matrix.md` |
| §5 三个案例（含 9 轮失败） | `evidence/cases/` 与 `report/附录D_修复前后记录.pdf` |
| §6 与论文的差异、表 8 | `config/env_manifest.md` 第三节 |
| §8 五要素研究问题 | `report/课程报告_终稿.pdf` |

## 六、与论文的适配（子集复现 + 适配复现）

- 模型：GPT-4-Turbo → `deepseek-chat`；接口：Assistants API → `chat.completions`（作者私有 Assistant 外部不可调用）。
- 案例：178 个错误变体 → 48 例子集（15 个设计，语法/功能各 24）。
- 其余设置保持一致：规格、初始 RTL、初始反馈、测试平台、轮数上限 10、超时 900 s、通过判据（编译 `Errors: 0` 且仿真 `Your Design Passed`）。
- 未修改 `ErrorSet/`：设计文件、规格与测试平台与上游逐字节一致。

详细对照见 `config/env_manifest.md`。
