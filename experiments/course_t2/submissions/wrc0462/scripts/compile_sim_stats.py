"""从 artifacts 统计每种方法的编译结果 / 功能测试结果（最终产物）。"""

from __future__ import annotations

import csv
import os
import collections

ROOT = os.environ.get("MEIC_ROOT") or os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(ROOT, "artifacts")
CSV = os.path.join(ROOT, "results_48.csv")


def read(p):
    if not os.path.exists(p):
        return None
    return open(p, encoding="utf-8", errors="ignore").read()


def state(case_dir):
    """返回 (编译是否通过, 仿真是否通过, 是否有成功归档)。"""
    comp = read(os.path.join(case_dir, "design", "vcompile.txt"))
    sim = read(os.path.join(case_dir, "design", "vsim.txt"))
    ok_c = comp is not None and "Errors: 0" in comp
    ok_s = sim is not None and "Your Design Passed" in sim
    return ok_c, ok_s


rows = [r for r in csv.DictReader(open(CSV, encoding="utf-8-sig")) if r.get("case_id")]
counter = collections.defaultdict(lambda: collections.Counter())
detail = collections.defaultdict(list)

for r in rows:
    tag = r["case_id"].replace("::", "__")
    d = os.path.join(ART, r["method"], tag)
    if not os.path.isdir(d):
        counter[r["method"]]["无产物"] += 1
        continue
    ok_c, ok_s = state(d)
    if ok_s:
        key = "编译通过+仿真通过"
    elif ok_c:
        key = "编译通过+仿真失败"
    else:
        key = "编译失败"
    counter[r["method"]][key] += 1
    if r["method"] == "meic" and key != "编译通过+仿真通过":
        detail[key].append(r["case_id"].split("::")[1])

print("| 方法 | 编译通过+仿真通过 | 编译通过+仿真失败 | 编译失败 |")
print("|---|---|---|---|")
for m in ("meic", "single_shot"):
    c = counter[m]
    print(f"| {m} | {c['编译通过+仿真通过']} | {c['编译通过+仿真失败']} | {c['编译失败']} |")

print("\nMEIC 非成功案例分类：")
for k, v in detail.items():
    print(f"  {k}: {len(v)} 例 -> {', '.join(v)}")