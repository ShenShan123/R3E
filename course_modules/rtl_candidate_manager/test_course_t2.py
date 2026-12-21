"""Black-box regressions for the teacher's verify callback, with invented IDs."""

import hashlib
import unittest
from my_method import choose, choose_latest


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def replay(rows, method=choose):
    requests, responses, calls = [], {}, []
    required = {"tests_sha256": digest("suite"), "config_sha256": digest("flags")}
    for cid, rtl, status, tests, flags in rows:
        requests.append({"candidate_id": cid, "rtl_sha256": digest(rtl),
                         "tests_sha256": digest(tests), "config_sha256": digest(flags)})
        responses[cid] = status

    def verify(cid):
        calls.append(cid)
        return responses[cid]

    return method(requests, required, verify), calls


def item(cid, rtl, status, tests="suite", flags="flags"):
    return cid, rtl, status, tests, flags


class CourseCallback(unittest.TestCase):
    def test_changes_around_multiple_passes_use_only_real_receipts(self):
        rows = [item("first", "A", "pass"), item("other", "B", "pass", flags="other"),
                item("actual", "B", "pass"), item("copy", "A", "pass"),
                item("late", "C", "missing_log"), item("weak", "C", "pass", tests="weak")]
        default, early = replay(rows)
        continued, full = replay(rows, choose_latest)
        self.assertEqual((early, default["candidate_id"]), (["first"], "first"))
        self.assertEqual((full, continued["candidate_id"]), (["first", "actual", "late"], "actual"))
        self.assertIn("回退", continued["reason"])
        self.assertIn("copy 与 first", continued["reason"])

    def test_equal_ids_and_hashes_do_not_transfer_between_groups(self):
        for method in (choose, choose_latest):
            self.assertEqual(replay([item("x", "A", "pass")], method)[0]["status"], "pass")
            second, calls = replay([item("x", "A", "timeout"), item("y", "A", "tool_error"),
                                    item("z", "A", "pass", flags="debug")], method)
            self.assertEqual((calls, second["candidate_id"]), (["x", "y"], None))
            self.assertIn("无已验证通过候选", second["reason"])

    def test_arbitrary_identifiers_and_long_unknown_prefix(self):
        rows = [item(f"候选 {i}", "A", "missing_log") for i in range(1000)]
        rows.extend([item("0", "A", "pass"), item("末项", "B", "compile_fail")])
        for method in (choose, choose_latest):
            result, calls = replay(rows, method)
            self.assertEqual(result["candidate_id"], "0")
            self.assertEqual(calls, [row[0] for row in (rows if method is choose_latest else rows[:-1])])

    def test_stop_does_not_label_the_unobserved_tail(self):
        result, calls = replay([item("ok", "A", "pass"), item("bad", "B", "functional_fail"),
                                item("again", "B", "functional_fail")])
        self.assertEqual(calls, ["ok"])
        self.assertEqual((result["candidate_id"], result["status"]), ("ok", "pass"))
        self.assertIn("again 与 bad 三项身份相同", result["reason"])
        self.assertIn("两者均未请求", result["reason"])
        self.assertNotIn("functional_fail", result["reason"])

    def test_all_unknown_and_retry_same_content(self):
        rows = [item(s, "A", s) for s in ("timeout", "missing_log", "tool_error")]
        result, calls = replay(rows)
        self.assertEqual(calls, ["timeout", "missing_log", "tool_error"])
        self.assertEqual((result["candidate_id"], result["status"]), (None, "no_verified_pass"))
        self.assertIn("无已验证通过候选", result["reason"])
        self.assertEqual(replay(rows + [item("fixed", "A", "pass")])[0]["candidate_id"], "fixed")

    def test_scope_changes_never_share_evidence(self):
        rows = [item("weak", "A", "pass", tests="other"),
                item("debug", "A", "pass", flags="debug"), item("prod", "A", "compile_fail")]
        result, calls = replay(rows)
        self.assertEqual(calls, ["prod"])
        self.assertIsNone(result["candidate_id"])
        self.assertIn("测试不符", result["reason"])
        self.assertIn("配置不符", result["reason"])

    def test_duplicate_pass_retains_real_receipt(self):
        result, calls = replay([item("proof", "A", "pass"), item("other", "B", "compile_fail"),
                                item("copy", "A", "pass")])
        self.assertEqual(calls, ["proof"])
        self.assertEqual(result["candidate_id"], "proof")
        self.assertIn("copy 与 proof 三项身份相同", result["reason"])
        self.assertNotIn("copy pass", result["reason"])

    def test_isolation_and_explicit_selection_modes(self):
        rows = [item("old", "A", "pass"), item("new", "B", "pass")]
        first, _ = replay(rows)
        latest, _ = replay(rows, choose_latest)
        self.assertEqual(first["candidate_id"], "old")
        self.assertEqual(latest["candidate_id"], "new")
        second, calls = replay([item("new", "B", "timeout")])
        self.assertEqual(calls, ["new"])
        self.assertIsNone(second["candidate_id"])

    def test_repeated_failure_cannot_hide_only_pass(self):
        for method in (choose, choose_latest):
            for status in ("compile_fail", "functional_fail", "tool_error", "timeout", "missing_log"):
                with self.subTest(method=method.__name__, status=status):
                    result, calls = replay([item("v1", "A", status), item("v2", "B", "missing_log"),
                                            item("v3", "A", "pass"), item("v4", "C", "compile_fail")], method)
                    self.assertEqual(calls, ["v1", "v2", "v3"] + (["v4"] if method is choose_latest else []))
                    self.assertEqual(result["candidate_id"], "v3")
                    self.assertIn("复查 pass", result["reason"])

    def test_all_out_of_scope_never_calls_verifier(self):
        for method in (choose, choose_latest):
            result, calls = replay([item("x", "a", "pass", flags="other"),
                                    item("y", "a", "pass", tests="unit"),
                                    item("z", "a", "pass", "unit", "other")], method)
            self.assertEqual(calls, [])
            self.assertEqual((result["candidate_id"], result["status"]), (None, "no_verified_pass"))

    def test_latest_really_rolls_back_after_later_failure(self):
        result, calls = replay([item("ok", "A", "pass"), item("bad", "B", "functional_fail"),
                                item("late", "C", "timeout")], choose_latest)
        self.assertEqual(calls, ["ok", "bad", "late"])
        self.assertEqual(result["candidate_id"], "ok")
        self.assertIn("回退", result["reason"])
        self.assertIn("bad functional_fail", result["reason"])

    def test_latest_does_not_overwrite_a_real_receipt(self):
        result, calls = replay([item("a1", "A", "pass"), item("b1", "B", "pass"),
                                item("a2", "A", "functional_fail"), item("b2", "B", "tool_error")],
                               choose_latest)
        self.assertEqual(calls, ["a1", "b1"])
        self.assertEqual(result["candidate_id"], "b1")
        self.assertIn("b2 与 b1 三项身份相同", result["reason"])

    def test_each_target_failure_is_checked_until_pass(self):
        rows = [item(str(i), "same", "functional_fail") for i in range(5)]
        result, calls = replay(rows)
        self.assertEqual(calls, [str(i) for i in range(5)])
        self.assertIsNone(result["candidate_id"])
        self.assertIn("无已验证通过候选", result["reason"])

    def test_candidate_ids_or_unseen_statuses_cannot_steer_decisions(self):
        for status in ("pass", "tool_error", "compile_fail", "timeout"):
            result, calls = replay([item("reference", "A", "functional_fail"),
                                    item("bug", "A", "pass"), item("answer", "C", status)])
            self.assertEqual(calls, ["reference", "bug"])
            self.assertEqual(result["candidate_id"], "bug")
            self.assertIn("answer 已停止验证，未请求", result["reason"])
