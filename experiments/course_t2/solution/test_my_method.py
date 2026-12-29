"""Regression tests for the t2 candidate manager.

Run from this directory:
    python -m unittest -v test_my_method.py
"""

import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
COURSE_T2 = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(COURSE_T2))

from my_method import choose, choose_with_policy, latest_verified_baseline  # noqa: E402
import replay  # noqa: E402


def digest(number):
    """Return a deterministic-looking 64-character test digest."""
    return f"{number:064x}"


TESTS = digest(901)
CONFIG = digest(801)
REQUIRED = {"tests_sha256": TESTS, "config_sha256": CONFIG}


def request(candidate_id, rtl=1, tests=TESTS, config=CONFIG):
    return {
        "candidate_id": candidate_id,
        "rtl_sha256": digest(rtl),
        "tests_sha256": tests,
        "config_sha256": config,
    }


def make_verifier(statuses):
    calls = []

    def verify(candidate_id):
        calls.append(candidate_id)
        return statuses[candidate_id]

    return verify, calls


def clean_environment():
    """Ablation switches must not leak from the caller's shell."""
    return patch.dict(os.environ, {}, clear=False)


class CandidateSelectionTests(unittest.TestCase):
    def setUp(self):
        self._remove = patch.dict(
            os.environ,
            {k: v for k, v in os.environ.items() if not k.startswith("T2_")},
            clear=True,
        )
        self._remove.start()
        self.addCleanup(self._remove.stop)

    def test_pass_then_failure_keeps_earlier_pass(self):
        reqs = [request("reference", rtl=1), request("bad_later", rtl=2)]
        verify, calls = make_verifier({"reference": "pass", "bad_later": "functional_fail"})
        decision = choose(reqs, REQUIRED, verify)
        self.assertEqual(decision["status"], "pass")
        self.assertEqual(decision["candidate_id"], "reference")
        self.assertEqual(calls, ["reference", "bad_later"])

    def test_later_pass_replaces_earlier_pass_but_later_failure_keeps_it(self):
        reqs = [
            request("a", rtl=1),
            request("b", rtl=2),
            request("c", rtl=3),
            request("d", rtl=4),
        ]
        verify, _ = make_verifier(
            {"a": "pass", "b": "functional_fail", "c": "pass", "d": "compile_fail"}
        )
        decision = choose(reqs, REQUIRED, verify)
        self.assertEqual(decision["candidate_id"], "c")
        self.assertEqual(decision["status"], "pass")

    def test_duplicate_identity_reuses_verdict_and_tracks_latest_id(self):
        reqs = [
            request("reference", rtl=1),
            request("logical", rtl=2),
            request("repeat_reference", rtl=1),
            request("syntax", rtl=3),
        ]
        verify, calls = make_verifier({
            "reference": "pass",
            "logical": "functional_fail",
            "repeat_reference": "pass",
            "syntax": "compile_fail",
        })
        decision = choose(reqs, REQUIRED, verify)
        self.assertEqual(decision["candidate_id"], "repeat_reference")
        self.assertEqual(decision["status"], "pass")
        # repeat_reference has the same full identity as reference; no new call.
        self.assertEqual(calls, ["reference", "logical", "syntax"])

    def test_changed_tests_or_config_is_not_reused_or_accepted(self):
        reqs = [
            request("required_fail", rtl=1),
            request("other_suite", rtl=1, tests=digest(902)),
            request("other_config", rtl=1, config=digest(802)),
            request("other_both", rtl=1, tests=digest(902), config=digest(802)),
        ]
        verify, calls = make_verifier({
            "required_fail": "functional_fail",
            "other_suite": "pass",
            "other_config": "pass",
            "other_both": "pass",
        })
        decision = choose(reqs, REQUIRED, verify)
        self.assertEqual(decision["candidate_id"], None)
        self.assertEqual(decision["status"], "no_verified_pass")
        # Out-of-scope requests are skipped by default.
        self.assertEqual(calls, ["required_fail"])

    def test_unknown_verdicts_are_not_accepted_or_cached(self):
        reqs = [
            request("timeout", rtl=1),
            request("missing", rtl=1),
            request("tool", rtl=1),
        ]
        verify, calls = make_verifier({
            "timeout": "timeout",
            "missing": "missing_log",
            "tool": "tool_error",
        })
        decision = choose(reqs, REQUIRED, verify)
        self.assertEqual(decision["status"], "no_verified_pass")
        self.assertEqual(decision["candidate_id"], None)
        # Unknown results stay retryable and are never treated as passing.
        self.assertEqual(calls, ["timeout", "missing", "tool"])

    def test_unknown_can_be_retried_and_then_pass(self):
        reqs = [request("first", rtl=1), request("second", rtl=1)]
        verify, calls = make_verifier({"first": "tool_error", "second": "pass"})
        decision = choose(reqs, REQUIRED, verify)
        self.assertEqual(decision["status"], "pass")
        self.assertEqual(decision["candidate_id"], "second")
        self.assertEqual(calls, ["first", "second"])

    def test_out_of_scope_pass_is_never_selected_when_no_in_scope_pass_exists(self):
        reqs = [
            request("bad", rtl=1),
            request("small_suite_only", rtl=2, tests=digest(902)),
        ]
        verify, calls = make_verifier({"bad": "compile_fail", "small_suite_only": "pass"})
        decision = choose(reqs, REQUIRED, verify)
        self.assertEqual(decision["status"], "no_verified_pass")
        self.assertEqual(decision["candidate_id"], None)
        self.assertEqual(calls, ["bad"])

    def test_empty_request_list_returns_no_verified_pass(self):
        verify, calls = make_verifier({})
        decision = choose([], REQUIRED, verify)
        self.assertEqual(decision["status"], "no_verified_pass")
        self.assertEqual(decision["candidate_id"], None)
        self.assertEqual(calls, [])

    def test_inputs_are_not_mutated(self):
        reqs = [request("a", rtl=1), request("b", rtl=2)]
        required = copy.deepcopy(REQUIRED)
        before_reqs, before_required = copy.deepcopy(reqs), copy.deepcopy(required)
        verify, _ = make_verifier({"a": "pass", "b": "functional_fail"})
        choose(reqs, required, verify)
        self.assertEqual(reqs, before_reqs)
        self.assertEqual(required, before_required)

    def test_ablation_switches(self):
        reqs = [
            request("valid", rtl=1),
            request("other_suite", rtl=1, tests=digest(902)),
            request("retry", rtl=1),
            request("other_config", rtl=1, config=digest(802)),
            request("tail_fail", rtl=2),
        ]
        statuses = {
            "valid": "pass",
            "other_suite": "pass",
            "retry": "pass",
            "other_config": "functional_fail",
            "tail_fail": "functional_fail",
        }
        # Default: skip out-of-scope, reuse conclusive pass -> 2 calls.
        verify, calls = make_verifier(statuses)
        choose_with_policy(reqs, REQUIRED, verify, reuse_conclusive=True, skip_out_of_scope=True)
        self.assertEqual(calls, ["valid", "tail_fail"])
        # Reuse off: out-of-scope is still skipped -> 3 calls.
        verify, calls = make_verifier(statuses)
        choose_with_policy(reqs, REQUIRED, verify, reuse_conclusive=False, skip_out_of_scope=True)
        self.assertEqual(calls, ["valid", "retry", "tail_fail"])
        # Scope pruning off: out-of-scope candidates are verified too; the decisive
        # duplicate is still reused -> 4 calls instead of 5.
        verify, calls = make_verifier(statuses)
        choose_with_policy(reqs, REQUIRED, verify, reuse_conclusive=True, skip_out_of_scope=False)
        self.assertEqual(calls, ["valid", "other_suite", "other_config", "tail_fail"])
        # Both off: exactly the baseline call trace (5 calls).
        verify, calls = make_verifier(statuses)
        choose_with_policy(reqs, REQUIRED, verify, reuse_conclusive=False, skip_out_of_scope=False)
        self.assertEqual(calls, ["valid", "other_suite", "retry", "other_config", "tail_fail"])

    def test_baseline_environment_switch(self):
        reqs = [
            request("valid", rtl=1),
            request("other_suite", rtl=1, tests=digest(902)),
            request("retry", rtl=1),
            request("tail_fail", rtl=2),
        ]
        statuses = {
            "valid": "pass",
            "other_suite": "pass",
            "retry": "pass",
            "tail_fail": "functional_fail",
        }
        with patch.dict(os.environ, {"T2_POLICY": "baseline"}):
            verify, calls = make_verifier(statuses)
            decision = choose(reqs, REQUIRED, verify)
        self.assertEqual(decision["candidate_id"], "retry")
        self.assertEqual(calls, ["valid", "other_suite", "retry", "tail_fail"])

    def test_public_fixture_invariants(self):
        records = json.loads((COURSE_T2 / "fixtures" / "records.json").read_text(encoding="utf-8"))
        outcomes = [replay.evaluate(group, choose) for group in records["groups"]]
        baseline = [replay.evaluate(group, latest_verified_baseline) for group in records["groups"]]
        summary = replay.summarize(outcomes)
        baseline_summary = replay.summarize(baseline)
        self.assertEqual(summary["groups"], 7)
        self.assertEqual(summary["accepted"], baseline_summary["accepted"])
        self.assertEqual(summary["accepted"], 4)
        self.assertEqual(summary["false_accept"], 0)
        self.assertEqual(summary["lost_pass"], 0)
        self.assertEqual(summary["strategy_errors"], 0)
        self.assertEqual(summary["repeated_identity_requests"], 0)
        self.assertLess(summary["verification_requests"], baseline_summary["verification_requests"])
        self.assertEqual(summary["verification_requests"], 17)
        # Every strategy call must follow request order.
        for group, row in zip(records["groups"], outcomes):
            order = {request["candidate_id"]: i for i, request in enumerate(group["candidates"])}
            indices = [order[cid] for cid in row["verification_order"]]
            self.assertEqual(indices, sorted(indices), group["group_id"])
            self.assertIn(row["decision"]["status"], {"pass", "no_verified_pass"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
