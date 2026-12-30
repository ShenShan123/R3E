"""Exercise the policy directly through the pinned course scorer."""

from functools import partial
from hashlib import sha256
from pathlib import Path
import unittest

from benchmark_replay import load_scorer
from export_evidence import read_json
from my_method import choose, choose_with_policy


ROOT = Path(__file__).resolve().parents[1]
COURSE = ROOT / "reference"
if not (COURSE / "replay.py").is_file():
    COURSE = ROOT.parent
REPLAY = load_scorer(COURSE / "replay.py")


class OfficialScorerTests(unittest.TestCase):
    def test_public_groups_meet_the_form_c_improvement_requirements(self):
        records = read_json(COURSE / "fixtures" / "records.json")
        REPLAY.validate_records(records)
        groups = records["groups"]
        baseline = REPLAY.summarize([REPLAY.evaluate(group, REPLAY.latest_verified) for group in groups])
        improved = REPLAY.summarize([REPLAY.evaluate(group, choose) for group in groups])
        self.assertEqual((baseline["groups"], baseline["verification_requests"]), (7, 25))
        self.assertEqual(improved["verification_requests"], 17)
        self.assertEqual(improved["repeated_identity_requests"], 0)
        self.assertEqual(improved["accepted"], baseline["accepted"])
        for metric in ("false_accept", "lost_pass", "strategy_errors"):
            self.assertEqual(improved[metric], 0)

    def test_fixed_budget_three_preserves_more_passing_groups_than_baseline(self):
        records = read_json(COURSE / "fixtures" / "records.json")
        groups = records["groups"]
        baseline_b3 = partial(
            choose_with_policy,
            skip_out_of_scope=False,
            reuse_results=False,
            failure_cache="never",
            max_verifications=3,
            budget_policy="fifo",
        )
        guarded_b3 = partial(
            choose_with_policy,
            skip_out_of_scope=True,
            reuse_results=True,
            failure_cache="guarded",
            max_verifications=3,
            budget_policy="reserve_novel",
        )
        base_sum = REPLAY.summarize([REPLAY.evaluate(g, baseline_b3) for g in groups])
        imp_sum = REPLAY.summarize([REPLAY.evaluate(g, guarded_b3) for g in groups])
        self.assertEqual(base_sum["accepted"], 3)
        self.assertEqual(imp_sum["accepted"], 4)
        self.assertEqual(imp_sum["false_accept"], 0)
        self.assertEqual(imp_sum["lost_pass"], 0)

    def test_unknown_retries_then_verified_pass_is_reused_by_scorer(self):
        fingerprints = {f"{field}_sha256": sha256(field.encode()).hexdigest()
                        for field in ("rtl", "tests", "config")}
        candidates = [
            {"candidate_id": cid, "status": verdict, **fingerprints}
            for cid, verdict in (("first", "timeout"), ("retry", "missing_log"),
                                 ("evidence", "pass"), ("repeat", "pass"))
        ]
        group = {"group_id": "constructed_unknown_retry_then_pass", "origin": "synthetic",
                 "required": {k: fingerprints[k] for k in ("tests_sha256", "config_sha256")},
                 "candidates": candidates}
        REPLAY.validate_records({"schema_version": 1, "groups": [group]})
        result = REPLAY.evaluate(group, choose)
        totals = REPLAY.summarize([result])
        self.assertEqual(result["verification_order"], ["first", "retry", "evidence"])
        self.assertEqual(result["decision"]["candidate_id"], "evidence")
        self.assertEqual(result["decision"]["status"], "pass")
        self.assertIn("repeat reused the result of evidence", result["decision"]["reason"])
        for metric in ("false_accept", "lost_pass", "strategy_errors"):
            self.assertEqual(totals[metric], 0)
