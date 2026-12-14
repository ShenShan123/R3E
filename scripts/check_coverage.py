"""Bounded exhaustive check of eligible-identity coverage and pass retention.

The alphabet is canonical up to renaming eligible keys by first appearance.
A single outside-scope symbol suffices because it must never be requested.
Short words also exercise the standalone interface below the fixture minimum.
"""

import argparse
import hashlib
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from my_method import choose_with_options

MAX_LENGTH = 6
MAX_KEYS = 3
CAPS = range(5)
VERDICTS = ("pass", "functional_fail", "timeout")
OUTSIDE = -1


def words(n, prefix=(), count=0):
    if len(prefix) == n:
        yield prefix, count
        return
    for label in range(OUTSIDE, min(MAX_KEYS, count + 1)):
        yield from words(n, prefix + (label,), max(count, label + 1))


def digest(name):
    return hashlib.sha256(name.encode()).hexdigest()


def check():
    required = {"tests_sha256": digest("tests"), "config_sha256": digest("tools")}
    stats = dict(max_length=MAX_LENGTH, max_identities=MAX_KEYS, budgets=list(CAPS),
                 stable_statuses=list(VERDICTS), cases=0, strict_wins=0, losses=0,
                 ties=0, coverage_violations=0, false_accept=0, by_length=[])
    for n in range(1, MAX_LENGTH + 1):
        counts = dict(length=n, patterns=0, cases=0, strict_wins=0)
        for word, u in words(n):
            counts["patterns"] += 1
            requests = [dict(required, candidate_id=str(i), rtl_sha256=digest(str(key)))
                        for i, key in enumerate(word)]
            for row, label in zip(requests, word):
                if label == OUTSIDE:
                    row["tests_sha256"] = digest("outside")
            for verdicts, cap in product(product(VERDICTS, repeat=u), CAPS):
                passed = []
                for policy in ("fifo", "reserve_novel"):
                    called = []

                    def verify(cid):
                        i = int(cid)
                        if word[i] == OUTSIDE or (called and called[-1] >= i) or len(called) >= cap:
                            raise AssertionError((word, verdicts, cap, policy, called, i))
                        called.append(i)
                        return verdicts[word[i]]

                    decision = choose_with_options(requests, required, verify,
                                                   retry_policy=policy, max_verifications=cap)
                    seen = list(dict.fromkeys(word[i] for i in called))
                    if policy == "reserve_novel" and seen != list(range(min(u, cap))):
                        stats["coverage_violations"] += 1
                    cid = decision["candidate_id"]
                    retained = decision["status"] == "pass"
                    if retained:
                        if cid is None or int(cid) not in called or verdicts[word[int(cid)]] != "pass":
                            stats["false_accept"] += 1
                    elif cid is not None or decision["status"] != "no_verified_pass":
                        raise AssertionError(decision)
                    if retained != any(verdicts[k] == "pass" for k in seen):
                        raise AssertionError((word, verdicts, cap, policy, decision))
                    passed.append(retained)
                stats["cases"] += 1
                counts["cases"] += 1
                if passed[0] == passed[1]:
                    stats["ties"] += 1
                elif passed[1]:
                    stats["strict_wins"] += 1
                    counts["strict_wins"] += 1
                else:
                    stats["losses"] += 1
        stats["by_length"].append(counts)
    if any(stats[k] for k in ("losses", "coverage_violations", "false_accept")):
        raise AssertionError(stats)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "student_results/v2_checks/coverage.json")
    args = parser.parse_args()
    result = check()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    output = json.dumps(result, indent=2)
    args.out.write_text(output + "\n", encoding="utf-8")
    print(output)
