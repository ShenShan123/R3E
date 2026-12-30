"""Run 5-way ablation, fixed-budget comparison, and constructed stress studies."""

from functools import partial
from hashlib import sha256

from benchmark_replay import load_scorer
from export_evidence import write_csv
from my_method import choose_with_policy


ABLATION_MODES = (
    ("baseline_off", dict(skip_out_of_scope=False, reuse_results=False, failure_cache="never")),
    ("scope_only", dict(skip_out_of_scope=True, reuse_results=False, failure_cache="never")),
    ("reuse_only", dict(skip_out_of_scope=False, reuse_results=True, failure_cache="always")),
    ("guarded_tiered", dict(skip_out_of_scope=True, reuse_results=True, failure_cache="guarded")),
    ("strict_full", dict(skip_out_of_scope=True, reuse_results=True, failure_cache="always")),
)

BUDGET_STRATEGIES = (
    ("baseline_fifo", dict(skip_out_of_scope=False, reuse_results=False, failure_cache="never", budget_policy="fifo")),
    ("reuse_only_fifo", dict(skip_out_of_scope=False, reuse_results=True, failure_cache="always", budget_policy="fifo")),
    ("guarded_fifo", dict(skip_out_of_scope=True, reuse_results=True, failure_cache="guarded", budget_policy="fifo")),
    ("guarded_reserve_novel", dict(skip_out_of_scope=True, reuse_results=True, failure_cache="guarded", budget_policy="reserve_novel")),
    ("strict_reserve_novel", dict(skip_out_of_scope=True, reuse_results=True, failure_cache="always", budget_policy="reserve_novel")),
)


def _digest(token):
    return sha256(token.encode("utf-8")).hexdigest()


def _make_group(group_id, specs):
    req_t, req_c = _digest("req_tests"), _digest("req_config")
    candidates = []
    for cid, rtl, tests, cfg, status in specs:
        candidates.append(
            {
                "candidate_id": cid,
                "rtl_sha256": _digest(rtl),
                "tests_sha256": _digest(tests),
                "config_sha256": _digest(cfg),
                "status": status,
            }
        )
    return {
        "group_id": group_id,
        "origin": "synthetic",
        "required": {"tests_sha256": req_t, "config_sha256": req_c},
        "candidates": candidates,
    }


def run_ablation(replay_path, records, out_dir):
    scorer = load_scorer(replay_path)
    groups = records["groups"]
    rows = []
    baseline_req = None
    for mode_name, kwargs in ABLATION_MODES:
        fn = partial(choose_with_policy, **kwargs)
        per_group = [scorer.evaluate(g, fn) for g in groups]
        all_sum = scorer.summarize(per_group)
        tool_sum = scorer.summarize([r for r in per_group if r["origin"] == "tool"])
        syn_sum = scorer.summarize([r for r in per_group if r["origin"] == "synthetic"])
        if baseline_req is None:
            baseline_req = all_sum["verification_requests"]
        saved = baseline_req - all_sum["verification_requests"]
        rows.append(
            (
                mode_name,
                kwargs["skip_out_of_scope"],
                kwargs["reuse_results"],
                kwargs["failure_cache"],
                all_sum["accepted"],
                all_sum["false_accept"],
                all_sum["lost_pass"],
                all_sum["verification_requests"],
                tool_sum["verification_requests"],
                syn_sum["verification_requests"],
                all_sum["repeated_identity_requests"],
                saved,
                round(100.0 * saved / baseline_req, 1),
            )
        )
    write_csv(
        out_dir / "ablation_summary.csv",
        (
            "mode", "skip_out_of_scope", "reuse_results", "failure_cache",
            "accepted", "false_accept", "lost_pass",
            "total_requests", "tool_requests", "synthetic_requests",
            "repeated_identity_requests", "requests_saved", "reduction_pct",
        ),
        rows,
    )
    return rows


