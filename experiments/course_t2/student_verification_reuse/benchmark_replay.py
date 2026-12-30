"""Measure official in-memory policy replay timing across repeated rounds."""

from functools import partial
import importlib.util
from statistics import median
import sys

from export_evidence import write_csv
from my_method import choose, choose_with_policy
from no_reuse import choose as choose_no_reuse


def load_scorer(path):
    spec = importlib.util.spec_from_file_location("course_t2_official_replay", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"Expected a Python scorer module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def quartiles(values):
    ordered = sorted(values)
    mid = len(ordered) // 2
    lower = ordered[:mid]
    upper = ordered[mid + (len(ordered) % 2) :]
    q1, q3 = median(lower), median(upper)
    return median(ordered), q1, q3, q3 - q1


def benchmark_replay(replay_path, records, out_dir, *, warmup=10, repeats=100):
    scorer = load_scorer(replay_path)
    groups = records["groups"]
    strategies = (
        ("latest_verified", scorer.latest_verified),
        ("student", choose),
        ("guarded_tiered", partial(choose_with_policy, skip_out_of_scope=True, reuse_results=True, failure_cache="guarded")),
        ("reuse_disabled", choose_no_reuse),
    )

    for _ in range(warmup):
        for _, strategy in strategies:
            for group in groups:
                scorer.evaluate(group, strategy)

    samples = []
    buckets = {(scope, name): [] for scope in ("all", "tool", "synthetic") for name, _ in strategies}
    for round_index in range(1, repeats + 1):
        shift = (round_index - 1) % len(strategies)
        ordered = strategies[shift:] + strategies[:shift]
        for name, strategy in ordered:
            rows = [scorer.evaluate(group, strategy) for group in groups]
            totals = {
                "all": sum(row["policy_replay_ns"] for row in rows),
                "tool": sum(row["policy_replay_ns"] for row in rows if row["origin"] == "tool"),
                "synthetic": sum(row["policy_replay_ns"] for row in rows if row["origin"] == "synthetic"),
            }
            for scope, total_ns in totals.items():
                buckets[(scope, name)].append(total_ns)
            samples.append((round_index, name, totals["all"], totals["tool"], totals["synthetic"]))

    write_csv(
        out_dir / "replay_timing_samples.csv",
        ("round", "method", "all_ns", "tool_ns", "synthetic_ns"),
        samples,
    )
    summary = []
    for scope in ("all", "tool", "synthetic"):
        for name, _ in strategies:
            med, q1, q3, iqr = quartiles(buckets[(scope, name)])
            summary.append((scope, name, repeats, round(med, 1), round(q1, 1), round(q3, 1), round(iqr, 1)))
    write_csv(
        out_dir / "replay_timing_summary.csv",
        ("scope", "method", "repeats", "median_ns", "q1_ns", "q3_ns", "iqr_ns"),
        summary,
    )
    return summary
