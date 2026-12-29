"""my_method.choose 的回归测试。"""

import hashlib
import importlib.util
import json
import random
import unittest
from pathlib import Path

from my_method import choose

HERE = Path(__file__).resolve().parent


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def make_group(rows, required_tests="T", required_config="C"):
    candidates = []
    for candidate_id, rtl, tests, config, status in rows:
        candidates.append({
            "candidate_id": candidate_id,
            "rtl_sha256": digest(rtl),
            "tests_sha256": digest(tests),
            "config_sha256": digest(config),
            "status": status,
        })
    return {
        "group_id": "unit",
        "origin": "synthetic",
        "required": {
            "tests_sha256": digest(required_tests),
            "config_sha256": digest(required_config),
        },
        "candidates": candidates,
    }


def run_group(rows, required_tests="T", required_config="C"):
    group = make_group(rows, required_tests, required_config)
    statuses = {row["candidate_id"]: row["status"] for row in group["candidates"]}
    requests = [
        {k: row[k] for k in ("candidate_id", "rtl_sha256", "tests_sha256", "config_sha256")}
        for row in group["candidates"]
    ]
    calls = []

    def verify(candidate_id):
        calls.append(candidate_id)
        return statuses[candidate_id]

    decision = choose(requests, dict(group["required"]), verify)
    return decision, calls