def run_budget_comparison(replay_path, records, out_dir):
    scorer = load_scorer(replay_path)
    groups = records["groups"]
    rows = []
    for budget in (1, 2, 3, 4, None):
        budget_label = "unlimited" if budget is None else str(budget)
        for name, kwargs in BUDGET_STRATEGIES:
            fn = partial(choose_with_policy, max_verifications=budget, **kwargs)
            per_group = [scorer.evaluate(g, fn) for g in groups]
            summary = scorer.summarize(per_group)
            rows.append(
                (
                    budget_label,
                    name,
                    summary["accepted"],
                    summary["groups_with_verified_pass_available"],
                    summary["false_accept"],
                    summary["lost_pass"],
                    summary["verification_requests"],
                    summary["repeated_identity_requests"],
                )
            )
    write_csv(
        out_dir / "budget_comparison.csv",
        (
            "budget_per_group", "strategy", "accepted",
            "pass_available", "false_accept", "lost_pass",
            "verification_requests", "repeated_identity_requests",
        ),
        rows,
    )
    return rows


def run_stress_benchmark(replay_path, out_dir):
    """Constructed stress scenarios (explicitly separated from the public 7 groups)."""
    scorer = load_scorer(replay_path)
    scenarios = (
        (
            "flaky_functional_fail_then_pass",
            None,
            _make_group(
                "constructed_flaky_func",
                (
                    ("f1", "rtl_a", "req_tests", "req_config", "functional_fail"),
                    ("f2_pass", "rtl_a", "req_tests", "req_config", "pass"),
                    ("f3_fail", "rtl_b", "req_tests", "req_config", "compile_fail"),
                ),
            ),
        ),
        (
            "budget2_unknown_retry_vs_novel_pass",
            2,
            _make_group(
                "constructed_budget_starvation",
                (
                    ("u1", "rtl_a", "req_tests", "req_config", "timeout"),
                    ("u1_retry", "rtl_a", "req_tests", "req_config", "timeout"),
                    ("novel_pass", "rtl_b", "req_tests", "req_config", "pass"),
                ),
            ),
        ),
        (
            "budget2_oos_flood_then_novel_pass",
            2,
            _make_group(
                "constructed_oos_flood",
                (
                    ("oos1", "rtl_a", "other_tests", "req_config", "pass"),
                    ("oos2", "rtl_b", "req_tests", "other_config", "pass"),
                    ("real_fail", "rtl_c", "req_tests", "req_config", "compile_fail"),
                    ("real_pass", "rtl_d", "req_tests", "req_config", "pass"),
                ),
            ),
        ),
    )

    modes = (
        ("baseline_fifo", dict(skip_out_of_scope=False, reuse_results=False, failure_cache="never", budget_policy="fifo")),
        ("reuse_only_fifo", dict(skip_out_of_scope=False, reuse_results=True, failure_cache="always", budget_policy="fifo")),
        ("guarded_reserve_novel", dict(skip_out_of_scope=True, reuse_results=True, failure_cache="guarded", budget_policy="reserve_novel")),
        ("strict_reserve_novel", dict(skip_out_of_scope=True, reuse_results=True, failure_cache="always", budget_policy="reserve_novel")),
    )

    rows = []
    for scenario_name, budget, group in scenarios:
        scorer.validate_records({"schema_version": 1, "groups": [group]})
        for mode_name, kwargs in modes:
            fn = partial(choose_with_policy, max_verifications=budget, **kwargs)
            res = scorer.evaluate(group, fn)
            rows.append(
                (
                    scenario_name,
                    "unlimited" if budget is None else str(budget),
                    mode_name,
                    res["decision"]["candidate_id"] or "",
                    res["decision"]["status"],
                    int(res["accepted"]),
                    int(res["false_accept"]),
                    int(res["lost_pass"]),
                    res["verification_requests"],
                )
            )
    write_csv(
        out_dir / "stress_benchmark.csv",
        (
            "scenario", "budget", "strategy", "selected_id",
            "status", "accepted", "false_accept", "lost_pass",
            "verification_requests",
        ),
        rows,
    )
    return rows
