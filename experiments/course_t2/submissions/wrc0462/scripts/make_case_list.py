"""生成符合题目要求的案例清单：设计 ID、缺陷 ID、来源、输入、测试平台、选择规则。"""

from __future__ import annotations

import csv
import os
import re

ROOT = os.environ.get("MEIC_ROOT") or os.path.dirname(os.path.abspath(__file__))
SRC = "SEU-ACAL/reproduce-MEIC-ICCAD-24@5ad0d8a ErrorSet"
OUT_CSV = os.path.join(ROOT, "cases_48_清单.csv")
OUT_MD = os.path.join(ROOT, "案例选择说明.md")


def variants(design: str, kind: str) -> list[str]:
    d = os.path.join(ROOT, "ErrorSet", design)
    return sorted(f[:-2] for f in os.listdir(d)
                  if f.endswith(".v") and f.startswith(f"{design}_{kind}_"))


def main() -> None:
    rows = list(csv.DictReader(open(os.path.join(ROOT, "cases_48.csv"), encoding="utf-8-sig")))
    out = []
    for r in rows:
        design = r["design"]
        defect = r["case_id"].split("::")[1]
        kind = "syn" if "_syn_" in defect else "func"
        pool = variants(design, kind)
        idx = pool.index(defect) + 1 if defect in pool else 0
        out.append({
            "case_id": r["case_id"],
            "design_id": design,
            "defect_id": defect.split(f"{design}_{kind}_", 1)[-1],
            "error_type": "语法/编译" if kind == "syn" else "功能",
            "source": SRC,
            "input_spec": os.path.join(r["design_dir"], r["spec_file"]),
            "testbench": os.path.join(r["design_dir"], r["testbench_file"]),
            "design_file": os.path.join(r["design_dir"], r["design_file"]),
            "selection_rule": f"{kind} 变体按文件名排序第 {idx} 个",
            "defects_in_design": len(variants(design, kind)),
        })
    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)

    designs = sorted({o["design_id"] for o in out})
    total_variants = sum(len(variants(d, k)) for d in designs for k in ("syn", "func"))
    syn = sum(1 for o in out if o["error_type"].startswith("语法"))
    print(f"设计 {len(designs)} 个，缺陷实例 {len(out)} 个（语法 {syn} / 功能 {len(out)-syn}）")
    print(f"这些设计在 ErrorSet 中共有 {total_variants} 个变体，本文取 {len(out)} 个")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(f"""# 案例选择规则与排除说明

## 一、来源与版本

- **数据集**：`ErrorSet`，随 SEU-ACAL/reproduce-MEIC-ICCAD-24 的 `5ad0d8a` 提交发布，未作任何修改。
- **规模**：15 个设计、191 个缺陷变体（语法类 113、功能类 78）。
- **本文使用**：48 个缺陷实例，覆盖全部 15 个设计。

## 二、选择规则（在看到任何运行结果之前确定）

1. 对每个设计，把 `_syn_` 与 `_func_` 变体分别**按文件名升序排序**；
2. 语法类取排序后的**前 2 个**，功能类取排序后的**前 2 个**；
3. 变体不足 2 个的设计（只有 1 个语法或 1 个功能变体）取 1 个。

结果：9 个设计各 4 例、6 个设计各 2 例，合计 48 例（语法 24 + 功能 24）。

**这条规则是"按文件名排序取前几个"，与运行结果无关**，因此不存在"看到结果后只保留成功案例"。
清单在批量运行前冻结为 `cases_48.csv`，之后未增删。

## 三、为什么只取 48 例（子集复现）

全量 191 例 × 3 个实验臂 × 2 次重复 = 1146 次运行，按实测单例平均 20 秒估算需约 6.4 小时纯运行时间，
且模型调用成本约为本文的 4 倍。本文取 48 例做一个**子集复现**，在报告中明确标注，不与论文的 178 例直接比较。

## 四、被排除的案例及理由

| 类别 | 数量 | 理由 |
|---|---|---|
| 未选中的 ErrorSet 变体 | 143 | 按上述排序规则未进入前 2 位，属**预先排除**，与运行结果无关 |
| 已选中但缺陷未被测试触发 | 10 | **运行后才发现**：原始缺陷代码直接通过仿真（见报告表 1）。保留在清单与结果中，但标注为无效样本，不计入任何成功率 |
| 已选中但三臂均未修复 | 12 | 无法验证"缺陷版 vs 参照版"的区分性，同样保留并标注 |

后两类**没有从结果中删除**，只是单独标注；报告表 1 与表 3 均可复核。

## 五、字段说明（`cases_48_清单.csv`）

| 字段 | 含义 |
|---|---|
| `case_id` | `设计::变体` 唯一标识 |
| `design_id` | 设计 ID |
| `defect_id` | 缺陷 ID（变体名去掉设计前缀） |
| `error_type` | 语法/编译 或 功能 |
| `source` | 数据集来源与版本 |
| `input_spec` | 设计说明文件 |
| `testbench` | 测试平台文件 |
| `design_file` | 带缺陷的设计文件 |
| `selection_rule` | 该例是按什么规则选中的 |
| `defects_in_design` | 该设计同类变体的总数（用于说明抽样比例） |
""")
    print("已生成", OUT_CSV, "与", OUT_MD)


if __name__ == "__main__":
    main()