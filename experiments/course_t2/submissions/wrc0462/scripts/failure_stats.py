"""失败原因分布：从运行日志与证据门禁决策中统计每次尝试的去向。"""

from __future__ import annotations

import glob
import json
import os
from collections import Counter

ROOT = r"E:\work\reproduce-MEIC-ICCAD-24"

print("=== MEIC 迭代臂：每轮尝试的去向（来自 logs/meic__*.log）===")
c = Counter()
for f in glob.glob(os.path.join(ROOT, "logs", "meic__*.log")):
    t = open(f, encoding="utf-8", errors="ignore").read()
    c["评分接受并重仿真"] += t.count("Move on")
    c["评分判退并回滚"] += t.count("Please fix the code")
    c["代码过短判敷衍"] += t.count("too short")
    c["未提取到代码块"] += t.count("No code generated")
    c["LLM 调用失败跳过"] += t.count("LLM 调用失败")
for k, v in c.items():
    print(f"  {k:16s} {v}")

print("\n=== 证据门禁臂：决策分布（来自 Framework/EvidenceJson）===")
d = Counter()
reasons = Counter()
for f in glob.glob(os.path.join(ROOT, "Framework", "EvidenceJson", "*.json")):
    try:
        j = json.load(open(f, encoding="utf-8"))
    except Exception:
        continue
    for dec in j.get("decisions", []):
        d[dec.get("decision", "?")] += 1
        reasons[dec.get("reason", "")[:14]] += 1
for k, v in d.items():
    print(f"  {k:12s} {v}")
print("  规则分布:")
for k, v in reasons.most_common():
    print(f"    {k:16s} {v}")

print("\n=== 失败案例的类型分布（最后一次重复）===")
import csv
for arm in ("single_shot", "meic", "meic_evidence"):
    files = sorted(glob.glob(os.path.join(ROOT, f"results_{arm}_r*.csv")))
    if not files:
        continue
    rows = [r for r in csv.DictReader(open(files[-1], encoding="utf-8-sig")) if r.get("case_id")]
    fail = [r for r in rows if r["status"] != "PASS"]
    syn = sum(1 for r in fail if r["error_type"] == "syn")
    print(f"  {arm:14s} 失败 {len(fail):2d} 例：编译类 {syn}，功能类 {len(fail)-syn}")