"""Constructed regression cases. The policy sees IDs and hashes only."""

from hashlib import sha256
import unittest

from my_method import choose, choose_with_policy


def digest(token):
    return sha256(token.encode()).hexdigest()


def run_policy(*records, **kwargs):
    requests = []
    verdicts = {}
    calls = []
    for candidate, rtl, tests, config, verdict in records:
        requests.append({
            "candidate_id": candidate,
            "rtl_sha256": digest(rtl),
            "tests_sha256": digest(tests),
            "config_sha256": digest(config),
        })
        verdicts[candidate] = verdict

    def verify(candidate):
        calls.append(candidate)
        return verdicts[candidate]

    required = {"tests_sha256": digest("full"), "config_sha256": digest("default")}
    if kwargs:
        if set(kwargs) == {"reuse_results"}:
            return choose(requests, required, verify, **kwargs), calls
        return choose_with_policy(requests, required, verify, **kwargs), calls
    return choose(requests, required, verify), calls


class VerificationReuseTests(unittest.TestCase):
    def assert_choice(self, result, candidate):
        expected_status = "pass" if candidate is not None else "no_verified_pass"
        self.assertEqual(result["candidate_id"], candidate)
        self.assertEqual(result["status"], expected_status)
        self.assertTrue(result["reason"])

    def test_repeated_pass_uses_a_directly_verified_witness(self):
        chosen, calls = run_policy(
            ("original", "a", "full", "default", "pass"),
            ("copy", "a", "full", "default", "pass"),
        )
        self.assert_choice(chosen, "original")
        self.assertEqual(calls, ["original"])
        self.assertIn("copy reused the result of original", chosen["reason"])

    def test_conclusive_compilation_and_functional_failures_are_reused(self):
        for verdict in ("compile_fail", "functional_fail"):
            with self.subTest(verdict=verdict):
                chosen, calls = run_policy(
                    ("failed", "a", "full", "default", verdict),
                    ("copy", "a", "full", "default", verdict),
                )
                self.assert_choice(chosen, None)
                self.assertEqual(calls, ["failed"])

    def test_later_failures_do_not_replace_a_verified_pass(self):
        chosen, calls = run_policy(
            ("passed", "a", "full", "default", "pass"),
            ("regression", "b", "full", "default", "functional_fail"),
            ("timeout", "c", "full", "default", "timeout"),
        )
        self.assert_choice(chosen, "passed")
        self.assertEqual(calls, ["passed", "regression", "timeout"])
        self.assertIn("Retained after 2 later non-qualifying result(s).", chosen["reason"])
        self.assertIn("Latest: timeout: timeout.", chosen["reason"])

    def test_first_failure_followed_by_pass_selects_the_pass(self):
        chosen, calls = run_policy(
            ("broken", "a", "full", "default", "functional_fail"),
            ("fixed", "b", "full", "default", "pass"),
        )
        self.assert_choice(chosen, "fixed")
        self.assertEqual(calls, ["broken", "fixed"])

    def test_out_of_scope_candidates_are_skipped_by_default_and_never_accepted(self):
        chosen, calls = run_policy(
            ("passed", "a", "full", "default", "pass"),
            ("new_test", "a", "smoke", "default", "pass"),
            ("new_config", "a", "full", "debug", "functional_fail"),
        )
        self.assert_choice(chosen, "passed")
        self.assertEqual(calls, ["passed"])
        self.assertIn("out_of_scope_skipped", chosen["reason"])

    def test_out_of_scope_verified_when_prefilter_disabled(self):
        chosen, calls = run_policy(
            ("passed", "a", "full", "default", "pass"),
            ("new_test", "a", "smoke", "default", "pass"),
            ("new_config", "a", "full", "debug", "functional_fail"),
            skip_out_of_scope=False,
            reuse_results=True,
            failure_cache="always",
        )
        self.assert_choice(chosen, "passed")
        self.assertEqual(calls, ["passed", "new_test", "new_config"])

    def test_unknown_results_are_retried_under_the_same_identity(self):
        for verdict in ("timeout", "missing_log", "tool_error"):
            with self.subTest(verdict=verdict):
                chosen, calls = run_policy(
                    ("inconclusive", "a", "full", "default", verdict),
                    ("retry", "a", "full", "default", "pass"),
                )
                self.assert_choice(chosen, "retry")
                self.assertEqual(calls, ["inconclusive", "retry"])

    def test_all_unknown_results_leave_no_verified_pass_with_recommendation(self):
        chosen, calls = run_policy(
            ("timed_out", "a", "full", "default", "timeout"),
            ("no_log", "a", "full", "default", "missing_log"),
            ("tool_failed", "a", "full", "default", "tool_error"),
        )
        self.assert_choice(chosen, None)
        self.assertEqual(calls, ["timed_out", "no_log", "tool_failed"])
        self.assertIn("missing_log=1, timeout=1, tool_error=1", chosen["reason"])
        self.assertIn("Suggested next retry: tool_failed (in_scope_unknown).", chosen["reason"])

    def test_pass_under_the_wrong_tests_cannot_be_accepted(self):
        chosen, calls = run_policy(
            ("full_failed", "a", "full", "default", "functional_fail"),
            ("smoke_passed", "a", "smoke", "default", "pass"),
        )
        self.assert_choice(chosen, None)
        self.assertEqual(calls, ["full_failed"])
        self.assertIn("functional_fail=1, out_of_scope_skipped=1", chosen["reason"])
        self.assertIn("Suggested next retry: full_failed (in_scope_functional_fail).", chosen["reason"])

    def test_latest_passing_identity_can_refer_to_an_earlier_witness(self):
        chosen, calls = run_policy(
            ("first", "a", "full", "default", "pass"),
            ("different", "b", "full", "default", "pass"),
            ("first_copy", "a", "full", "default", "pass"),
        )
        self.assert_choice(chosen, "first")
        self.assertEqual(calls, ["first", "different"])

    def test_disable_reuse_restores_verification_of_every_candidate(self):
        chosen, calls = run_policy(
            ("original", "a", "full", "default", "pass"),
            ("oos", "a", "smoke", "default", "pass"),
            ("copy", "a", "full", "default", "pass"),
            reuse_results=False,
        )
        self.assert_choice(chosen, "copy")
        self.assertEqual(calls, ["original", "oos", "copy"])

    def test_cache_does_not_cross_sequences(self):
        self.assert_choice(run_policy(("old", "a", "full", "default", "pass"))[0], "old")
        chosen, calls = run_policy(("new", "a", "full", "default", "functional_fail"))
        self.assert_choice(chosen, None)
        self.assertEqual(calls, ["new"])

    def test_guarded_mode_recovers_flaky_functional_fail_but_still_reuses_after_pass(self):
        """Guarded risk-tiered caching retries functional_fail before a pass, then reuses after."""
        flaky_records = (
            ("failed", "a", "full", "default", "functional_fail"),
            ("later_pass", "a", "full", "default", "pass"),
        )
        strict_choice, strict_calls = run_policy(*flaky_records)
        self.assert_choice(strict_choice, None)
        self.assertEqual(strict_calls, ["failed"])

        guarded_choice, guarded_calls = run_policy(
            *flaky_records,
            skip_out_of_scope=True,
            reuse_results=True,
            failure_cache="guarded",
        )
        self.assert_choice(guarded_choice, "later_pass")
        self.assertEqual(guarded_calls, ["failed", "later_pass"])

        # After a verified pass exists, guarded mode reuses repeated functional_fail
        post_pass_choice, post_pass_calls = run_policy(
            ("ok", "a", "full", "default", "pass"),
            ("bad1", "b", "full", "default", "functional_fail"),
            ("bad2", "b", "full", "default", "functional_fail"),
            skip_out_of_scope=True,
            reuse_results=True,
            failure_cache="guarded",
        )
        self.assert_choice(post_pass_choice, "ok")
        self.assertEqual(post_pass_calls, ["ok", "bad1"])

    def test_guarded_mode_still_reuses_deterministic_compile_fail(self):
        chosen, calls = run_policy(
            ("syn1", "a", "full", "default", "compile_fail"),
            ("syn2", "a", "full", "default", "compile_fail"),
            skip_out_of_scope=True,
            reuse_results=True,
            failure_cache="guarded",
        )
        self.assert_choice(chosen, None)
        self.assertEqual(calls, ["syn1"])
        self.assertIn("Suggested next retry: syn2 (in_scope_compile_fail).", chosen["reason"])

    def test_budget_reserve_novel_beats_fifo_under_unknown_retry(self):
        records = (
            ("u1", "a", "full", "default", "timeout"),
            ("u1_retry", "a", "full", "default", "timeout"),
            ("novel_pass", "b", "full", "default", "pass"),
        )
        fifo_choice, fifo_calls = run_policy(
            *records,
            skip_out_of_scope=True,
            reuse_results=True,
            failure_cache="always",
            max_verifications=2,
            budget_policy="fifo",
        )
        self.assert_choice(fifo_choice, None)
        self.assertEqual(fifo_calls, ["u1", "u1_retry"])

        reserved_choice, reserved_calls = run_policy(
            *records,
            skip_out_of_scope=True,
            reuse_results=True,
            failure_cache="always",
            max_verifications=2,
            budget_policy="reserve_novel",
        )
        self.assert_choice(reserved_choice, "novel_pass")
        self.assertEqual(reserved_calls, ["u1", "novel_pass"])

    def test_next_try_recommendation_prioritizes_oos_over_compile_fail(self):
        chosen, calls = run_policy(
            ("syn", "a", "full", "default", "compile_fail"),
            ("oos_cand", "b", "smoke", "default", "pass"),
        )
        self.assert_choice(chosen, None)
        self.assertEqual(calls, ["syn"])
        self.assertIn("Suggested next retry: oos_cand (out_of_scope_candidate).", chosen["reason"])