class ChooseTests(unittest.TestCase):
    def test_pass_then_fail_keeps_pass(self):
        decision, calls = run_group([
            ("good", "rtl-a", "T", "C", "pass"),
            ("bad", "rtl-b", "T", "C", "functional_fail"),
        ])
        self.assertEqual(decision["status"], "pass")
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["good"])

    def test_fail_then_pass(self):
        decision, calls = run_group([
            ("bad", "rtl-a", "T", "C", "functional_fail"),
            ("good", "rtl-b", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["bad", "good"])

    def test_duplicate_identity_verified_once(self):
        decision, calls = run_group([
            ("bad", "rtl-a", "T", "C", "compile_fail"),
            ("bad_dup", "rtl-a", "T", "C", "compile_fail"),
            ("good", "rtl-b", "T", "C", "pass"),
            ("good_dup", "rtl-b", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["bad", "good"])

    def test_all_unknown_returns_no_verified_pass(self):
        decision, calls = run_group([
            ("t", "rtl-a", "T", "C", "timeout"),
            ("m", "rtl-b", "T", "C", "missing_log"),
            ("e", "rtl-c", "T", "C", "tool_error"),
        ])
        self.assertEqual(decision["status"], "no_verified_pass")
        self.assertIsNone(decision["candidate_id"])
        self.assertEqual(len(calls), 3)

    def test_only_out_of_scope_pass_is_not_accepted(self):
        decision, calls = run_group([
            ("other_test", "rtl-a", "OTHER_T", "C", "pass"),
            ("other_cfg", "rtl-b", "T", "OTHER_C", "pass"),
        ])
        self.assertEqual(decision["status"], "no_verified_pass")
        self.assertIsNone(decision["candidate_id"])
        self.assertEqual(calls, [])

    def test_changed_config_skipped_then_in_scope_pass(self):
        decision, calls = run_group([
            ("in_scope_fail", "rtl-a", "T", "C", "functional_fail"),
            ("other_cfg_pass", "rtl-b", "T", "OTHER_C", "pass"),
            ("good", "rtl-c", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["in_scope_fail", "good"])

    def test_same_rtl_different_tests_not_reused(self):
        decision, calls = run_group([
            ("other_test_pass", "rtl-a", "OTHER_T", "C", "pass"),
            ("good", "rtl-a", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["good"])

    def test_same_tests_config_different_rtl_not_reused(self):
        decision, calls = run_group([
            ("bad", "rtl-a", "T", "C", "functional_fail"),
            ("good", "rtl-b", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["bad", "good"])

    def test_pass_then_fail_then_duplicate_pass(self):
        decision, calls = run_group([
            ("good", "rtl-a", "T", "C", "pass"),
            ("bad", "rtl-b", "T", "C", "functional_fail"),
            ("good_dup", "rtl-a", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["good"])

    def test_all_fail_with_duplicate(self):
        decision, calls = run_group([
            ("syntax", "rtl-a", "T", "C", "compile_fail"),
            ("syntax_dup", "rtl-a", "T", "C", "compile_fail"),
            ("func", "rtl-b", "T", "C", "functional_fail"),
        ])
        self.assertEqual(decision["status"], "no_verified_pass")
        self.assertEqual(calls, ["syntax", "func"])

    def test_empty_requests(self):
        decision = choose(
            [],
            {"tests_sha256": digest("T"), "config_sha256": digest("C")},
            lambda candidate_id: self.fail("verify should not be called"),
        )
        self.assertEqual(decision["status"], "no_verified_pass")
        self.assertIsNone(decision["candidate_id"])

    def test_all_out_of_scope(self):
        decision, calls = run_group([
            ("other_test", "rtl-a", "OTHER_T", "C", "pass"),
            ("other_config", "rtl-b", "T", "OTHER_C", "pass"),
        ])
        self.assertEqual(decision["status"], "no_verified_pass")
        self.assertEqual(calls, [])

    def test_multiple_passes_returns_first_pass(self):
        decision, calls = run_group([
            ("good1", "rtl-a", "T", "C", "pass"),
            ("good2", "rtl-b", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good1")
        self.assertEqual(calls, ["good1"])

    def test_out_of_scope_before_in_scope_pass(self):
        decision, calls = run_group([
            ("other_pass", "rtl-a", "OTHER_T", "C", "pass"),
            ("in_scope_fail", "rtl-b", "T", "C", "functional_fail"),
            ("good", "rtl-c", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["in_scope_fail", "good"])

    def test_duplicate_failed_identity_reused_before_pass(self):
        decision, calls = run_group([
            ("bad", "rtl-a", "T", "C", "compile_fail"),
            ("bad_dup", "rtl-a", "T", "C", "compile_fail"),
            ("good", "rtl-b", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["bad", "good"])

    def test_missing_log_then_pass(self):
        decision, calls = run_group([
            ("missing", "rtl-a", "T", "C", "missing_log"),
            ("good", "rtl-b", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["missing", "good"])

    def test_same_rtl_same_tests_different_config_skipped(self):
        decision, calls = run_group([
            ("other_config_pass", "rtl-a", "T", "OTHER_C", "pass"),
            ("good", "rtl-a", "T", "C", "pass"),
        ])
        self.assertEqual(decision["candidate_id"], "good")
        self.assertEqual(calls, ["good"])

    def test_unknown_status_not_accepted(self):
        decision, calls = run_group([
            ("weird", "rtl-a", "T", "C", "unknown"),
        ])
        self.assertEqual(decision["status"], "no_verified_pass")
        self.assertEqual(calls, ["weird"])


def load_replay():
    replay_path = HERE / "replay.py"
    records_path = HERE / "fixtures" / "records.json"
    if not replay_path.exists() or not records_path.exists():
        raise unittest.SkipTest("replay.py or fixtures not found next to test file")
    spec = importlib.util.spec_from_file_location("course_t2_replay", replay_path)
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)
    return replay, records_path


class PublicReplayIntegrationTests(unittest.TestCase):
    def test_public_set_meets_course_improvement(self):
        replay, records_path = load_replay()
        document = json.loads(records_path.read_text())
        rows = [replay.evaluate(group, choose) for group in document["groups"]]
        summary = replay.summarize(rows)
        self.assertEqual(summary["strategy_errors"], 0)
        self.assertEqual(summary["false_accept"], 0)
        self.assertEqual(summary["lost_pass"], 0)
        self.assertGreaterEqual(summary["accepted"], 4)
        self.assertLess(summary["verification_requests"], 25)
        self.assertEqual(summary["repeated_identity_requests"], 0)

    def test_randomized_sequences(self):
        replay, _ = load_replay()
        rng = random.Random(20261228)
        statuses = ["pass", "compile_fail", "functional_fail", "timeout", "missing_log", "tool_error"]
        rtls = ["rtl-0", "rtl-1", "rtl-2", "rtl-3"]
        suites = ["T0", "T1"]
        configs = ["C0", "C1"]

        for trial in range(500):
            required_tests, required_config = rng.choice(suites), rng.choice(configs)
            verdict = {}
            n = rng.randint(3, 7)
            candidates = []
            for index in range(n):
                key = (rng.choice(rtls), rng.choice(suites), rng.choice(configs))
                if key not in verdict:
                    verdict[key] = rng.choice(statuses)
                rtl, tests, config = key
                candidates.append({
                    "candidate_id": f"c{index}",
                    "rtl_sha256": digest(rtl),
                    "tests_sha256": digest(tests),
                    "config_sha256": digest(config),
                    "status": verdict[key],
                })
            group = {
                "group_id": f"random-{trial}",
                "origin": "synthetic",
                "required": {
                    "tests_sha256": digest(required_tests),
                    "config_sha256": digest(required_config),
                },
                "candidates": candidates,
            }
            row = replay.evaluate(group, choose)
            baseline = replay.evaluate(group, replay.latest_verified)
            self.assertNotEqual(row["decision"]["status"], "strategy_error", trial)
            self.assertEqual(row["false_accept"], 0, trial)
            self.assertEqual(row["lost_pass"], 0, trial)
            self.assertEqual(row["accepted"], bool(row["eligible_passing_candidates"]), trial)
            self.assertLessEqual(row["verification_requests"], baseline["verification_requests"], trial)


if __name__ == "__main__":
    unittest.main()
