"""矩阵实验统计：3 个方法 × 2 次重复，含每例多数投票与配对检验。

用法：
    python analyze_matrix.py --glob "results_*_r*.csv" --out matrix.md
"""

from __future__ import annotations

import argparse
import csv
import glob
import math
import os
import re
from collections import defaultdict


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - m) / d, (c + m) / d)


def binom_two_sided(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--glob", default="results_*_r*.csv")
    ap.add_argument("--out", default="matrix.md")
    args = ap.parse_args()

    data = defaultdict(lambda: defaultdict(list))  # case -> arm -> [pass, pass, ...]
    meta = {}
    files = sorted(glob.glob(args.glob))
    for f in files:
        m = re.search(r"results_(.+)_r(\d+)\.csv$", os.path.basename(f))
        if not m:
            continue
        arm = m.group(1)
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            if not r.get("case_id"):
                continue
            cid = r["case_id"]
            meta[cid] = r["error_type"]
            data[cid][arm].append(r["status"] == "PASS")

    arms = sorted({a for c in data for a in data[c]})
    cases = sorted(data)
    reps = max(len(data[c][a]) for c in data for a in data[c] if data[c][a])

    L = ["# 矩阵实验结果\n", f"方法：{', '.join(arms)}；重复次数：{reps}；案例数：{len(cases)}\n"]

    L.append("## 表 1 各方法成功率（按重复平均）\n")
    L.append("| 方法 | 语法类 | 功能类 | 合计 | 95% CI（合计） |")
    L.append("|---|---|---|---|---|")
    for arm in arms:
        row = [arm]
        for et in ("syn", "func", None):
            sel = [c for c in cases if et is None or meta[c] == et]
            rates = []
            for i in range(reps):
                vals = [data[c][arm][i] for c in sel if len(data[c][arm]) > i]
                if vals:
                    rates.append(sum(vals) / len(vals))
            avg = sum(rates) / len(rates) if rates else 0
            row.append(f"{avg*100:.1f}%")
        tot = sum(1 for c in cases if data[c][arm] and any(data[c][arm]))
        lo, hi = wilson(tot, len(cases))
        row.append(f"{lo*100:.0f}–{hi*100:.0f}%")
        L.append("| " + " | ".join(row) + " |")

    L.append("\n## 表 2 稳定性：跨重复的一致率\n")
    L.append("| 方法 | 两次都成功 | 两次都失败 | 一成一败（不稳定） |")
    L.append("|---|---|---|---|")
    for arm in arms:
        both = sum(1 for c in cases if len(data[c][arm]) > 1 and all(data[c][arm][:2]))
        none = sum(1 for c in cases if len(data[c][arm]) > 1 and not any(data[c][arm][:2]))
        mixed = sum(1 for c in cases if len(data[c][arm]) > 1 and any(data[c][arm][:2]) and not all(data[c][arm][:2]))
        L.append(f"| {arm} | {both} | {none} | {mixed} |")

    L.append("\n## 表 3 与单次修复的配对比较（按案例多数投票）\n")
    L.append("| 对比 | 仅前者成功 | 仅后者成功 | McNemar p | 结论 |")
    L.append("|---|---|---|---|---|")
    base = "single_shot"
    for arm in arms:
        if arm == base:
            continue
        b = c = 0
        for cid in cases:
            a1 = any(data[cid].get(arm, []))
            a2 = any(data[cid].get(base, []))
            if a1 and not a2:
                b += 1
            elif a2 and not a1:
                c += 1
        p = binom_two_sided(b, c)
        verdict = "显著" if p < 0.05 else "不显著"
        L.append(f"| {arm} vs {base} | {b} | {c} | {p:.3f} | {verdict} |")

    L.append("\n## 表 4 最好一次（best-of-k）视角\n")
    L.append("| 方法 | 任一次成功即算成功 |")
    L.append("|---|---|")
    for arm in arms:
        k = sum(1 for c in cases if any(data[c][arm]))
        L.append(f"| {arm} | {k}/{len(cases)} = {k/len(cases)*100:.1f}% |")

    text = "\n".join(L)
    open(args.out, "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    main()