"""Recompute the result tables from the saved replay JSON files (standard library only)."""

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
METRICS = (
    "groups",
    "groups_with_verified_pass_available",
    "accepted",
    "false_accept",
    "lost_pass",
    "verification_requests",
    "repeated_identity_requests",
    "strategy_errors",
)


def load(name):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


def main():
    baseline_doc = load("baseline_summary.json")
    compare_doc = load("compare_summary.json")
    ablation_docs = {
        "ablation_no_reuse": load("ablation_no_reuse_summary.json"),
        "ablation_no_scope_skip": load("ablation_no_scope_skip_summary.json"),
        "ablation_both_off": load("ablation_both_off_summary.json"),
    }

    rows = [{
        "configuration": "course_baseline_latest_verified",
        **{key: baseline_doc["results"]["latest_verified"][key] for key in METRICS},
    }]
    for name, reuse, skip in (
        ("ablation_both_off", "0", "0"),
        ("ablation_no_reuse", "0", "1"),
        ("ablation_no_scope_skip", "1", "0"),
    ):
        result = ablation_docs[name]["results"]["student"]
        rows.append({"configuration": name, "T2_REUSE_CONCLUSIVE": reuse,
                     "T2_SKIP_OUT_OF_SCOPE": skip,
                     **{key: result[key] for key in METRICS}})
    rows.append({"configuration": "improved_default", "T2_REUSE_CONCLUSIVE": "1",
                 "T2_SKIP_OUT_OF_SCOPE": "1",
                 **{key: compare_doc["results"]["student"][key] for key in METRICS}})

    with (EVIDENCE / "ablation_table.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[-1]))
        writer.writeheader()
        writer.writerows(rows)

    per_group = load("compare_per_group.json")
    baseline = {row["group_id"]: row for row in per_group["latest_verified"]}
    with (EVIDENCE / "per_group_table.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["group_id", "origin", "eligible_passing_candidates",
                         "baseline_candidate", "baseline_requests",
                         "student_candidate", "student_status", "student_requests",
                         "accepted", "false_accept", "lost_pass"])
        for student in per_group["student"]:
            base = baseline[student["group_id"]]
            writer.writerow([
                student["group_id"], student["origin"],
                ";".join(base["eligible_passing_candidates"]),
                base["decision"]["candidate_id"], base["verification_requests"],
                student["decision"]["candidate_id"], student["decision"]["status"],
                student["verification_requests"], student["accepted"],
                student["false_accept"], student["lost_pass"],
            ])

    base = compare_doc["results"]["latest_verified"]
    student = compare_doc["results"]["student"]
    comparison = compare_doc["comparison"]
    assert student["accepted"] >= base["accepted"]
    assert student["false_accept"] == 0
    assert student["lost_pass"] == 0
    assert student["strategy_errors"] == 0
    assert student["verification_requests"] < base["verification_requests"]
    assert comparison["meets_course_improvement"] is True

    print("configuration | accepted | false_accept | lost_pass | requests | repeated | errors")
    for row in rows:
        print("{configuration} | {accepted} | {false_accept} | {lost_pass} | "
              "{verification_requests} | {repeated_identity_requests} | {strategy_errors}".format(**row))
    print("estimated_requests_avoided =", comparison["estimated_requests_avoided"])
    print("checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
