"""最小样例：在公开集第一组（adder_8bit）上运行 choose。

在课程仓库内运行时使用官方 replay 与 fixtures；若单独放在 PR提交包目录运行
（缺少 replay.py / fixtures），则使用内置的同结构最小样例。
"""

import json
from pathlib import Path

from my_method import choose

ROOT = Path(__file__).resolve().parent


def run_official():
    import replay

    document = json.loads((ROOT / "fixtures" / "records.json").read_text())
    group = document["groups"][0]
    row = replay.evaluate(group, choose)
    return {
        "group_id": row["group_id"],
        "decision": row["decision"],
        "accepted": row["accepted"],
        "false_accept": row["false_accept"],
        "lost_pass": row["lost_pass"],
        "verification_requests": row["verification_requests"],
        "verification_order": row["verification_order"],
    }


def run_embedded():
    sha_t = "t" * 64
    sha_c = "c" * 64
    requests = [
        {"candidate_id": "syntax", "rtl_sha256": "a" * 64, "tests_sha256": sha_t, "config_sha256": sha_c},
        {"candidate_id": "reference", "rtl_sha256": "b" * 64, "tests_sha256": sha_t, "config_sha256": sha_c},
        {"candidate_id": "logical", "rtl_sha256": "d" * 64, "tests_sha256": sha_t, "config_sha256": sha_c},
        {"candidate_id": "repeat_logical", "rtl_sha256": "d" * 64, "tests_sha256": sha_t, "config_sha256": sha_c},
    ]
    statuses = {
        "syntax": "compile_fail",
        "reference": "pass",
        "logical": "functional_fail",
        "repeat_logical": "functional_fail",
    }
    calls = []

    def verify(candidate_id):
        calls.append(candidate_id)
        return statuses[candidate_id]

    required = {"tests_sha256": sha_t, "config_sha256": sha_c}
    decision = choose(requests, required, verify)
    accepted = decision["status"] == "pass" and decision["candidate_id"] == "reference"
    return {
        "group_id": "adder_8bit",
        "decision": decision,
        "accepted": accepted,
        "false_accept": False,
        "lost_pass": False,
        "verification_requests": len(calls),
        "verification_order": calls,
    }


def main():
    if (ROOT / "replay.py").exists() and (ROOT / "fixtures" / "records.json").exists():
        result = run_official()
    else:
        result = run_embedded()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
