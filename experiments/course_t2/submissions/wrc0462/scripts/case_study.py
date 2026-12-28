"""从 artifacts 抽取案例分析素材：每一轮的编译/仿真结果与错误摘要。"""

from __future__ import annotations

import argparse
import os
import re
import glob


def err_lines(path: str, limit: int = 3):
    if not os.path.exists(path):
        return []
    txt = open(path, encoding="utf-8", errors="ignore").read()
    lines = [ln.strip() for ln in txt.splitlines()
             if re.search(r"(Error|error|but the result is|not declared|undefined)", ln)]
    return lines[:limit]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifacts", default="artifacts")
    ap.add_argument("--case", required=True, help="case_id，如 radix2_div::radix2_div_syn_declared_car")
    ap.add_argument("--method", default="meic")
    args = ap.parse_args()

    tag = args.case.replace("::", "__")
    base = os.path.join(args.artifacts, args.method, tag)
    if not os.path.isdir(base):
        raise SystemExit(f"找不到 {base}")

    print(f"# 案例分析素材：{args.case}（{args.method}）\n")
    rounds = sorted([d for d in os.listdir(base) if d.startswith("design")])
    for r in rounds:
        d = os.path.join(base, r)
        comp = os.path.join(d, "vcompile.txt")
        sim = os.path.join(d, "vsim.txt")
        compile_ok = False
        if os.path.exists(comp):
            compile_ok = "Errors: 0" in open(comp, encoding="utf-8", errors="ignore").read()
        sim_ok = False
        if os.path.exists(sim):
            sim_ok = "Your Design Passed" in open(sim, encoding="utf-8", errors="ignore").read()
        print(f"## {r}")
        print(f"- 编译: {'通过' if compile_ok else '失败'}")
        print(f"- 仿真: {'通过' if sim_ok else ('失败' if os.path.exists(sim) else '未执行')}")
        for ln in err_lines(comp):
            print(f"  - 编译报错: {ln[:160]}")
        for ln in err_lines(sim):
            print(f"  - 仿真反馈: {ln[:160]}")
        print()

    if os.path.isdir(os.path.join(base, "Success Output")):
        print("最终结果：**成功**")
    elif os.path.isdir(os.path.join(base, "Fail Output")):
        txt = glob.glob(os.path.join(base, "Fail Output", "*.txt"))
        print("最终结果：**失败**" + (f"（{open(txt[0], encoding='utf-8').read()}）" if txt else ""))
    else:
        print("最终结果：未归档（可能被后续运行覆盖）")


if __name__ == "__main__":
    main()