"""扩展验证：对大量合成候选序列检查策略不变量。

穷举 5 种模板、长度 1–7 的全部序列（97,655 组），再检查 5,000 组随机序列。
所有结果使用课程官方 replay.evaluate 与 latest_verified 基线比较，不修改 fixtures。
"""

import argparse
import hashlib
import itertools
import json
import random
import time
from pathlib import Path

import replay
from my_method import choose

HERE = Path(__file__).resolve().parent
REQUIRED_TESTS = "T"
REQUIRED_CONFIG = "C"
TEMPLATES = [
    ("pass_a", "rtl-a", "T", "C", "pass"),
    ("fail_b", "rtl-b", "T", "C", "functional_fail"),
    ("pass_a_dup", "rtl-a", "T", "C", "pass"),
    ("timeout_d", "rtl-d", "T", "C", "timeout"),
    ("out_scope_pass", "rtl-o", "OTHER_T", "C", "pass"),
]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def make_group(template_seq, group_id):
    candidates = []
    for index, item in enumerate(template_seq):
        _, rtl, tests, config, status = item
        candidates.append({
            "candidate_id": f"c{index}",
            "rtl_sha256": digest(rtl),
            "tests_sha256": digest(tests),
            "config_sha256": digest(config),
            "status": status,
        })
    return {
        "group_id": group_id,
        "origin": "synthetic",
        "required": {
            "tests_sha256": digest(REQUIRED_TESTS),
            "config_sha256": digest(REQUIRED_CONFIG),
        },
        "candidates": candidates,
    }


def check_group(group):
    student = replay.evaluate(group, choose)
    baseline = replay.evaluate(group, replay.latest_verified)
    problems = []
    if student["decision"]["status"] == "strategy_error":
        problems.append("strategy_error")
    if student["false_accept"] != 0:
        problems.append("false_accept")
    if student["lost_pass"] != 0:
        problems.append("lost_pass")
    if student["accepted"] != bool(student["eligible_passing_candidates"]):
        problems.append("accepted_mismatch")
    if student["verification_requests"] > baseline["verification_requests"]:
        problems.append("more_requests_than_baseline")
    if student["repeated_identity_requests"] != 0:
        problems.append("repeated_identity")
    if not str(student["decision"].get("reason", "")).strip():
        problems.append("empty_reason")
    return problems


def exhaustive_groups(max_length=6):
    total = 0
    for length in range(1, max_length + 1):
        for seq in itertools.product(TEMPLATES, repeat=length):
            yield make_group(seq, f"exhaustive-{total}")
            total += 1


def random_groups(seed=20261229, count=1000):
    rng = random.Random(seed)
    identities = []
    for rtl in ("rtl-a", "rtl-b", "rtl-c", "rtl-d"):
        for tests in ("T", "OTHER_T"):
            for config in ("C", "OTHER_C"):
                identities.append((rtl, tests, config))
    statuses = ["pass", "compile_fail", "functional_fail", "timeout", "missing_log", "tool_error"]
    for index in range(count):
        verdict = {}
        seq = []
        for _ in range(rng.randint(3, 6)):
            key = rng.choice(identities)
            if key not in verdict:
                verdict[key] = rng.choice(statuses)
            rtl, tests, config = key
            seq.append((verdict[key], rtl, tests, config, verdict[key]))
        yield make_group(seq, f"random-{index}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "extended_validation.json")
    parser.add_argument("--max-length", type=int, default=7)
    parser.add_argument("--random-count", type=int, default=5000)
    args = parser.parse_args()

    start = time.perf_counter()
    failures = []
    exhaustive_count = 0
    for group in exhaustive_groups(args.max_length):
        exhaustive_count += 1
        problems = check_group(group)
        if problems:
            failures.append({"group": group["group_id"], "problems": problems})
            if len(failures) >= 20:
                break
    random_count = 0
    if not failures:
        for group in random_groups(count=args.random_count):
            random_count += 1
            problems = check_group(group)
            if problems:
                failures.append({"group": group["group_id"], "problems": problems})
                if len(failures) >= 20:
                    break

    result = {
        "config": {
            "seed": 20261229,
            "templates": len(TEMPLATES),
            "max_length": args.max_length,
            "exhaustive_groups": exhaustive_count,
            "random_groups": random_count,
        },
        "checked_groups": exhaustive_count + random_count,
        "failures": failures,
        "elapsed_seconds": round(time.perf_counter() - start, 3),
        "invariants": [
            "no strategy_error",
            "false_accept == 0",
            "lost_pass == 0",
            "accepted == bool(eligible_passing_candidates)",
            "verification_requests <= latest_verified.verification_requests",
            "repeated_identity_requests == 0",
            "reason non-empty",
        ],
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    print(text)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
