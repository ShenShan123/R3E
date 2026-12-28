"""数据有效性验证：缺陷版本 vs 参照版本。

新要求第 2 条：先运行缺陷版本与参考版本，确认编译检查或测试能区分二者。

作者仓库只提供带缺陷的变体与测试平台，不附带官方参考 RTL。因此本文把
"经本流程修复且通过编译与仿真的版本"作为**可执行参照**（reference），
重新独立编译、仿真一次，与缺陷版本对比：

    缺陷版失败 + 参照版通过  ->  该案例可区分（测试能发现缺陷）
    缺陷版也通过            ->  缺陷未被测试触发（案例无效，不能计入成功率）

同时这一步也满足第 5 条"对最终选择的补丁重新验证"。
"""

from __future__ import annotations

import csv
import os
import shutil
import subprocess
import sys

ROOT = os.environ.get("MEIC_ROOT") or os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(ROOT, "artifacts")
VERIFY_DIR = os.path.join(ROOT, "verify")
WAVE = os.path.join(ROOT, "Framework", "wave.do")
OUT_CSV = os.path.join(ROOT, "results_reference_check.csv")
ARMS = ("meic", "meic_evidence", "single_shot")


def read(path: str) -> str:
    if not os.path.exists(path):
        return ""
    return open(path, encoding="utf-8", errors="ignore").read()


def verdict(dirpath: str) -> tuple[bool, bool]:
    """(编译通过, 仿真通过)"""
    comp = read(os.path.join(dirpath, "vcompile.txt"))
    sim = read(os.path.join(dirpath, "vsim.txt"))
    return ("Errors: 0" in comp, "Your Design Passed" in sim)


def status_of(arm: str, case_id: str) -> str:
    f = os.path.join(ROOT, f"results_{arm}_r2.csv")
    for r in csv.DictReader(open(f, encoding="utf-8-sig")):
        if r.get("case_id") == case_id:
            return r["status"]
    return ""


def run_like_framework(work: str) -> None:
    """完全按 Framework/wave.do 的方式编译并仿真。"""
    shutil.copy2(WAVE, os.path.join(work, "wave.do"))
    subprocess.run(
        ["vsim", "-c", "-do", "wave.do", "-do", "quit"],
        cwd=work, timeout=600,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        shell=False,
    )


def main() -> None:
    cases = list(csv.DictReader(open(os.path.join(ROOT, "cases_48.csv"), encoding="utf-8-sig")))
    rows = []
    for n, c in enumerate(cases, 1):
        cid, tag = c["case_id"], c["case_id"].replace("::", "__")
        arm_dir = os.path.join(ART, "meic", tag)

        # 1) 缺陷版本：优先读首次修复前留下的 design(0)；
        #    若该案例一轮未改（design(0) 不存在），最终代码即原始代码
        buggy_dir = os.path.join(arm_dir, "design(0)")
        if not os.path.isdir(buggy_dir):
            buggy_dir = os.path.join(arm_dir, "design")
        buggy_c, buggy_s = verdict(buggy_dir)
        buggy = ("通过" if buggy_c else "失败") + "/" + ("通过" if buggy_s else "失败")

        # 2) 参照版本：优先取 MEIC 臂最终被接受的补丁，其次证据门禁臂，再次单次修复
        ref_src, ref_dir = "", ""
        for arm in ARMS:
            if status_of(arm, cid) != "PASS":
                continue
            cand = os.path.join(ART, arm, tag, "design")
            if os.path.isdir(cand):
                ref_src, ref_dir = arm, cand
                break

        if not ref_dir:
            rows.append([cid, c["design"], c["error_type"], buggy, "无参照版本", "无参照版本", "无法判断", ""])
            print(f"[{n:2d}/48] {tag:<52} 缺陷={buggy}  无参照版本", flush=True)
            continue

        # 3) 重新独立运行参照版本
        work = os.path.join(VERIFY_DIR, tag)
        if os.path.isdir(work):
            shutil.rmtree(work)
        os.makedirs(os.path.join(work, "design"))
        for f in os.listdir(ref_dir):
            if f.endswith(".v"):
                shutil.copy2(os.path.join(ref_dir, f), os.path.join(work, "design", f))
        try:
            run_like_framework(work)
            ref_c, ref_s = verdict(os.path.join(work, "design"))
        except Exception as e:  # noqa: BLE001
            ref_c = ref_s = False
            print("  运行异常:", e, flush=True)
        ref = ("通过" if ref_c else "失败") + "/" + ("通过" if ref_s else "失败")

        if buggy_s:
            judgement = "缺陷未被触发"
        elif ref_c and ref_s:
            judgement = "可区分"
        else:
            judgement = "参照未通过"
        rows.append([cid, c["design"], c["error_type"], buggy, ref, judgement, ref_src])
        print(f"[{n:2d}/48] {tag:<52} 缺陷={buggy} 参照={ref} -> {judgement}", flush=True)

    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["case_id", "design", "error_type", "缺陷版(编译/仿真)", "参照版(编译/仿真)", "判定", "参照来源"])
        w.writerows(rows)

    # 汇总
    total = len(rows)
    ok = sum(1 for r in rows if r[5] == "可区分")
    blind = sum(1 for r in rows if r[5] == "缺陷未被触发")
    noref = sum(1 for r in rows if r[5] == "无参照版本")
    bad = sum(1 for r in rows if r[5] == "参照未通过")
    func = [r for r in rows if r[2] == "func"]
    func_triggered = sum(1 for r in func if r[3].endswith("失败"))
    print(f"\n合计 {total} 例：可区分 {ok}，缺陷未被触发 {blind}，无参照版本 {noref}，参照未通过 {bad}")
    print(f"功能类 {len(func)} 例，其中测试能触发缺陷 {func_triggered} 例")


if __name__ == "__main__":
    main()