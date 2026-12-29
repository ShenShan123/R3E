"""Executable cases and metamorphic checks. No network or external simulator."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import unittest

_MOD = Path(__file__).resolve().parents[1]
_REPO = next(p for p in (_MOD, *_MOD.parents) if (p / "experiments/course_t2/replay.py").is_file())
for _p in (str(_REPO), str(_MOD)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from experiments.course_t2 import replay
import my_method
from t2study.common import DATA, read, visible
from t2study.make_cases import artificial


def key(value):
    return hashlib.sha256(value.encode()).hexdigest()


def case(entries):
    rows = []
    for i, entry in enumerate(entries):
        source, status, *context = entry
        test, cfg = context or ("full", "normal")
        rows.append(dict(candidate_id=f"id_{i}", rtl_sha256=key(source), tests_sha256=key(test),
                         config_sha256=key(cfg), status=status))
    return dict(group_id="example", origin="synthetic", candidates=rows,
                required=dict(tests_sha256=key("full"), config_sha256=key("normal")))


def run(entries, mode="guarded"):
    g = case(entries)
    return replay.evaluate(g, lambda *args: my_method.select(*args, mode=mode))


class CandidateTests(unittest.TestCase):
    def test_prior_pass_survives(self):
        r = run([("a", "pass"), ("b", "compile_fail"), ("c", "functional_fail")])
        self.assertEqual(r["decision"]["candidate_id"], "id_0")
        self.assertFalse(r["lost_pass"])

    def test_late_recovery(self):
        r = run([("a", "compile_fail"), ("b", "tool_error"), ("c", "pass")])
        self.assertEqual(r["decision"]["candidate_id"], "id_2")

    def test_no_verified_pass(self):
        r = run([("a", "compile_fail"), ("b", "functional_fail"), ("b", "functional_fail")])
        self.assertIsNone(r["decision"]["candidate_id"])
        self.assertIn("无已验证通过候选", r["decision"]["reason"])
        self.assertEqual(r["decision"]["status"], "no_verified_pass")

    def test_unknowns(self):
        r = run([("a", "timeout"), ("a", "missing_log"), ("a", "tool_error")])
        self.assertEqual(r["verification_requests"], 3)
        self.assertEqual(r["decision"]["status"], "no_verified_pass")

    def test_retry_after_uncertainty(self):
        for s in ("timeout", "missing_log", "tool_error"):
            with self.subTest(status=s):
                r = run([("a", "pass"), ("b", s), ("b", "pass")])
                self.assertEqual(r["decision"]["candidate_id"], "id_2")
                self.assertEqual(r["verification_requests"], 3)

    def test_repeated_pass_keeps_direct_receipt(self):
        r = run([("a", "pass"), ("a", "pass"), ("a", "missing_log")])
        self.assertTrue(r["accepted"])
        self.assertEqual(r["verification_order"], ["id_0"])
        self.assertEqual(r["decision"]["candidate_id"], "id_0")

    def test_retry_without_fallback(self):
        for s in ("compile_fail", "functional_fail"):
            r = run([("a", s), ("a", "pass"), ("b", "timeout")])
            self.assertTrue(r["accepted"])
            self.assertEqual(r["verification_requests"], 3)

    def test_tradeoff_failing_cache(self):
        entries = [("a", "functional_fail"), ("a", "pass"), ("b", "compile_fail")]
        self.assertTrue(run(entries, "stable")["lost_pass"])
        self.assertFalse(run(entries)["lost_pass"])

    def test_skip_failure_with_fallback(self):
        r = run([("a", "functional_fail"), ("b", "pass"), ("a", "functional_fail")])
        self.assertEqual(r["verification_order"], ["id_0", "id_1"])
        self.assertTrue(r["accepted"])

    def test_changed_tests_or_config(self):
        for tests, config in (("weak", "normal"), ("full", "old"), ("weak", "old")):
            r = run([("a", "pass", tests, config), ("a", "functional_fail"), ("b", "timeout")])
            self.assertEqual(r["verification_order"], ["id_1", "id_2"])
            self.assertIsNone(r["decision"]["candidate_id"])

    def test_changed_rtl(self):
        r = run([("a", "pass"), ("b", "pass"), ("a", "pass")])
        self.assertEqual(r["decision"]["candidate_id"], "id_1")
        self.assertEqual(r["verification_order"], ["id_0", "id_1"])

    def test_reuse_never_crosses_groups(self):
        first = run([("x", "pass")]*3)
        second = run([("x", "timeout")]*3)
        self.assertTrue(first["accepted"])
        self.assertFalse(second["accepted"])
        self.assertEqual(second["verification_requests"], 3)

    def test_change_of_required_context(self):
        g = case([("a", "pass"), ("a", "functional_fail", "new", "normal"), ("c", "tool_error")])
        self.assertTrue(replay.evaluate(g, my_method.choose)["accepted"])
        g["required"]["tests_sha256"] = key("new")
        self.assertFalse(replay.evaluate(g, my_method.choose)["accepted"])

    def test_bad_identities(self):
        g = case([("a", "pass")])
        for field in my_method.FIELDS:
            reqs = visible(g)
            reqs[0][field] = ""
            answer = my_method.choose(reqs, g["required"], self.fail)
            self.assertEqual(answer["status"], "no_verified_pass")

    def test_empty_stream(self):
        self.assertIsNone(my_method.choose([], {}, self.fail)["candidate_id"])

    def test_nonstandard_verdict_is_not_pass(self):
        g = case([("x", "pass")])
        for state in (None, True, "PASS", "successful", "unknown", {"status": "pass"}):
            self.assertIsNone(my_method.choose(visible(g), g["required"], lambda _: state)["candidate_id"])

    def test_hidden_status_not_read(self):
        g = case([("a", "pass")]*3)
        original = deepcopy(g)
        result = my_method.choose(g["candidates"], g["required"], lambda _: "timeout")
        self.assertIsNone(result["candidate_id"])
        self.assertEqual(g, original)

    def test_renaming_invariance(self):
        for g in read(DATA)["groups"]:
            alt = deepcopy(g)
            for index, row in enumerate(alt["candidates"]):
                row["candidate_id"] = key(f"opaque_{index}")
            for metric in ("accepted", "false_accept", "lost_pass", "verification_requests"):
                self.assertEqual(replay.evaluate(g, my_method.choose)[metric],
                                 replay.evaluate(alt, my_method.choose)[metric])

    def test_no_order_violation_or_fabricated_receipt(self):
        for group in artificial()["groups"]:
            r = replay.evaluate(group, my_method.choose)
            self.assertNotEqual(r["decision"]["status"], "strategy_error")
            self.assertFalse(r["false_accept"] or r["lost_pass"])
            if r["accepted"]:
                self.assertIn(r["decision"]["candidate_id"], r["verification_order"])
                self.assertEqual(r["selected_recorded_status"], "pass")

    def test_restore_off(self):
        for group in read(DATA)["groups"]:
            base = replay.evaluate(group, replay.latest_verified)
            off = replay.evaluate(group, lambda *args: my_method.select(*args, mode="off"))
            for k in ("candidate_id", "status"):
                self.assertEqual(base["decision"][k], off["decision"][k])
            self.assertEqual(base["verification_order"], off["verification_order"])

    def test_full_public_regression(self):
        groups = read(DATA)["groups"]
        rows = [replay.evaluate(g, my_method.choose) for g in groups]
        total = replay.summarize(rows)
        self.assertEqual((total["groups"], total["accepted"], total["verification_requests"],
                          total["repeated_identity_requests"], total["false_accept"],
                          total["lost_pass"], total["strategy_errors"]), (7, 4, 19, 2, 0, 0, 0))

    def test_first_pass_can_miss_new_design(self):
        entries = [("a", "pass"), ("b", "compile_fail"), ("c", "pass")]
        self.assertEqual(run(entries)["decision"]["candidate_id"], "id_2")
        self.assertEqual(run(entries, "first_pass")["decision"]["candidate_id"], "id_0")


if __name__ == "__main__":
    unittest.main()
