"""single_shot.py —— 单次修复基线（仓库原本没有，形式 B 必须自己补）。

与 MEIC 的唯一差别：只修一次、不评分、不回滚、不再迭代。
prompt 与 MEIC 第一轮完全一致，保证对比公平。

用法：
    python single_shot.py                    # 用 Framework/config.json 指定的案例
    python single_shot.py --fake             # 不调模型，只验证 ModelSim 链路
    python single_shot.py --config other.json

产出与 main.py 同 schema：Output/Stat_<时间>.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import time
from datetime import datetime

import Debug_Files as DF
import GPTs
from file import code_fetch, modelsim_done

ROOT = os.path.dirname(os.path.realpath(__file__))


def create_work_dir(work_path: str) -> None:
    if os.path.exists(work_path):
        import shutil
        shutil.rmtree(work_path)
    os.makedirs(os.path.join(work_path, "design"))


def simulate(work_path: str) -> float:
    """跑一次 ModelSim，返回耗时。等价于 main.py 的 Simulate()。"""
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


def passed(compile_txt: str | None, sim_txt: str | None) -> bool:
    """与 main.py 完全相同的通过判据。"""
    return bool(compile_txt and "Errors: 0" in compile_txt
                and sim_txt and "Your Design Passed" in sim_txt)


def run(json_data: dict, fake: bool) -> dict:
    design_name = json_data["Design_name"]
    work_path = os.path.join(ROOT, "workdir", design_name)
    create_work_dir(work_path)

    files = DF.DEBUG_FILES(json_data)
    design_dir = os.path.join(work_path, "design")
    files.Create_Design(design_dir)
    files.Create_Testbench(design_dir)

    t0 = time.time()
    sim_time = simulate(work_path)
    compile_txt = files.Get_Compile_Report(design_dir)
    sim_txt = files.Get_Simulation_Report(design_dir)

    debug_time = 0.0
    score_time = 0.0
    iterations = 0
    success = passed(compile_txt, sim_txt)

    if not success:
        iterations = 1
        spec = files.Get_Spec_Content()
        design = files.Get_Design_Content()
        if sim_txt is not None:
            question = (f"The Spec(design description) is\n\n{spec}\n\nThe Design Code is\n\n{design}\n\n"
                        f"The Simulation Report is\n\n{sim_txt}\n\nPlease fix the error according to the simulation report.")
        else:
            question = (f"The Spec(design description) is\n\n{spec}\n\nThe Design Code is\n\n{design}\n\n"
                        f"The Compile Report is\n\n{compile_txt}\n\nPlease fix the error according to the compile report.")

        if fake:
            fix = ""
            print("[fake] 跳过模型调用")
        else:
            debugs = GPTs.GPTS("SingleShot")
            fix, debug_time = debugs.ASK_GPTs(
                question + "\nOffer just corrected Verilog design code without testbench, no explanation. "
            )
        print("\n-SingleShot 修复输出:\n" + fix)

        fixed_code = code_fetch(fix)
        if fixed_code:
            files.Update_Design_Content(fixed_code)
            files.Create_Design(design_dir)
            sim_time += simulate(work_path)
            files.Create_Testbench(design_dir)
            compile_txt = files.Get_Compile_Report(design_dir)
            sim_txt = files.Get_Simulation_Report(design_dir)
            success = passed(compile_txt, sim_txt)
        else:
            print("[warn] 模型没有返回 ```verilog 代码块，本案例按失败记录")

    total = time.time() - t0
    row = {
        "Name": design_name,
        "Is_Success": bool(success),
        "Error_type": "func" if "func" in json_data["Design_File"] else "syc",
        "Iterations": iterations,
        "Total_time": round(total, 2),
        "Sim_time": round(sim_time, 2),
        "Debug_time": round(debug_time, 2),
        "Score_time": round(score_time, 2),
        "Trans_time": round(total - sim_time - debug_time - score_time, 2),
    }

    out_dir = os.path.join(os.path.dirname(ROOT), "Output")
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out = os.path.join(out_dir, f"Stat_{stamp}.csv")
    new_file = not os.path.exists(out)
    with open(out, "a", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        if new_file:
            w.writeheader()
        w.writerow(row)

    print("\n" + "=" * 50)
    print(f"单次修复结果: {'成功' if success else '失败'}  用时 {total:.1f}s")
    print(f"写入 {out}")
    print("=" * 50)
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(ROOT, "config.json"))
    ap.add_argument("--fake", action="store_true", help="不调模型，仅验证仿真链路")
    args = ap.parse_args()

    with open(args.config, encoding="utf-8-sig") as fh:
        data = json.load(fh)
    # 相对路径按仓库根目录解析，从任何目录启动都能跑
    p = data.get("Origin_design_path", "")
    if p and not os.path.isabs(p):
        data["Origin_design_path"] = os.path.normpath(
            os.path.join(os.path.dirname(ROOT), p)
        )
    run(data, args.fake)


if __name__ == "__main__":
    main()