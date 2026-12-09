"""Replay candidate choices with a counted verification callback."""

import argparse
from collections import Counter
import importlib.util
import json
from pathlib import Path
import re
import sys
from time import perf_counter_ns


ROOT = Path(__file__).resolve().parent
STATUSES = {"pass", "compile_fail", "functional_fail", "timeout", "missing_log", "tool_error"}
SCOPE = ("tests_sha256", "config_sha256")
IDENTITY = ("rtl_sha256", *SCOPE)
DIGEST = re.compile(r"[0-9a-f]{64}")


def identity(record, fields):
    return tuple(record[field] for field in fields)


def accepts(record, required):
    return identity(record, SCOPE) == identity(required, SCOPE)


def decide(candidate_id, status, reason):
    return {"candidate_id": candidate_id, "status": status, "reason": reason}


def latest_verified(requests, required, verify):
    best = None
    for request in requests:
        candidate_id = request["candidate_id"]
        status = verify(candidate_id)
        if status == "pass" and accepts(request, required):
            best = candidate_id
    if best is not None:
        return decide(best, "pass", "latest pass under the required tests and configuration")
    return decide(None, "no_verified_pass", "no passing candidate under the required conditions")


def last_candidate(requests, required, verify):
    for request in requests:
        candidate_id = request["candidate_id"]
        status = verify(candidate_id)
    if not accepts(request, required):
        return decide(candidate_id, "out_of_scope", "last candidate verified under different conditions")
    return decide(candidate_id, status, "last candidate with its recorded verdict")


def validate_records(document):
    if document["schema_version"] != 1 or not isinstance(document["groups"], list) or not document["groups"]:
        raise ValueError("expected nonempty schema version 1 records")
    group_ids = set()
    for group in document["groups"]:
        case = group["group_id"]
        if case in group_ids or group["origin"] not in {"tool", "synthetic"}:
            raise ValueError(f"invalid group or duplicate group id: {case}")
        group_ids.add(case)
        if len(group["candidates"]) < 3:
            raise ValueError(f"{case}: expected at least three candidate records")
        ids = set()
        for row in group["candidates"]:
            cid = row["candidate_id"]
            if not isinstance(cid, str) or not cid or cid in ids or row["status"] not in STATUSES:
                raise ValueError(f"{case}: bad candidate id or verification status")
            ids.add(cid)
            if not all(DIGEST.fullmatch(value) for value in identity(row, IDENTITY)):
                raise ValueError(f"{case}: expected SHA-256 identity fields")
        if not all(DIGEST.fullmatch(value) for value in identity(group["required"], SCOPE)):
            raise ValueError(f"{case}: expected required SHA-256 scope fields")


def evaluate(group, choose):
    rows = group["candidates"]
    by_id = {row["candidate_id"]: row for row in rows}
    required = group["required"]
    requests = [{k: row[k] for k in ("candidate_id", *IDENTITY)} for row in rows]
    order = {request["candidate_id"]: index for index, request in enumerate(requests)}
    calls = []
    receipts = {}

    def verify(candidate_id):
        row = by_id[candidate_id]
        if calls and order[candidate_id] < order[calls[-1]]:
            raise ValueError("verification requests must follow the candidate sequence")
        calls.append(candidate_id)
        receipts[identity(row, IDENTITY)] = row["status"]
        return row["status"]

    start = perf_counter_ns()
    try:
        choice = choose(requests, dict(required), verify)
        if not isinstance(choice, dict):
            raise ValueError("strategy must return a decision object")
        cid = choice["candidate_id"]
        if cid is not None and (not isinstance(cid, str) or cid not in by_id):
            raise ValueError("strategy returned an unknown candidate ID")
        allowed = STATUSES | {"no_verified_pass", "out_of_scope"}
        if choice["status"] not in allowed or not isinstance(choice["reason"], str) or not choice["reason"].strip():
            raise ValueError("invalid decision status or reason")
    except Exception as exc:
        choice = decide(None, "strategy_error", f"{type(exc).__name__}: {exc}")
        cid = None
    elapsed = perf_counter_ns() - start
    picked = by_id.get(cid)
    passing = [row["candidate_id"] for row in rows if accepts(row, required) and row["status"] == "pass"]
    claimed = choice["status"] == "pass"
    correct = bool(claimed and cid in passing and receipts.get(identity(picked, IDENTITY)) == "pass")
    repeats = sum(n - 1 for n in Counter(identity(by_id[call], IDENTITY) for call in calls).values())
    return {
        "group_id": group["group_id"], "origin": group["origin"], "decision": choice,
        "selected_recorded_status": picked["status"] if picked else None,
        "eligible_passing_candidates": passing,
        "accepted": correct,
        "false_accept": claimed and not correct,
        "lost_pass": bool(passing) and not correct,
        "verification_requests": len(calls), "repeated_identity_requests": repeats,
        "verification_order": calls, "policy_replay_ns": elapsed,
    }


def summarize(rows):
    result = {"groups": len(rows), "groups_with_verified_pass_available": sum(
        bool(row["eligible_passing_candidates"]) for row in rows)}
    for metric in ("accepted", "false_accept", "lost_pass", "verification_requests",
                   "repeated_identity_requests", "policy_replay_ns"):
        result[metric] = sum(row[metric] for row in rows)
    result["strategy_errors"] = sum(row["decision"]["status"] == "strategy_error" for row in rows)
    return result


def load_method(path):
    spec = importlib.util.spec_from_file_location("course_t2_method", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"expected a Python method file: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    sys.path.insert(0, str(path.resolve().parent))
    spec.loader.exec_module(module)
    return module.choose


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("quickstart", "smoke", "baseline", "compare"))
    parser.add_argument("--records", type=Path, default=ROOT / "fixtures/records.json")
    parser.add_argument("--impl", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if (args.action == "compare") != (args.impl is not None):
        parser.error("compare requires --impl and other commands use the frozen policies")
    record = json.loads(args.records.read_text())
    validate_records(record)
    smoke = args.action in {"quickstart", "smoke"}
    groups = record["groups"][:1] if smoke else record["groups"]
    strategies = {"latest_verified": latest_verified, "last_candidate_control": last_candidate}
    if args.impl is not None:
        if args.impl.suffix != ".py":
            args.impl = args.impl.with_suffix(".py")
        strategies["student"] = load_method(args.impl)
    methods = {name: [evaluate(g, strategy) for g in groups] for name, strategy in strategies.items()}
    report = {
        "mode": "record_replay",
        "results": {name: summarize(rows) for name, rows in methods.items()},
        "by_origin": {
            origin: {name: summarize([r for r in rows if r["origin"] == origin])
                     for name, rows in methods.items()}
            for origin in sorted({g["origin"] for g in groups})
        },
    }
    if args.impl is not None:
        reference, student = (report["results"][name] for name in ("latest_verified", "student"))
        delta = reference["verification_requests"] - student["verification_requests"]
        report["comparison"] = {
            "estimated_requests_avoided": delta,
            "meets_course_improvement": (
                student["strategy_errors"] == 0 and student["false_accept"] == 0
                and student["accepted"] >= reference["accepted"] and delta > 0
            ),
        }
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=False)
        for name, data in (("summary", report), ("per_group", methods)):
            (args.out / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if smoke and args.records == ROOT / "fixtures/records.json":
        selected = methods["latest_verified"][0]
        control = methods["last_candidate_control"][0]
        if not (selected["decision"]["candidate_id"] == "reference" and selected["accepted"]
                and selected["verification_requests"] == 4 and control["lost_pass"]):
            raise SystemExit("smoke did not reproduce the expected selection and regression")


if __name__ == "__main__":
    main()
