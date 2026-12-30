"""Rebuild written-review exhibits from the official scorer outputs."""

import csv
import json


METRICS = (
    "groups", "groups_with_verified_pass_available", "accepted", "false_accept",
    "lost_pass", "verification_requests", "repeated_identity_requests",
    "policy_replay_ns", "strategy_errors",
)
IDENTITY = ("rtl_sha256", "tests_sha256", "config_sha256")
CONCLUSIVE_VERDICTS = frozenset({"pass", "compile_fail", "functional_fail"})


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        writer.writerows(rows)


def check_control(directory, baseline_name, compared, compared_rows):
    baseline = read_json(directory / "baseline" / "summary.json")["results"][baseline_name]
    disabled = read_json(directory / "reuse_disabled" / "summary.json")["results"]["student"]
    for metric in METRICS:
        if metric == "policy_replay_ns":
            continue
        if baseline[metric] != compared[metric] or baseline[metric] != disabled[metric]:
            raise ValueError(f"The standalone, paired or reuse-disabled baseline differs on {metric}")

    disabled_rows = read_json(directory / "reuse_disabled" / "per_group.json")["student"]
    for official, fresh in zip(compared_rows, disabled_rows, strict=True):
        if official["group_id"] != fresh["group_id"] or any(
            official["decision"][key] != fresh["decision"][key] for key in ("candidate_id", "status")
        ) or official["verification_order"] != fresh["verification_order"]:
            raise ValueError(f"Reuse-disabled control changed behavior for {official['group_id']}")


def candidate_trace(groups, strategy_rows):
    """Reconstruct each decision from observed callbacks and prior verdicts."""
    for group, scored in zip(groups, strategy_rows, strict=True):
        if group["group_id"] != scored["group_id"]:
            raise ValueError("The official scorer and fixture orders differ")
        emitted = scored["verification_order"]
        if len(set(emitted)) != len(emitted):
            raise ValueError(f"Repeated candidate ID in callbacks for {group['group_id']}")
        receipts = {}
        required = tuple(group["required"][key] for key in IDENTITY[1:])
        witness = None
        observed = []
        for index, candidate in enumerate(group["candidates"], 1):
            cid = candidate["candidate_id"]
            key = tuple(candidate[field] for field in IDENTITY)
            in_scope = key[1:] == required
            if cid in emitted:
                observed.append(cid)
                action, source, verdict = "verified", cid, candidate["status"]
                if verdict in CONCLUSIVE_VERDICTS:
                    receipts[key] = (source, verdict)
            elif not in_scope:
                action, source, verdict = "skipped_out_of_scope", "", "out_of_scope_skipped"
            else:
                action = "reused"
                if key not in receipts:
                    raise ValueError(f"Missing prior conclusive evidence for {group['group_id']}/{cid}")
                source, verdict = receipts[key]
            if in_scope and verdict == "pass":
                witness = source
            yield (group["group_id"], group["origin"], index, cid, *key, action, source,
                   verdict, candidate["status"], in_scope, witness)
        if observed != emitted or witness != scored["decision"]["candidate_id"]:
            raise ValueError(f"The reconstructed trace differs from the scorer for {group['group_id']}")


def teacher_stage_costs(tool_runs, baseline_rows, strategy_rows):
    """Project omitted tool time using the teacher's frozen measurements only."""
    measurements = {(run["group_id"], run["candidate_id"]): run["stages"]
                    for run in tool_runs["runs"]}
    for official, reuse in zip(baseline_rows, strategy_rows, strict=True):
        if official["origin"] != "tool":
            continue
        group_id = official["group_id"]
        retained = set(reuse["verification_order"])
        for candidate in official["verification_order"]:
            stages = measurements[(group_id, candidate)]
            compile_ns = sum(stage["elapsed_ns"] for stage in stages if stage["command"][0] == "iverilog")
            simulate_ns = sum(stage["elapsed_ns"] for stage in stages if stage["command"][0] == "vvp")
            omitted = candidate not in retained
            yield (group_id, candidate, omitted, compile_ns, simulate_ns,
                   compile_ns + simulate_ns if omitted else 0)


def export_comparison(directory, records, tool_runs, baseline_name):
    report = read_json(directory / "comparison" / "summary.json")
    rows = read_json(directory / "comparison" / "per_group.json")
    official = rows[baseline_name]
    strategy = rows["student"]
    check_control(directory, baseline_name, report["results"][baseline_name], official)

    write_csv(directory / "summary.csv", ("scope", "method", *METRICS), (
        (scope, name, *(measures[key] for key in METRICS))
        for scope, methods in (("all", report["results"]), *report["by_origin"].items())
        for name, measures in methods.items()
    ))

    fields = ("accepted", "false_accept", "lost_pass", "verification_requests",
              "repeated_identity_requests", "policy_replay_ns")
    write_csv(directory / "per_group.csv",
              ("group_id", "origin", "method", "candidate_id", "status", "reason",
               *fields, "verification_order"), (
        (row["group_id"], row["origin"], name, row["decision"]["candidate_id"],
         row["decision"]["status"], row["decision"]["reason"],
         *(row[key] for key in fields), " | ".join(row["verification_order"]))
        for name, method_rows in ((baseline_name, official), ("student", strategy))
        for row in method_rows
    ))
    write_csv(directory / "candidate_trace.csv",
              ("group_id", "origin", "position", "candidate_id", *IDENTITY,
               "action", "evidence_candidate_id", "verdict_used", "fixture_verdict",
               "within_required_scope", "retained_candidate_id"),
              candidate_trace(records["groups"], strategy))
    write_csv(directory / "teacher_stage_costs.csv",
              ("group_id", "candidate_id", "omitted_by_reuse", "teacher_compile_ns",
               "teacher_simulate_ns", "projected_avoided_ns"),
              teacher_stage_costs(tool_runs, official, strategy))
    return report
