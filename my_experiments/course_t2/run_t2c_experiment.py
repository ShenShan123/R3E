"""运行 course_t2 回放、生成逐组统计并重复计时。

输出：
    summary.json / summary.csv
    per_group.json / per_group.csv
    timing.json
可选（传入 --tool-runs）：
    tool_time_analysis.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import platform
import statistics
import sys
from pathlib import Path
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay  # noqa: E402


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_choose(path: Path):
    spec = importlib.util.spec_from_file_location("course_t2_policy", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot import policy file: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.choose


def percentile(values, q):
    ordered = sorted(values)
    if not ordered:
        return None
    idx = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * q))))
    return ordered[idx]


def timing_stats(values):
    return {
        "repeats": len(values),
        "median_ns": statistics.median(values),
        "mean_ns": statistics.fmean(values),
        "min_ns": min(values),
        "p95_ns": percentile(values, 0.95),
        "max_ns": max(values),
    }


def compare_objects(reference: dict, student: dict) -> dict:
    saved = reference["verification_requests"] - student["verification_requests"]
    return {
        "estimated_requests_avoided": saved,
        "meets_course_improvement": (
            student["strategy_errors"] == 0
            and student["false_accept"] == 0
            and student["accepted"] >= reference["accepted"]
            and saved > 0
        ),
    }


def tool_time_analysis(tool_runs_path: Path, baseline_rows, student_rows):
    tool_runs = json.loads(tool_runs_path.read_text())
    elapsed = {}
    for run in tool_runs["runs"]:
        elapsed[(run["group_id"], run["candidate_id"])] = sum(
            stage["elapsed_ns"] for stage in run["stages"]
        )

    baseline_by_group = {row["group_id"]: row for row in baseline_rows}
    student_by_group = {row["group_id"]: row for row in student_rows}
    groups = []
    for group_id in sorted(baseline_by_group):
        if baseline_by_group[group_id]["origin"] != "tool":
            continue
        b_order = baseline_by_group[group_id]["verification_order"]
        s_order = student_by_group[group_id]["verification_order"]
        b_ns = sum(elapsed[(group_id, cid)] for cid in b_order)
        s_ns = sum(elapsed[(group_id, cid)] for cid in s_order)
        groups.append({
            "group_id": group_id,
            "baseline_requests": len(b_order),
            "strategy_requests": len(s_order),
            "baseline_tool_elapsed_ns": b_ns,
            "strategy_tool_elapsed_ns": s_ns,
            "saved_tool_elapsed_ns": b_ns - s_ns,
            "baseline_verification_order": b_order,
            "strategy_verification_order": s_order,
        })
    total_b = sum(g["baseline_tool_elapsed_ns"] for g in groups)
    total_s = sum(g["strategy_tool_elapsed_ns"] for g in groups)
    return {
        "source": str(tool_runs_path),
        "note": "replay of measured per-candidate elapsed_ns from collect.py",
        "tool_config": tool_runs.get("config"),
        "groups": groups,
        "total_baseline_tool_elapsed_ns": total_b,
        "total_strategy_tool_elapsed_ns": total_s,
        "total_saved_tool_elapsed_ns": total_b - total_s,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=HERE / "fixtures/records.json")
    parser.add_argument("--impl", type=Path, default=HERE / "my_method.py")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--timing-repeats", type=int, default=1000)
    parser.add_argument("--tool-runs", type=Path)
    args = parser.parse_args()

    records_path = args.records.resolve()
    impl_path = args.impl.resolve()
    document = json.loads(records_path.read_text())
    replay.validate_records(document)

    choose = load_choose(impl_path)
    strategies = {
        "latest_verified": replay.latest_verified,
        "last_candidate_control": replay.last_candidate,
        "student": choose,
    }
    methods = {
        name: [replay.evaluate(group, strategy) for group in document["groups"]]
        for name, strategy in strategies.items()
    }

    timing = {"baseline": {}, "student": {}}
    for label, strategy, key in (
        ("baseline", replay.latest_verified, "latest_verified"),
        ("student", choose, "student"),
    ):
        for group, row in zip(document["groups"], methods[key]):
            samples = [row["policy_replay_ns"]]
            for _ in range(args.timing_repeats):
                samples.append(replay.evaluate(group, strategy)["policy_replay_ns"])
            timing[label][group["group_id"]] = timing_stats(samples)

    results = {name: replay.summarize(rows) for name, rows in methods.items()}
    by_origin = {
        origin: {
            name: replay.summarize([r for r in rows if r["origin"] == origin])
            for name, rows in methods.items()
        }
        for origin in sorted({g["origin"] for g in document["groups"]})
    }
    comparison = compare_objects(results["latest_verified"], results["student"])
    report = {
        "mode": "record_replay",
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "inputs": {
            "records": str(args.records),
            "records_sha256": sha256_file(records_path),
            "impl": str(args.impl),
            "impl_sha256": sha256_file(impl_path),
        },
        "config": {"timing_repeats": args.timing_repeats},
        "results": results,
        "by_origin": by_origin,
        "comparison": comparison,
    }

    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "summary.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (args.out / "per_group.json").write_text(
        json.dumps(methods, indent=2, ensure_ascii=False) + "\n")
    (args.out / "timing.json").write_text(
        json.dumps(timing, indent=2, ensure_ascii=False) + "\n")

    baseline_rows = methods["latest_verified"]
    student_rows = methods["student"]
    control_rows = methods["last_candidate_control"]
    columns = [
        "group_id", "origin",
        "baseline_decision", "baseline_status", "baseline_accepted",
        "baseline_false_accept", "baseline_lost_pass", "baseline_requests",
        "baseline_repeated", "control_decision", "control_accepted",
        "control_false_accept", "control_lost_pass",
        "student_decision", "student_status", "student_accepted",
        "student_false_accept", "student_lost_pass", "student_requests",
        "student_repeated", "requests_saved",
        "baseline_policy_median_ns", "student_policy_median_ns",
        "student_reason",
    ]
    with (args.out / "per_group.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for b, c, s in zip(baseline_rows, control_rows, student_rows):
            writer.writerow({
                "group_id": b["group_id"],
                "origin": b["origin"],
                "baseline_decision": b["decision"]["candidate_id"],
                "baseline_status": b["decision"]["status"],
                "baseline_accepted": b["accepted"],
                "baseline_false_accept": b["false_accept"],
                "baseline_lost_pass": b["lost_pass"],
                "baseline_requests": b["verification_requests"],
                "baseline_repeated": b["repeated_identity_requests"],
                "control_decision": c["decision"]["candidate_id"],
                "control_accepted": c["accepted"],
                "control_false_accept": c["false_accept"],
                "control_lost_pass": c["lost_pass"],
                "student_decision": s["decision"]["candidate_id"],
                "student_status": s["decision"]["status"],
                "student_accepted": s["accepted"],
                "student_false_accept": s["false_accept"],
                "student_lost_pass": s["lost_pass"],
                "student_requests": s["verification_requests"],
                "student_repeated": s["repeated_identity_requests"],
                "requests_saved": b["verification_requests"] - s["verification_requests"],
                "baseline_policy_median_ns": timing["baseline"][b["group_id"]]["median_ns"],
                "student_policy_median_ns": timing["student"][b["group_id"]]["median_ns"],
                "student_reason": s["decision"]["reason"],
            })

    with (args.out / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow([
            "method", "groups", "groups_with_verified_pass_available",
            "accepted", "false_accept", "lost_pass",
            "verification_requests", "repeated_identity_requests",
            "strategy_errors",
        ])
        for name in ("latest_verified", "last_candidate_control", "student"):
            r = results[name]
            writer.writerow([
                name, r["groups"], r["groups_with_verified_pass_available"],
                r["accepted"], r["false_accept"], r["lost_pass"],
                r["verification_requests"], r["repeated_identity_requests"],
                r["strategy_errors"],
            ])

    if args.tool_runs is not None:
        analysis = tool_time_analysis(args.tool_runs, baseline_rows, student_rows)
        (args.out / "tool_time_analysis.json").write_text(
            json.dumps(analysis, indent=2, ensure_ascii=False) + "\n")
        report["tool_time_analysis"] = {
            "total_baseline_tool_elapsed_ns": analysis["total_baseline_tool_elapsed_ns"],
            "total_strategy_tool_elapsed_ns": analysis["total_strategy_tool_elapsed_ns"],
            "total_saved_tool_elapsed_ns": analysis["total_saved_tool_elapsed_ns"],
            "note": analysis["note"],
        }
        (args.out / "summary.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n")

    print(json.dumps({
        "out": str(args.out),
        "comparison": comparison,
        "results": results,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
