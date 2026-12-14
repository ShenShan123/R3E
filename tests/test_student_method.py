"""Stdlib-only regressions for the student candidate-management module.

Only the published course fixtures and scorer are used. Generated cases are
explicit synthetic tests, not teacher holdout data or RTL-repair experiments.
"""

from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import my_method
from experiments.course_t2 import replay


REPOSITORY = Path(__file__).resolve().parents[1]
PUBLIC_RECORDS = REPOSITORY / "experiments/course_t2/fixtures/records.json"


def digest(value):
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()


def row(candidate_id, rtl, status, tests="tests", config="config"):
    return {
        "candidate_id": candidate_id,
        "rtl_sha256": digest(rtl),
        "tests_sha256": digest(tests),
        "config_sha256": digest(config),
        "status": status,
    }


def group(rows, tests="tests", config="config"):
    return {
        "group_id": "generated-regression",
        "origin": "synthetic",
        "required": {
            "tests_sha256": digest(tests),
            "config_sha256": digest(config),
        },
        "candidates": rows,
    }


def semantic_choice(result):
    choice = result["decision"]
    return choice["candidate_id"], choice["status"]


def evaluate_options(case, **options):
    events = []

    def strategy(requests, required, verify):
        return my_method.choose_with_options(requests, required, verify,
                                             observer=events.append, **options)

    return replay.evaluate(case, strategy), events


