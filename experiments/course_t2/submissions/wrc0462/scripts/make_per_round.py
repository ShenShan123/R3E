"""汇总逐轮记录：每个案例、每个实验臂、每一轮的编译/仿真结果与代码哈希。

输出 results_per_round.csv，作为"逐轮记录"的可读总表；逐轮的完整源码与
vcompile.txt / vsim.txt 仍在 artifacts/ 下。
"""

from __future__ import annotations

import csv
import hashlib
import os

ROOT = os.environ.get("MEIC_ROOT") or os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(ROOT, "artifacts")
OUT = os.path.join(ROOT, "results_per_round.csv")
ARMS = ("single_shot", "meic", "meic_evidence")


def rd(p: str) -> str:
    return open(p, encoding="utf-8", errors="ignore").read() if os.path.exists(p) else ""


def round_key(d: str):
    if d.startswith("design(") and d.endswith(")"):
        return int(d[7:-1])
    return 10**6


def main() -> None:
    rows = []
    for arm in ARMS:
        base = os.path.join(ART, arm)
        if not os.path.isdir(base):
            continue
        for tag in sorted(os.listdir(base)):
            cdir = os.path.join(base, tag)
            if not os.path.isdir(cdir):
                continue
            designs = sorted((d for d in os.listdir(cdir) if d.startswith("design")), key=round_key)
            for i, d in enumerate(designs):
                ddir = os.path.join(cdir, d)
                comp = rd(os.path.join(ddir, "vcompile.txt"))
                sim = rd(os.path.join(ddir, "vsim.txt"))
                srcs = [f for f in os.listdir(ddir) if f.endswith(".v") and "tb" not in f.lower()]
                h = ""
                if srcs:
                    h = hashlib.sha256(open(os.path.join(ddir, srcs[0]), "rb").read()).hexdigest()[:16]
                err = ""
                for line in (comp + sim).splitlines():
                    if "Error" in line and "Errors: 0" not in line:
                        err = line.strip()[:120]
                        break
                rows.append({
                    "arm": arm,
                    "case_id": tag.replace("__", "::", 1),
                    "round_idx": -1 if d == "design" else i,
                    "dir": d,
                    "compile_ok": int("Errors: 0" in comp),
                    "sim_ok": int("Your Design Passed" in sim),
                    "src_sha256_16": h,
                    "first_error": err,
                })
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print("写入", OUT, "行数", len(rows))
    import collections
    c = collections.Counter((r["arm"], r["compile_ok"], r["sim_ok"]) for r in rows)
    for k, v in sorted(c.items()):
        print(" ", k, v)


if __name__ == "__main__":
    main()