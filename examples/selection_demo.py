"""候选选择模块的最小样例。

不调用任何模型、不访问文件系统，只用一串构造好的候选证据演示
VerifiedBestSelector 与 LastCandidateSelector 的差别。

运行（在仓库根目录）：

    PYTHONPATH=. python examples/selection_demo.py

依赖：仅标准库 + 本仓库的 r3e.knowledge（后者会间接 import r3e.protocol.hashing）。
Windows 上 r3e.protocol.ledger 依赖 POSIX 的 fcntl，需提供最小 shim 或改用 WSL/Linux；
本样例本身不涉及 ledger。
"""

from __future__ import annotations

from r3e.knowledge import CandidateEvidence, LastCandidateSelector, VerifiedBestSelector, replay


def scenario() -> list[CandidateEvidence]:
    """一段典型的失败序列：先修好，又被未验证的候选顶替。"""
    return [
        # 第 0 轮：编译不过
        CandidateEvidence(candidate_id="c1", round_index=0, patch_hash="h1",
                          compile_ok=False, sim_passed=False, has_log=True),
        # 第 1 轮：编译通过 + 仿真通过 —— 真正的好候选
        CandidateEvidence(candidate_id="c2", round_index=1, patch_hash="h2",
                          compile_ok=True, sim_passed=True, has_log=True),
        # 第 2 轮：模型又改了一版，编译通过但仿真失败
        CandidateEvidence(candidate_id="c3", round_index=2, patch_hash="h3",
                          compile_ok=True, sim_passed=False, has_log=True),
        # 第 3 轮：声称通过，但日志缺失 —— 不可验证
        CandidateEvidence(candidate_id="c4", round_index=3, patch_hash="h4",
                          compile_ok=True, sim_passed=True, has_log=False),
    ]


def main() -> None:
    attempts = scenario()

    print("候选序列：")
    for a in attempts:
        print(f"  {a.candidate_id}  第 {a.round_index} 轮  状态={a.status:<12} 可验证通过={a.verified_pass}")

    best = replay(VerifiedBestSelector(), attempts)
    last = replay(LastCandidateSelector(), attempts)

    print("\nVerifiedBestSelector 的逐轮决策：")
    for d in best["decisions"]:
        print(f"  {d['candidate_id']} -> {d['action']:<9} 原因={d['reason']}")

    print("\nLastCandidateSelector 的逐轮决策：")
    for d in last["decisions"]:
        print(f"  {d['candidate_id']} -> {d['action']:<9} 原因={d['reason']}")

    print("\n最终选择：")
    print(f"  证据分级策略 -> {best['final']['candidate_id']}")
    print(f"  保留最后修改 -> {last['final']['candidate_id']}")
    print("\n对照结论：第 1 轮已经验证通过，第 2、3 轮都不是可信候选；"
          "证据分级策略保留了已验证的 c2，而保留最后修改会停在 c4。")


if __name__ == "__main__":
    main()