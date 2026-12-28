"""MEIC 批量驱动：按冻结案例表逐个改写 config.json 并运行 main.py，汇总为 results.csv。

前置：仓库已 clone，Framework/api.ini 已写入自己的 API Key，ModelSim 的 vsim 在 PATH 上。

用法：
    # 1) 扫描 ErrorSet 生成冻结案例表（只生成一次，之后不许改）
    python run_batch.py --repo E:\\work\\reproduce-MEIC-ICCAD-24 --list-cases cases.csv

    # 2) 试跑 1 个案例
    python run_batch.py --repo ... --method meic --cases cases.csv --limit 1 --out results.csv

    # 3) 全量
    python run_batch.py --repo ... --method meic --cases cases.csv --out results.csv

输出 results.csv 一行 = 一个案例 × 一次运行，字段见 FIELDS。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

FIELDS = [
    "case_id", "design", "error_type", "method",
    "status",            # PASS / FAIL / RUN_ERROR / UNKNOWN
    "is_success",        # 仓库原始字段
    "iterations", "total_time", "sim_time", "debug_time", "score_time", "trans_time",
    "llm_calls",         # 需要自己在 GPT 客户端里埋点；-1 表示未采集
    "started_at", "duration_s", "stat_csv", "log_path", "note",
]


def discover_cases(repo: str) -> list[dict]:
    """扫描 ErrorSet/<design>/ 下的所有错误变体，产出一条案例清单。

    命名约定：<design>_<syn|func>_<error_kind>.v
    """
    root = os.path.join(repo, "ErrorSet")
    if not os.path.isdir(root):
        raise SystemExit(f"找不到 {root}，确认 --repo 指向仓库根目录")

    cases = []
    for design in sorted(os.listdir(root)):
        ddir = os.path.join(root, design)
        if not os.path.isdir(ddir):
            continue
        files = [f for f in os.listdir(ddir) if f.endswith(".v") and "tb" not in f.lower()]
        for f in sorted(files):
            m = re.match(r"^(?P<design>.+?)_(?P<etype>syn|func)_(?P<kind>.+)\.v$", f)
            etype = m.group("etype") if m else ("func" if "func" in f else "syn")
            cases.append({
                "case_id": f"{design}::{f[:-2]}",
                "design": design,
                "design_dir": f"ErrorSet\\{design}",
                "design_file": f,
                "spec_file": "design_description.txt",
                "testbench_file": "tb.v",
                "error_type": etype,
            })
    return cases


def write_cases(cases: list[dict], path: str) -> None:
    cols = ["case_id", "design", "design_dir", "design_file", "spec_file", "testbench_file", "error_type"]
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(cases)


def read_cases(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def write_config(framework: str, case: dict) -> None:
    cfg = {
        "Design_name": os.path.splitext(case["design_file"])[0],
        "Design_File": case["design_file"],
        "Spec_File": case["spec_file"],
        "Testbench_File": case["testbench_file"],
        "Work_Dir_name": "workdir",
        "Origin_design_path": case["design_dir"],
    }
    with open(os.path.join(framework, "config.json"), "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=4, ensure_ascii=False)


def newest_stat(repo: str, since: float) -> str | None:
    out_dir = os.path.join(repo, "Output")
    if not os.path.isdir(out_dir):
        return None
    cands = [os.path.join(out_dir, f) for f in os.listdir(out_dir)
             if f.startswith("Stat_") and f.endswith(".csv")]
    cands = [p for p in cands if os.path.getmtime(p) >= since]
    return max(cands, key=os.path.getmtime) if cands else None


def parse_stat(path: str) -> dict:
    """解析 main.py 产出的 Stat_*.csv（单行）。字段名以仓库为准，做容错。"""
    with open(path, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    # 仓库格式：表头 → 只有 Name 的行 → 完整数据行 → 空行。必须挑出有 Is_Success 的那行
    rows = [r for r in rows if (r.get("Is_Success") or "").strip() != ""]
    if not rows:
        return {}
    r = rows[-1]
    norm = {k.strip(): v for k, v in r.items() if k}

    def num(key):
        v = norm.get(key, "")
        try:
            return float(v)
        except (TypeError, ValueError):
            return ""

    ok = str(norm.get("Is_Success", "")).strip().lower() in ("true", "1", "yes")
    return {
        "is_success": int(ok),
        "iterations": num("Iterations"),
        "total_time": num("Total_time"),
        "sim_time": num("Sim_time"),
        "debug_time": num("Debug_time"),
        "score_time": num("Score_time"),
        "trans_time": num("Trans_time"),
    }


def run_one(repo: str, case: dict, method: str, python_exe: str,
            timeout_s: int, log_dir: str, artifacts: str = "", fake: bool = False) -> dict:
    framework = os.path.join(repo, "Framework")
    write_config(framework, case)
    os.makedirs(log_dir, exist_ok=True)
    tag = case["case_id"].replace("::", "__")
    log_path = os.path.join(log_dir, f"{method}__{tag}.log")

    started = time.time()
    note = ""
    entry = {"case_id": case["case_id"], "design": case["design"],
             "error_type": case["error_type"], "method": method,
             "status": "UNKNOWN", "is_success": 0, "iterations": "",
             "total_time": "", "sim_time": "", "debug_time": "", "score_time": "",
             "trans_time": "", "llm_calls": -1,
             "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             "duration_s": "", "stat_csv": "", "log_path": log_path, "note": ""}

    try:
        script = {"single_shot": "single_shot.py", "meic_evidence": "evidence_meic.py"}.get(method, "main.py")
        cmd = [python_exe, os.path.join(framework, script)]
        if fake:
            cmd.append("--fake")
        with open(log_path, "w", encoding="utf-8") as lf:
            proc = subprocess.run(cmd,
                                  cwd=repo, stdout=lf, stderr=subprocess.STDOUT,
                                  timeout=timeout_s)
        entry["duration_s"] = round(time.time() - started, 1)
        if proc.returncode != 0:
            entry["status"] = "RUN_ERROR"
            entry["note"] = f"exit code {proc.returncode}"
            return entry
    except subprocess.TimeoutExpired:
        entry["duration_s"] = round(time.time() - started, 1)
        entry["status"] = "UNKNOWN"
        entry["note"] = f"timeout {timeout_s}s（按题目要求，超时不计为通过）"
        return entry

    stat = newest_stat(repo, started - 5)
    if not stat:
        entry["status"] = "RUN_ERROR"
        entry["note"] = "未生成 Stat_*.csv"
        return entry

    # main.py 每次运行会 rmtree(workdir/<Design_name>)，
    # 同一案例跑第二个方法时会覆盖第一个方法的产物 —— 必须当场快照。
    if artifacts:
        design_name = case["design_file"][:-2]
        candidates = [os.path.join(repo, "workdir", design_name),
                      os.path.join(repo, "Framework", "workdir", design_name)]
        work = next((p for p in candidates if os.path.isdir(p)), None)
        if work:
            dest = os.path.join(artifacts, method, case["case_id"].replace("::", "__"))
            if os.path.isdir(dest):
                import shutil
                shutil.rmtree(dest)
            import shutil
            shutil.copytree(work, dest)
            entry["note"] = (entry["note"] + " ").strip() + f"artifacts={os.path.relpath(dest, repo)}"

    # 逐例快照统计文件：作者代码按分钟命名，同分钟的多个案例会互相覆盖，
    # 因此把本次生成的 Stat 复制到该案例目录下，保证 CSV→文件的归属唯一。
    import shutil as _sh
    snap_dir = os.path.join(artifacts, method, case["case_id"].replace("::", "__")) if artifacts else ""
    if snap_dir:
        os.makedirs(snap_dir, exist_ok=True)
        snap = os.path.join(snap_dir, "stat.csv")
        _sh.copy2(stat, snap)
        entry["stat_csv"] = os.path.relpath(snap, repo)
    else:
        entry["stat_csv"] = os.path.relpath(stat, repo)
    entry.update(parse_stat(stat))
    # 判决：只有仓库明确 Is_Success 才算通过；其余一律不计通过
    entry["status"] = "PASS" if entry["is_success"] == 1 else "FAIL"
    return entry


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--method", default="meic", help="meic / single_shot，仅用于标记结果列")
    ap.add_argument("--cases", default="cases.csv")
    ap.add_argument("--out", default="results.csv")
    ap.add_argument("--list-cases", dest="list_cases", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--logs", default="logs")
    ap.add_argument("--artifacts", default="artifacts", help="每次运行后快照 workdir 到该目录；置空则不快照")
    ap.add_argument("--fake", action="store_true", help="单次修复基线专用：不调模型，只验证仿真链路")
    args = ap.parse_args()

    if args.list_cases:
        cases = discover_cases(args.repo)
        write_cases(cases, args.list_cases)
        syn = sum(1 for c in cases if c["error_type"] == "syn")
        print(f"扫描到 {len(cases)} 个案例（syntax {syn} / functional {len(cases) - syn}）")
        print(f"已写入 {args.list_cases}；请人工挑出冻结子集后再跑")
        return

    cases = read_cases(args.cases)
    if args.limit:
        cases = cases[:args.limit]

    artifacts = args.artifacts
    if artifacts and not os.path.isabs(artifacts):
        artifacts = os.path.join(args.repo, artifacts)

    rows = []
    for i, case in enumerate(cases, 1):
        print(f"[{i}/{len(cases)}] {case['case_id']} ...", flush=True)
        row = run_one(args.repo, case, args.method, args.python, args.timeout, args.logs, artifacts, args.fake)
        print(f"    -> {row['status']}  iters={row['iterations']}  {row['duration_s']}s  {row['note']}")
        rows.append(row)

    need_header = (not os.path.exists(args.out)) or os.path.getsize(args.out) == 0
    with open(args.out, "a", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        if need_header:
            w.writeheader()
        w.writerows(rows)

    ok = sum(r["status"] == "PASS" for r in rows)
    print(f"\n完成 {len(rows)} 例，通过 {ok}，写入 {args.out}")
    print("提醒：MEIC 与单次修复的调用预算不同，必须在报告中分别列出，不能只给成功率。")


if __name__ == "__main__":
    main()