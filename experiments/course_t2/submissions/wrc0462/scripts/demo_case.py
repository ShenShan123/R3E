"""演示/验收用：一条命令跑一个案例，并打印修复前后对比。

用法：
    python demo_case.py --case radix2_div_syn_declared_car
    python demo_case.py --case adder_8bit_func_logical_error --arm meic_evidence
"""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.realpath(__file__))
FRAMEWORK = os.path.join(ROOT, "Framework")
ART = os.path.join(ROOT, "artifacts")


def find_case(name: str) -> dict:
    path = os.path.join(ROOT, "cases_48.csv")
    for row in csv.DictReader(open(path, encoding="utf-8-sig")):
        if row["case_id"].endswith(name) or row["case_id"] == name:
            return row
    raise SystemExit(f"cases_48.csv 里找不到 {name}")


def write_config(row: dict) -> None:
    cfg = {
        "Design_name": os.path.splitext(row["design_file"])[0],
        "Design_File": row["design_file"],
        "Spec_File": row["spec_file"],
        "Testbench_File": row["testbench_file"],
        "Work_Dir_name": "workdir",
        "Origin_design_path": row["design_dir"],
    }
    with open(os.path.join(FRAMEWORK, "config.json"), "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=4, ensure_ascii=False)


def read(p: str) -> str:
    return open(p, encoding="utf-8", errors="ignore").read() if os.path.exists(p) else ""


def _round_key(d: str):
    """design(0), design(1) ... 升序；最后的 design 排在最末。"""
    if d.startswith("design(") and d.endswith(")"):
        return (0, int(d[7:-1]))
    return (1, 0)


def show_rounds(case_dir: str) -> None:
    if not os.path.isdir(case_dir):
        print("\n[警告] 没有找到产物目录，可能运行失败")
        return
    rounds = sorted((d for d in os.listdir(case_dir) if d.startswith("design")), key=_round_key)
    print("\n" + "=" * 68)
    print("逐轮结果")
    print("=" * 68)
    print(f"{'轮次':<10}{'编译':<8}{'仿真':<8}关键信息")
    for r in rounds:
        comp = read(os.path.join(case_dir, r, "vcompile.txt"))
        sim = read(os.path.join(case_dir, r, "vsim.txt"))
        ok_c = "Errors: 0" in comp
        ok_s = "Your Design Passed" in sim
        msg = ""
        for line in (comp + sim).splitlines():
            if "Error" in line and "Errors: 0" not in line:
                msg = line.strip()[:70]
                break
        if not msg and ok_s:
            msg = "Your Design Passed"
        print(f"{r:<10}{'通过' if ok_c else '失败':<8}{'通过' if ok_s else '失败':<8}{msg}")


def show_diff(case_dir: str) -> None:
    rounds = sorted((d for d in os.listdir(case_dir) if d.startswith("design")), key=_round_key)
    if not rounds:
        return
    files = [f for f in os.listdir(os.path.join(case_dir, "design"))
             if f.endswith(".v") and "tb" not in f.lower()]
    if not files:
        return
    name = files[0]
    baseline = "design(0)" if "design(0)" in rounds else rounds[0]
    before = read(os.path.join(case_dir, baseline, name)).splitlines()
    after = read(os.path.join(case_dir, "design", name)).splitlines()
    diff = list(difflib.unified_diff(before, after, fromfile="原始代码", tofile="最终代码", lineterm="", n=2))
    print("\n" + "=" * 68)
    print("修复前后代码差异")
    print("=" * 68)
    if len(diff) <= 2:
        print("（代码未改变——本案例没有产生被接受的修改）")
    else:
        for line in diff[:60]:
            print(line)
        if len(diff) > 60:
            print(f"... 省略 {len(diff) - 60} 行")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True, help="案例名或完整 case_id")
    ap.add_argument("--arm", default="meic", choices=["meic", "meic_evidence", "single_shot"])
    ap.add_argument("--python", default=sys.executable)
    args = ap.parse_args()

    row = find_case(args.case)
    print(f"案例：{row['case_id']}", flush=True)
    print(f"错误类型：{'编译错误' if row['error_type'] == 'syn' else '功能错误'}", flush=True)
    print(f"方法：{args.arm}", flush=True)
    write_config(row)

    script = {"meic": "main.py", "meic_evidence": "evidence_meic.py",
              "single_shot": "single_shot.py"}[args.arm]
    print(f"\n运行：python Framework/{script}\n" + "-" * 68, flush=True)
    subprocess.run([args.python, os.path.join(FRAMEWORK, script)], cwd=ROOT)

    case_dir = os.path.join(ART, args.arm, row["case_id"].replace("::", "__"))
    show_rounds(case_dir)
    show_diff(case_dir)

    verdict = ("成功" if os.path.isdir(os.path.join(case_dir, "Success Output"))
               else "失败" if os.path.isdir(os.path.join(case_dir, "Fail Output")) else "未归档")
    print("\n" + "=" * 68)
    print(f"最终判定：{verdict}")
    print(f"产物目录：{os.path.relpath(case_dir, ROOT)}")
    print(f"运行日志：logs/{args.arm}__{row['case_id'].replace('::', '__')}.log")
    print("=" * 68)


if __name__ == "__main__":
    main()
