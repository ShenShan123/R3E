"""evidence_meic.py —— 消融实验：以「验证证据」替代「模型打分」作为接受判据。

动机：48 例统计显示功能类失败主要来自评分门禁（24 次判退回滚），
其中 traffic_light 案例 10 轮全部被拒、代码从未改变。本变体检验假设：
若接受与否由可观测的验证证据决定，而非同源模型的主观打分，能否减少这种损失。

接受规则（按优先级）：
  R1 编译由失败变为通过        → 接受（证据最强）
  R2 编译由通过变为失败        → 拒绝
  R3 两者都编译失败            → 比较编译错误条数，更少则接受
  R4 两者都编译通过            → 仿真通过则接受；否则用评分比较，
                                 但要求 score_new >= score_old（去掉原实现的 +4 容差）

其余流程（提示词、轮数上限 10、通过判据）与原作者 main.py 完全一致。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
from datetime import datetime

import Debug_Files as DF
import GPTs
import Normal_GPT
from file import code_fetch, modelsim_done, score_fetch

ROOT = os.path.dirname(os.path.realpath(__file__))
MAX_ITER = 10


def create_work_dir(work_path: str) -> None:
    if os.path.exists(work_path):
        import shutil
        shutil.rmtree(work_path)
    os.makedirs(os.path.join(work_path, "design"))


def simulate(work_path: str) -> float:
    start = time.time()
    cwd = os.getcwd()
    wave_src = os.path.join(ROOT, "wave.do")
    wave_dst = os.path.join(work_path, "wave.do")
    if not os.path.exists(wave_dst):
        import shutil
        shutil.copy(wave_src, wave_dst)
    os.chdir(work_path)
    os.system("vsim -c -do wave.do -do quit")
    os.chdir(cwd)
    modelsim_done(work_path)
    return time.time() - start


def state(files, design_dir):
    comp = files.Get_Compile_Report(design_dir) or ""
    sim = files.Get_Simulation_Report(design_dir) or ""
    ok_c = "Errors: 0" in comp
    ok_s = "Your Design Passed" in sim
    errs = comp.count("** Error")
    return ok_c, ok_s, errs, comp, sim


def run(cfg: dict) -> dict:
    name = cfg["Design_name"]
    work = os.path.join(ROOT, "workdir", name)
    create_work_dir(work)
    files = DF.DEBUG_FILES(cfg)
    ddir = os.path.join(work, "design")
    files.Create_Design(ddir)
    files.Create_Testbench(ddir)

    t0 = time.time()
    sim_time = simulate(work)
    ok_c, ok_s, errs, comp, sim = state(files, ddir)

    decisions = []
    debug_time = score_time = 0.0
    iters = 0
    success = ok_c and ok_s

    if not success:
        debugs = GPTs.GPTS("EvidenceGPT")
        judge = Normal_GPT.GPT("EvidenceJudge")
    best_code = files.Get_Design_Content()

    for i in range(MAX_ITER):
        if success:
            break
        iters = i + 1
        spec, design = files.Get_Spec_Content(), files.Get_Design_Content()
        if sim is not None and sim.strip():
            q = (f"The Spec(design description) is\n\n{spec}\n\nThe Design Code is\n\n{design}\n\n"
                 f"The Simulation Report is\n\n{sim}\n\nPlease fix the error according to the simulation report.")
        else:
            q = (f"The Spec(design description) is\n\n{spec}\n\nThe Design Code is\n\n{design}\n\n"
                 f"The Compile Report is\n\n{comp}\n\nPlease fix the error according to the compile report.")

        fix, dt = "", 0.0
        for attempt in range(3):
            try:
                fix, dt = debugs.ASK_GPTs(q + "\nOffer just corrected Verilog design code without testbench, no explanation. ")
                debug_time += dt
                break
            except Exception as e:
                print(f"[retry {attempt+1}/3] {type(e).__name__}: {e}")
                time.sleep(2)
        code = code_fetch(fix)
        if not code:
            decisions.append({"round": i + 1, "decision": "skip", "reason": "no code extracted"})
            print(f"[round {i+1}] 未提取到代码块，跳过")
            continue

        prev = (ok_c, ok_s, errs, best_code)
        # 逐轮留证：与作者 main.py 一致的 design(i) 目录，保证每次尝试都可复核
        import shutil as _sh
        round_dir = os.path.join(work, f"design({i})")
        if os.path.isdir(round_dir):
            _sh.rmtree(round_dir)
        _sh.copytree(ddir, round_dir)
        files.Update_Design_Content(code)
        files.Create_Design(ddir)
        sim_time += simulate(work)
        ok_c2, ok_s2, errs2, comp2, sim2 = state(files, ddir)

        accept, reason = False, ""
        if ok_c2 and not ok_c:
            accept, reason = True, "R1 编译由失败转为通过"
        elif ok_c and not ok_c2:
            accept, reason = False, "R2 编译由通过转为失败"
        elif not ok_c and not ok_c2:
            if errs2 < errs:
                accept, reason = True, f"R3 编译错误减少（{errs} → {errs2}）"
            else:
                accept, reason = False, f"R3 编译错误未减少（{errs} → {errs2}）"
        else:
            if ok_s2:
                accept, reason = True, "R4 仿真通过"
            else:
                try:
                    text, st = judge.Get_Code_Score(spec, prev[3], code)
                    score_time += st
                    nums = score_fetch(text)
                    if len(nums) >= 2 and nums[1] >= nums[0]:
                        accept, reason = True, f"R4 评分不低于原版（{nums[0]} → {nums[1]}）"
                    else:
                        accept, reason = False, f"R4 评分下降（{nums[:2]}）"
                except Exception as e:
                    accept, reason = False, f"R4 评分失败：{type(e).__name__}"

        decisions.append({"round": i + 1, "decision": "accept" if accept else "reject",
                          "reason": reason, "compiles": ok_c2, "sim_passed": ok_s2})
        print(f"[round {i+1}] {'接受' if accept else '拒绝'}：{reason}")

        if accept:
            ok_c, ok_s, errs, comp, sim = ok_c2, ok_s2, errs2, comp2, sim2
            best_code = code
            success = ok_c and ok_s
        else:
            files.Update_Design_Content(prev[3])
            files.Create_Design(ddir)
            ok_c, ok_s, errs = prev[0], prev[1], prev[2]

    total = time.time() - t0
    row = {
        "Name": name,
        "Is_Success": bool(success),
        "Error_type": "func" if "func" in cfg["Design_File"] else "syc",
        "Iterations": iters,
        "Total_time": round(total, 2),
        "Sim_time": round(sim_time, 2),
        "Debug_time": round(debug_time, 2),
        "Score_time": round(score_time, 2),
        "Trans_time": round(total - sim_time - debug_time - score_time, 2),
    }

    os.makedirs(os.path.join(ROOT, "EvidenceJson"), exist_ok=True)
    with open(os.path.join(ROOT, "EvidenceJson", f"{name}.json"), "w", encoding="utf-8") as fh:
        json.dump({"case": name, "success": success, "decisions": decisions}, fh, ensure_ascii=False, indent=2)

    out_dir = os.path.join(os.path.dirname(ROOT), "Output")
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out = os.path.join(out_dir, f"Stat_{stamp}.csv")
    new = not os.path.exists(out)
    with open(out, "a", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)

    print("=" * 50)
    print(f"证据门禁结果：{'成功' if success else '失败'}  轮数 {iters}  用时 {total:.1f}s")
    print("=" * 50)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(ROOT, "config.json"))
    args = ap.parse_args()
    with open(args.config, encoding="utf-8-sig") as fh:
        cfg = json.load(fh)
    p = cfg.get("Origin_design_path", "")
    if p and not os.path.isabs(p):
        cfg["Origin_design_path"] = os.path.normpath(os.path.join(os.path.dirname(ROOT), p))
    run(cfg)


if __name__ == "__main__":
    main()