def isolated_method(directory):
    """Load only the standalone submission file beside a temporary config."""
    module_path = Path(directory) / "my_method.py"
    module_path.write_bytes(Path(my_method.__file__).read_bytes())
    spec = importlib.util.spec_from_file_location("isolated_student_method", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StudentMethodTests(unittest.TestCase):
    def assert_equivalent_to_baseline(self, case):
        expected = replay.evaluate(case, replay.latest_verified)
        actual = replay.evaluate(case, my_method.choose)
        self.assertEqual(actual["decision"]["status"], expected["decision"]["status"])
        # Reused pass evidence must name the verified source, not an uncalled
        # duplicate. Compare selected RTL identity rather than duplicate IDs.
        by_id = {record["candidate_id"]: record for record in case["candidates"]}
        actual_id, expected_id = actual["decision"]["candidate_id"], expected["decision"]["candidate_id"]
        if expected_id is None:
            self.assertIsNone(actual_id)
        else:
            self.assertEqual(replay.identity(by_id[actual_id], replay.IDENTITY),
                             replay.identity(by_id[expected_id], replay.IDENTITY))
            self.assertIn(actual_id, actual["verification_order"])
        for metric in ("accepted", "false_accept", "lost_pass"):
            self.assertEqual(actual[metric], expected[metric], metric)
        self.assertNotEqual(actual["decision"]["status"], "strategy_error")
        self.assertLessEqual(actual["verification_requests"], expected["verification_requests"])
        positions = {r["candidate_id"]: i for i, r in enumerate(case["candidates"])}
        indices = [positions[cid] for cid in actual["verification_order"]]
        self.assertEqual(indices, sorted(indices))
        self.assertTrue(actual["decision"]["reason"].strip())
        return expected, actual

    def test_all_seven_public_groups_use_unmodified_teacher_scorer(self):
        document = json.loads(PUBLIC_RECORDS.read_text(encoding="utf-8"))
        replay.validate_records(document)
        self.assertEqual(len(document["groups"]), 7)
        self.assertEqual(sum(len(g["candidates"]) for g in document["groups"]), 25)
        self.assertEqual(sum(g["origin"] == "tool" for g in document["groups"]), 3)
        references, actuals = [], []
        for case in document["groups"]:
            with self.subTest(group=case["group_id"]):
                expected, actual = self.assert_equivalent_to_baseline(case)
                references.append(expected)
                actuals.append(actual)
        reference = replay.summarize(references)
        actual = replay.summarize(actuals)
        self.assertEqual(reference["accepted"], 4)
        self.assertEqual(reference["verification_requests"], 25)
        self.assertEqual(actual["accepted"], 4)
        self.assertEqual(actual["false_accept"], 0)
        self.assertEqual(actual["lost_pass"], 0)
        self.assertEqual(actual["strategy_errors"], 0)
        self.assertEqual(actual["verification_requests"], 20)
        self.assertLess(actual["verification_requests"], reference["verification_requests"])

    def test_pass_is_preserved_after_later_failures(self):
        case = group([
            row("good", "rtl-good", "pass"),
            row("bad", "rtl-bad", "functional_fail"),
            row("unknown", "rtl-unknown", "timeout"),
        ])
        _, actual = self.assert_equivalent_to_baseline(case)
        self.assertEqual(actual["decision"]["candidate_id"], "good")

    def test_all_failures_do_not_become_a_success(self):
        case = group([
            row("syntax", "broken", "compile_fail"),
            row("repeat", "broken", "compile_fail"),
            row("logic", "wrong", "functional_fail"),
        ])
        _, actual = self.assert_equivalent_to_baseline(case)
        self.assertEqual(semantic_choice(actual), (None, "no_verified_pass"))
        self.assertEqual(actual["verification_requests"], 3)

    def test_empty_input_has_no_verified_pass(self):
        _, actual = self.assert_equivalent_to_baseline(group([]))
        self.assertEqual(semantic_choice(actual), (None, "no_verified_pass"))
        self.assertEqual(actual["verification_requests"], 0)

    def test_all_indeterminate_results_are_retried(self):
        for status in ("timeout", "missing_log", "tool_error"):
            with self.subTest(status=status):
                case = group([
                    row("first", "same", status),
                    row("second", "same", status),
                    row("third", "same", status),
                ])
                _, actual = self.assert_equivalent_to_baseline(case)
                self.assertEqual(actual["verification_order"], ["first", "second", "third"])
                self.assertEqual(semantic_choice(actual), (None, "no_verified_pass"))

    def test_timeout_is_retried_and_a_later_pass_can_be_reused(self):
        case = group([
            row("timeout", "same", "timeout"),
            row("verified", "same", "pass"),
            row("repeat", "same", "pass"),
        ])
        _, actual = self.assert_equivalent_to_baseline(case)
        self.assertEqual(actual["verification_order"], ["timeout", "verified"])
        self.assertEqual(actual["decision"]["candidate_id"], "verified")
        self.assertIn("verified", actual["decision"]["reason"])

    def test_only_pass_is_reusable_by_default(self):
        for status in ("pass", "compile_fail", "functional_fail"):
            with self.subTest(status=status):
                case = group([
                    row("source", "same", status),
                    row("duplicate", "same", status),
                    row("last", "same", status),
                ])
                _, actual = self.assert_equivalent_to_baseline(case)
                self.assertEqual(actual["verification_requests"], 1 if status == "pass" else 3)

    def test_conclusive_caching_is_an_explicit_experimental_mode(self):
        document = json.loads(PUBLIC_RECORDS.read_text(encoding="utf-8"))
        actual = replay.summarize([replay.evaluate(case, my_method.choose_conclusive)
                                   for case in document["groups"]])
        self.assertEqual(actual["verification_requests"], 20)
        self.assertEqual(actual["accepted"], 4)
        self.assertEqual(actual["false_accept"], 0)
        self.assertEqual(actual["lost_pass"], 0)

    def test_same_rtl_with_different_test_or_configuration_is_not_reused(self):
        case = group([
            row("other-tests", "same", "pass", tests="other-tests"),
            row("other-config", "same", "pass", config="other-config"),
            row("required-failure", "same", "functional_fail"),
        ])
        _, actual = self.assert_equivalent_to_baseline(case)
        self.assertEqual(actual["verification_requests"], 1)
        self.assertEqual(semantic_choice(actual), (None, "no_verified_pass"))
        # Disable the scope gate to separately exercise the complete-identity
        # cache boundary, rather than letting skipped records hide a bad key.
        unfiltered, _ = evaluate_options(case, scope_filter=False)
        self.assertEqual(unfiltered["verification_order"],
                         ["other-tests", "other-config", "required-failure"])
        self.assertEqual(semantic_choice(unfiltered), (None, "no_verified_pass"))

    def test_same_scope_with_different_rtl_is_not_reused(self):
        case = group([
            row("good", "good", "pass"),
            row("different", "bad", "functional_fail"),
            row("another", "broken", "compile_fail"),
        ])
        _, actual = self.assert_equivalent_to_baseline(case)
        self.assertEqual(actual["verification_requests"], 3)
        self.assertEqual(actual["decision"]["candidate_id"], "good")

    def test_out_of_scope_candidates_are_skipped_before_verification(self):
        case = group([
            row("other-tests", "one", "pass", tests="other-tests"),
            row("other-config", "two", "pass", config="other-config"),
            row("required", "three", "pass"),
        ])
        _, actual = self.assert_equivalent_to_baseline(case)
        self.assertEqual(actual["verification_order"], ["required"])

    def test_latest_passing_identity_uses_actually_verified_receipt_source(self):
        case = group([
            row("first", "good", "pass"),
            row("second", "other", "pass"),
            row("latest", "good", "pass"),
        ])
        _, actual = self.assert_equivalent_to_baseline(case)
        self.assertEqual(actual["decision"]["candidate_id"], "first")
        self.assertEqual(actual["verification_order"], ["first", "second"])
        self.assertIn("first", actual["decision"]["reason"])

    def test_self_constructed_failure_then_same_identity_pass_is_retried(self):
        case = group([
            row("failed", "same", "functional_fail"),
            row("later-pass", "same", "pass"),
            row("unrelated", "other", "compile_fail"),
        ])
        actual = replay.evaluate(case, my_method.choose)
        self.assertEqual(actual["verification_order"], ["failed", "later-pass", "unrelated"])
        self.assertEqual(actual["decision"]["candidate_id"], "later-pass")
        self.assertTrue(actual["accepted"])
        self.assertFalse(actual["false_accept"])
        self.assertFalse(actual["lost_pass"])

    def test_self_constructed_pass_then_indeterminate_or_failure_keeps_real_source(self):
        for later_status in ("timeout", "missing_log", "tool_error", "functional_fail", "compile_fail"):
            with self.subTest(later_status=later_status):
                case = group([
                    row("confirmed", "same", "pass"),
                    row("later-copy", "same", later_status),
                    row("unrelated", "other", "compile_fail"),
                ])
                actual = replay.evaluate(case, my_method.choose)
                self.assertEqual(actual["decision"]["candidate_id"], "confirmed")
                self.assertEqual(actual["verification_order"], ["confirmed", "unrelated"])
                self.assertTrue(actual["accepted"])
                self.assertFalse(actual["false_accept"])
                self.assertFalse(actual["lost_pass"])

    def test_experimental_failure_cache_exposes_its_declared_stability_limit(self):
        case = group([
            row("failed", "same", "functional_fail"),
            row("later-pass", "same", "pass"),
            row("unrelated", "other", "compile_fail"),
        ])
        experimental = replay.evaluate(case, my_method.choose_conclusive)
        default = replay.evaluate(case, my_method.choose)
        self.assertTrue(experimental["lost_pass"])
        self.assertFalse(default["lost_pass"])

    def test_each_call_has_a_fresh_cache(self):
        first = replay.evaluate(group([row("one", "same", "pass")]), my_method.choose)
        second = replay.evaluate(group([row("one", "same", "functional_fail")]), my_method.choose)
        self.assertTrue(first["accepted"])
        self.assertEqual(first["verification_requests"], 1)
        self.assertEqual(semantic_choice(second), (None, "no_verified_pass"))
        self.assertEqual(second["verification_requests"], 1)

    def test_requests_and_required_are_not_modified(self):
        case = group([
            row("one", "same", "pass"),
            row("two", "same", "pass"),
            row("three", "different", "timeout"),
        ])
        visible = [{k: r[k] for k in ("candidate_id", *replay.IDENTITY)} for r in case["candidates"]]
        required = deepcopy(case["required"])
        original = deepcopy((visible, required))
        statuses = {r["candidate_id"]: r["status"] for r in case["candidates"]}
        my_method.choose(visible, required, statuses.__getitem__)
        self.assertEqual((visible, required), original)

    def test_verdicts_are_obtained_only_from_the_callback(self):
        class VisibleOnly(dict):
            def __getitem__(self, key):
                if key not in {"candidate_id", *replay.IDENTITY}:
                    raise AssertionError(f"unexpected request field: {key}")
                return super().__getitem__(key)

        record = row("one", "same", "pass")
        visible = VisibleOnly({k: record[k] for k in ("candidate_id", *replay.IDENTITY)})
        called = []

        def verify(candidate_id):
            called.append(candidate_id)
            return "functional_fail"

        choice = my_method.choose([visible], group([])["required"], verify)
        self.assertEqual(called, ["one"])
        self.assertEqual((choice["candidate_id"], choice["status"]), (None, "no_verified_pass"))

    def test_uncached_ablation_matches_official_baseline_on_all_public_groups(self):
        document = json.loads(PUBLIC_RECORDS.read_text(encoding="utf-8"))
        for case in document["groups"]:
            with self.subTest(group=case["group_id"]):
                reference = replay.evaluate(case, replay.latest_verified)
                ablation = replay.evaluate(case, my_method.choose_uncached)
                self.assertEqual(semantic_choice(ablation), semantic_choice(reference))
                self.assertEqual(ablation["verification_order"], reference["verification_order"])
                self.assertEqual(ablation["repeated_identity_requests"], reference["repeated_identity_requests"])

    def test_explicit_options_can_disable_cache_without_reading_a_file(self):
        case = group([
            row("one", "same", "pass"),
            row("two", "same", "pass"),
            row("three", "other", "functional_fail"),
        ])

        def disabled(requests, required, verify):
            return my_method.choose_with_options(requests, required, verify, cache_enabled=False)

        actual = replay.evaluate(case, disabled)
        self.assertEqual(actual["verification_requests"], 3)
        self.assertEqual(actual["decision"]["candidate_id"], "two")

    def test_public_scope_and_pass_cache_ablation_counts(self):
        document = json.loads(PUBLIC_RECORDS.read_text(encoding="utf-8"))
        expected_calls = {(False, False): 25, (False, True): 23,
                          (True, False): 22, (True, True): 20}
        for (scope_filter, cache_enabled), count in expected_calls.items():
            with self.subTest(scope=scope_filter, cache=cache_enabled):
                results = [evaluate_options(case, scope_filter=scope_filter,
                                             cache_enabled=cache_enabled)[0]
                           for case in document["groups"]]
                summary = replay.summarize(results)
                self.assertEqual(summary["verification_requests"], count)
                self.assertEqual(summary["accepted"], 4)
                self.assertEqual(summary["false_accept"], 0)
                self.assertEqual(summary["lost_pass"], 0)

    def test_zero_budget_never_infers_an_unverified_pass(self):
        case = group([row("outside", "a", "pass", tests="other"),
                      row("unverified", "b", "pass")])
        for policy in ("fifo", "reserve_novel"):
            with self.subTest(policy=policy):
                actual, events = evaluate_options(case, max_verifications=0, retry_policy=policy)
                self.assertEqual(semantic_choice(actual), (None, "no_verified_pass"))
                self.assertEqual(actual["verification_order"], [])
                self.assertFalse(actual["false_accept"])
                self.assertEqual([e["action"] for e in events], ["scope_skip", "budget_skip"])
                self.assertTrue(all(e["spent"] == 0 and e["status"] is None for e in events))

    def test_budget_exhaustion_still_processes_later_pass_cache_hits(self):
        case = group([row("source", "a", "pass"), row("unverified", "b", "pass"),
                      row("late-copy", "a", "timeout")])
        for policy in ("fifo", "reserve_novel"):
            actual, events = evaluate_options(case, max_verifications=1, retry_policy=policy)
            self.assertEqual(actual["verification_order"], ["source"])
            self.assertEqual(semantic_choice(actual), ("source", "pass"))
            self.assertTrue(actual["accepted"])
            self.assertEqual([e["action"] for e in events], ["verify", "budget_skip", "cache_hit"])
            self.assertEqual(events[-1]["receipt_source"], "source")
            self.assertEqual(events[-1]["status"], "pass")
            self.assertEqual(events[-1]["spent"], 1)

    def test_fifo_follows_admitted_prefix_with_same_budget(self):
        case = group([row("outside", "other", "pass", tests="other"),
                      row("first", "a", "functional_fail"),
                      row("retry", "a", "functional_fail"), row("later-pass", "b", "pass")])
        actual, events = evaluate_options(case, max_verifications=2, retry_policy="fifo")
        self.assertEqual(actual["verification_order"], ["first", "retry"])
        self.assertEqual(semantic_choice(actual), (None, "no_verified_pass"))
        self.assertEqual(events[-1]["action"], "budget_skip")
        self.assertTrue(all(e["future_novel"] is None for e in events))

    def test_novel_reservation_can_reach_a_later_pass_at_equal_budget(self):
        case = group([row("first", "a", "functional_fail"),
                      row("retry", "a", "functional_fail"),
                      row("novel-fail", "b", "compile_fail"), row("novel-pass", "c", "pass")])
        fifo, _ = evaluate_options(case, max_verifications=3, retry_policy="fifo")
        reserved, events = evaluate_options(case, max_verifications=3, retry_policy="reserve_novel")
        self.assertEqual(fifo["verification_order"], ["first", "retry", "novel-fail"])
        self.assertEqual(reserved["verification_order"], ["first", "novel-fail", "novel-pass"])
        self.assertEqual(fifo["verification_requests"], reserved["verification_requests"])
        self.assertFalse(fifo["accepted"])
        self.assertTrue(reserved["accepted"])
        self.assertEqual(events[1]["action"], "reserve_skip")
        self.assertEqual(events[1]["future_novel"], 2)
        self.assertIsNone(events[1]["status"])

    def test_novel_reservation_can_lose_a_recovering_duplicate(self):
        for failure in ("compile_fail", "functional_fail", "timeout", "missing_log", "tool_error"):
            with self.subTest(initial=failure):
                case = group([row("first", "a", failure), row("recovered", "a", "pass"),
                              row("novel-fail", "b", "functional_fail")])
                fifo, _ = evaluate_options(case, max_verifications=2, retry_policy="fifo")
                reserved, events = evaluate_options(case, max_verifications=2, retry_policy="reserve_novel")
                self.assertEqual(fifo["verification_requests"], reserved["verification_requests"])
                self.assertTrue(fifo["accepted"])
                self.assertTrue(reserved["lost_pass"])
                self.assertFalse(reserved["false_accept"])
                self.assertEqual(events[1]["action"], "reserve_skip")

    def test_reservation_counts_distinct_future_identities_not_occurrences(self):
        case = group([row("first", "a", "functional_fail"), row("retry", "a", "functional_fail"),
                      row("next", "b", "functional_fail"), row("next-copy", "b", "functional_fail"),
                      row("pass", "c", "pass")])
        actual, events = evaluate_options(case, max_verifications=3, retry_policy="reserve_novel")
        self.assertEqual(actual["verification_order"], ["first", "next", "pass"])
        self.assertTrue(actual["accepted"])
        self.assertEqual([(e["candidate_id"], e["future_novel"]) for e in events
                          if e["action"] == "reserve_skip"], [("retry", 2), ("next-copy", 1)])

    def test_reservation_does_not_reserve_out_of_scope_identities(self):
        case = group([row("first", "a", "timeout"), row("recovered", "a", "pass"),
                      row("outside", "b", "pass", config="other")])
        actual, events = evaluate_options(case, max_verifications=2, retry_policy="reserve_novel")
        self.assertEqual(actual["verification_order"], ["first", "recovered"])
        self.assertTrue(actual["accepted"])
        self.assertEqual(events[1]["future_novel"], 0)
        self.assertEqual(events[-1]["action"], "scope_skip")

    def test_failed_or_unknown_identity_is_retried_when_no_novel_slot_is_needed(self):
        for status in sorted(replay.STATUSES - {"pass"}):
            case = group([row("first", "same", status), row("recovered", "same", "pass"),
                          row("copy", "same", "pass")])
            actual, events = evaluate_options(case, max_verifications=2, retry_policy="reserve_novel")
            self.assertEqual(actual["verification_order"], ["first", "recovered"])
            self.assertTrue(actual["accepted"])
            self.assertEqual(events[-1]["action"], "cache_hit")

    def test_fifo_and_unlimited_default_do_not_require_a_metadata_prepass(self):
        case = group([row("first", "one", "pass"), row("second", "two", "functional_fail")])

        class SinglePass:
            def __init__(self, rows):
                self.rows, self.used = rows, False

            def __iter__(self):
                if self.used:
                    raise AssertionError("stream was traversed more than once")
                self.used = True
                return iter(self.rows)

        for options in ({"max_verifications": 2, "retry_policy": "fifo"}, {}):
            requests = [{k: r[k] for k in ("candidate_id", *replay.IDENTITY)} for r in case["candidates"]]
            statuses = {r["candidate_id"]: r["status"] for r in case["candidates"]}
            choice = my_method.choose_with_options(SinglePass(requests), case["required"],
                                                   statuses.__getitem__, **options)
            self.assertEqual((choice["candidate_id"], choice["status"]), ("first", "pass"))

    def test_observer_events_are_serializable_and_account_for_actual_calls(self):
        case = group([row("outside", "other", "pass", tests="other"),
                      row("source", "a", "pass"), row("copy", "a", "pass"),
                      row("skipped", "b", "pass")])
        actual, events = evaluate_options(case, max_verifications=1)
        self.assertEqual(json.loads(json.dumps(events)), events)
        self.assertEqual([e["action"] for e in events], ["scope_skip", "verify", "cache_hit", "budget_skip"])
        self.assertEqual([e["candidate_id"] for e in events if e["action"] == "verify"],
                         actual["verification_order"])
        self.assertEqual([e["spent"] for e in events], [0, 1, 1, 1])
        self.assertEqual(events[1]["receipt_source"], "source")
        self.assertEqual(events[2]["receipt_source"], "source")
        self.assertEqual(events[1]["identity"], events[2]["identity"])

    def test_adjacent_config_changes_real_decisions_without_reimporting(self):
        case = group([row("outside", "other", "pass", tests="other"),
                      row("source", "same", "pass"), row("copy", "same", "pass")])
        with tempfile.TemporaryDirectory() as directory:
            module = isolated_method(directory)
            path = Path(directory) / "student_config.json"
            settings = {"schema_version": 2, "scope_filter": False, "cache_enabled": False}
            path.write_text(json.dumps(settings), encoding="utf-8")
            uncached = replay.evaluate(case, module.choose)
            self.assertEqual(uncached["verification_order"], ["outside", "source", "copy"])
            self.assertEqual(uncached["decision"]["candidate_id"], "copy")
            path.write_text('{"schema_version": 2}', encoding="utf-8")
            default = replay.evaluate(case, module.choose)
            self.assertEqual(default["verification_order"], ["source"])
            self.assertEqual(default["decision"]["candidate_id"], "source")
            path.write_text('{"schema_version": 2, "max_verifications": 0}', encoding="utf-8")
            capped = replay.evaluate(case, module.choose)
            self.assertEqual(capped["verification_order"], [])
            self.assertEqual(semantic_choice(capped), (None, "no_verified_pass"))

    def test_config_path_is_module_adjacent_and_missing_file_supports_standalone(self):
        case = group([row("source", "same", "pass"), row("copy", "same", "pass")])
        with tempfile.TemporaryDirectory() as module_dir, tempfile.TemporaryDirectory() as other_dir:
            module = isolated_method(module_dir)
            # A conflicting cwd configuration must not affect the module.
            (Path(other_dir) / "student_config.json").write_text(
                '{"schema_version": 2, "max_verifications": 0}', encoding="utf-8")
            previous_cwd = Path.cwd()
            try:
                os.chdir(other_dir)
                absent = replay.evaluate(case, module.choose)
                (Path(module_dir) / "student_config.json").write_text(
                    '{"schema_version": 2, "cache_enabled": false}', encoding="utf-8")
                adjacent = replay.evaluate(case, module.choose)
            finally:
                os.chdir(previous_cwd)
            self.assertEqual(absent["verification_order"], ["source"])
            self.assertEqual(adjacent["verification_order"], ["source", "copy"])

    def test_config_rejects_unknown_duplicate_missing_version_and_invalid_types(self):
        invalid = [
            '{}', '[]', 'null', '{',
            '{"schema_version": 1}', '{"schema_version": true}', '{"schema_version": 2.0}',
            '{"schema_version": 2, "unexpected": true}',
            '{"schema_version": 2, "cache_enabled": true, "cache_enabled": false}',
            '{"schema_version": 2, "scope_filter": 1}',
            '{"schema_version": 2, "cache_enabled": "false"}',
            '{"schema_version": 2, "cache_failures": null}',
            '{"schema_version": 2, "max_verifications": true}',
            '{"schema_version": 2, "max_verifications": -1}',
            '{"schema_version": 2, "max_verifications": 1.0}',
            '{"schema_version": 2, "max_verifications": NaN}',
            '{"schema_version": 2, "retry_policy": "unknown"}',
            '{"schema_version": 2, "retry_policy": []}',
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "student_config.json"
            for content in invalid:
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        my_method.load_config(path)

    def test_invalid_adjacent_config_fails_before_any_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            module = isolated_method(directory)
            (Path(directory) / "student_config.json").write_text(
                '{"schema_version": 2, "max_verifications": "0"}', encoding="utf-8")
            calls = []
            with self.assertRaises(ValueError):
                module.choose([], group([])["required"], calls.append)
            self.assertEqual(calls, [])

    def test_explicit_options_do_not_read_config_and_are_validated_before_callback(self):
        case = group([row("source", "one", "pass")])
        with patch.object(my_method, "load_config", side_effect=AssertionError("unexpected config read")):
            actual, _ = evaluate_options(case)
            self.assertTrue(actual["accepted"])
        invalid = [
            {"scope_filter": 1}, {"cache_enabled": None}, {"cache_failures": "false"},
            {"max_verifications": True}, {"max_verifications": -1}, {"max_verifications": 1.0},
            {"retry_policy": "unknown"}, {"observer": []},
        ]
        for options in invalid:
            with self.subTest(options=options):
                calls = []
                with self.assertRaises(ValueError):
                    my_method.choose_with_options([], case["required"], calls.append, **options)
                self.assertEqual(calls, [])

    def test_budgeted_generated_sequences_obey_caps_order_and_receipt_provenance(self):
        rng = random.Random(2026121402)
        statuses = sorted(replay.STATUSES)
        for example in range(120):
            rows = [row(f"candidate-{i}", rng.randrange(5), rng.choice(statuses),
                        tests=rng.choice(("tests", "other-tests")))
                    for i in range(rng.randrange(1, 25))]
            case = group(rows)
            for policy in ("fifo", "reserve_novel"):
                budget = rng.randrange(6)
                with self.subTest(example=example, policy=policy, budget=budget):
                    actual, events = evaluate_options(case, max_verifications=budget, retry_policy=policy)
                    self.assertNotEqual(actual["decision"]["status"], "strategy_error")
                    self.assertLessEqual(actual["verification_requests"], budget)
                    self.assertFalse(actual["false_accept"])
                    positions = {r["candidate_id"]: i for i, r in enumerate(rows)}
                    indices = [positions[cid] for cid in actual["verification_order"]]
                    self.assertEqual(indices, sorted(indices))
                    verify_events = [e for e in events if e["action"] == "verify"]
                    self.assertEqual(len(verify_events), actual["verification_requests"])
                    self.assertEqual([e["spent"] for e in verify_events], list(range(1, len(verify_events) + 1)))
                    if actual["decision"]["status"] == "pass":
                        cid = actual["decision"]["candidate_id"]
                        self.assertTrue(any(e["candidate_id"] == cid and e["status"] == "pass"
                                            and e["in_scope"] for e in verify_events))

    def test_generated_identity_consistent_sequences_preserve_semantics(self):
        rng = random.Random(20261214)
        all_statuses = sorted(replay.STATUSES)
        strict_reductions = 0
        for example in range(400):
            pool = [
                (f"rtl-{i}", rng.choice(("tests", "alternate-tests")),
                 rng.choice(("config", "alternate-config")))
                for i in range(rng.randint(1, 9))
            ]
            verdicts = {identity: rng.choice(all_statuses) for identity in pool}
            rows = []
            for index in range(rng.randint(0, 60)):
                rtl, tests, config = rng.choice(pool)
                rows.append(row(f"candidate-{index}", rtl, verdicts[(rtl, tests, config)], tests, config))
            with self.subTest(example=example, candidates=len(rows)):
                reference, actual = self.assert_equivalent_to_baseline(group(rows))
                self.assertFalse(actual["false_accept"])
                self.assertFalse(actual["lost_pass"])
                strict_reductions += actual["verification_requests"] < reference["verification_requests"]
        self.assertGreater(strict_reductions, 0)


if __name__ == "__main__":
    unittest.main()
