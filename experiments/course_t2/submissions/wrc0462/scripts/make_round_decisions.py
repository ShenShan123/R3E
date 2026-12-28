"""从运行日志中提取逐轮评分与接受/回退决策（MEIC 臂）。

每轮模型修复后，main.py 会打印
    original code: <score>
    modified code: <score>
    -System: Move on            （修改分 + 4 >= 原始分，接受）
    -System: Please fix the code（拒绝并回滚）

输出 results_per_round_decisions.csv。
"""

from __future__ import annotations

import csv
import glob
import os
import re

ROOT = os.environ.get("MEIC_ROOT") or os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "results_per_round_decisions.csv")

pat_orig = re.compile(r"original code:\s*(\d+)")
pat_mod = re.compile(r"modified code:\s*(\d+)")
pat_move = "Move on"
pat_reject = "Please fix the code"


def parse(path: str):
    rows = []
    orig = mod = None
    round_idx = -1
    for line in open(path, encoding="utf-8", errors="ignore"):
        m = pat_orig.search(line)
        if m:
            orig = int(m.group(1))
            continue
        m = pat_mod.search(line)
        if m:
            mod = int(m.group(1))
            continue
        if pat_move in line or pat_reject in line:
            if orig is None or mod is None:
                continue
            round_idx += 1
            accept = pat_move in line
            rows.append({
                "case_id": os.path.basename(path).replace("meic__", "").replace(".log", "").replace("__", "::", 1),
                "round": round_idx,
                "score_original": orig,
                "score_modified": mod,
                "threshold_ok": int(mod + 4 >= orig),
                "decision": "accept" if accept else "reject_rollback",
            })
            orig = mod = None
    return rows


def main() -> None:
    allrows = []
    for f in sorted(glob.glob(os.path.join(ROOT, "logs", "meic__*.log"))):
        allrows += parse(f)
    if not allrows:
        raise SystemExit("未找到可解析的 meic 日志")
    with open(OUT, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(allrows[0].keys()))
        w.writeheader()
        w.writerows(allrows)
    import collections
    c = collections.Counter(r["decision"] for r in allrows)
    print(f"写入 {OUT}: {len(allrows)} 条决策 {dict(c)}")


if __name__ == "__main__":
    main()