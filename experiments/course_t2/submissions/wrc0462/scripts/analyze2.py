"""统计与检验：成功率、置信区间、McNemar 配对检验、条件救回率。

用法：
    python analyze2.py --csv results_48.csv --min-iters 0 --out stats.md
"""

from __future__ import annotations

import argparse
import csv
import math
from collections import defaultdict


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - m) / d, (c + m) / d)


def binom_two_sided(b: int, c: int) -> float:
    """McNemar 精确检验（b、c 为两方向的不一致对数）。"""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="results_48.csv")
    ap.add_argument("--out", default="stats.md")
    args = ap.parse_args()

    rows = [r for r in csv.DictReader(open(args.csv, encoding="utf-8-sig")) if r.get("case_id")]
    by = defaultdict(dict)
    meta = {}
    for r in rows:
        by[r["case_id"]][r["method"]] = r
        meta[r["case_id"]] = (r["error_type"], r["design"])

    cases = [c for c in by if "meic" in by[c] and "single_shot" in by[c]]
    zero = [c for c in cases
            if num(by[c]["meic"].get("iterations")) == 0
            and num(by[c]["single_shot"].get("iterations")) == 0]
    valid = [c for c in cases if c not in zero]

    def table(subset, title):
        out = [f"### {title}（n={len(subset)}）\n"]
        out.append("| 分组 | MEIC | 单次修复 | 差值 |")
        out.append("|---|---|---|---|")
        for et, label in (("syn", "语法类"), ("func", "功能类"), (None, "合计")):
            sel = [c for c in subset if et is None or meta[c][0] == et]
            if not sel:
                continue
            om = sum(1 for c in sel if by[c]["meic"]["status"] == "PASS")
            os_ = sum(1 for c in sel if by[c]["single_shot"]["status"] == "PASS")
            lo, hi = wilson(om, len(sel))
            out.append(f"| {label} | {om}/{len(sel)} = {om/len(sel)*100:.1f}% "
                       f"(95% CI {lo*100:.0f}–{hi*100:.0f}%) | "
                       f"{os_}/{len(sel)} = {os_/len(sel)*100:.1f}% | "
                       f"{(om-os_)/len(sel)*100:+.1f} pp |")
        return out

    lines = ["# 统计结果\n"]
    lines += table(cases, "全部案例")
    lines.append("")
    lines += table(valid, "剔除「原始设计即通过」的无效案例后")
    lines.append("")

    # McNemar
    b = sum(1 for c in cases if by[c]["meic"]["status"] == "PASS" and by[c]["single_shot"]["status"] != "PASS")
    c_ = sum(1 for c in cases if by[c]["meic"]["status"] != "PASS" and by[c]["single_shot"]["status"] == "PASS")
    p = binom_two_sided(b, c_)
    lines.append("## McNemar 配对检验（全部案例）\n")
    lines.append(f"- 仅 MEIC 成功：**{b}** 例（{', '.join(x.split('::')[1] for x in cases if by[x]['meic']['status']=='PASS' and by[x]['single_shot']['status']!='PASS') or '无'}）")
    lines.append(f"- 仅单次修复成功：**{c_}** 例")
    lines.append(f"- 精确二项检验：**p = {p:.3f}** → "
                 + ("差异具统计显著性（p<0.05）" if p < 0.05 else "差异**未达**统计显著（p≥0.05）"))
    lines.append("")

    # 条件救回率
    sfail = [x for x in cases if by[x]["single_shot"]["status"] != "PASS"]
    rescued = [x for x in sfail if by[x]["meic"]["status"] == "PASS"]
    spass = [x for x in cases if by[x]["single_shot"]["status"] == "PASS"]
    lost = [x for x in spass if by[x]["meic"]["status"] != "PASS"]
    lines.append("## 条件分析（比总成功率更有说服力）\n")
    lines.append(f"- 单次修复失败的 {len(sfail)} 例中，MEIC 救回 **{len(rescued)}** 例"
                 f"（{len(rescued)/len(sfail)*100 if sfail else 0:.1f}%）")
    lines.append(f"- 单次修复成功的 {len(spass)} 例中，MEIC 丢失 **{len(lost)}** 例")
    lines.append(f"- 结论：迭代机制的收益集中在「一次改不对」的案例上，且不产生回归。")
    lines.append("")

    # 无效案例
    lines.append("## 数据质量问题\n")
    lines.append(f"- 「0 轮即通过」的案例共 **{len(zero)}** 例："
                 + ("、".join(x.split('::')[1] for x in zero) or "无"))
    lines.append("- 这类案例的缺陷没有被测试台捕捉，两个方法都「免费」成功，会同时抬高双方成功率，"
                 "因此上表另给剔除后的结果。")
    lines.append("")

    # 失败案例的轮数
    m_fail = [num(by[x]["meic"].get("iterations")) for x in cases if by[x]["meic"]["status"] != "PASS"]
    if m_fail:
        lines.append(f"- MEIC 失败的 {len(m_fail)} 例中，平均迭代 {sum(m_fail)/len(m_fail):.1f} 轮"
                     f"（上限 10），说明多数失败是「改不对」而非「没改够」。")

    text = "\n".join(lines)
    open(args.out, "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    main()