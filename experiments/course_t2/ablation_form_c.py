"""公开集上的机制拆解：分别启用作用域过滤、身份缓存与命中即提交。"""

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay  # noqa: E402
from my_method import IDENTITY_FIELDS, SCOPE_FIELDS, choose  # noqa: E402


def _decision(candidate_id, reason):
    if candidate_id is None:
        return {"candidate_id": None, "status": "no_verified_pass", "reason": reason}
    return {"candidate_id": candidate_id, "status": "pass", "reason": reason}


def scope_only(requests, required, verify):
    scope = tuple(required[k] for k in SCOPE_FIELDS)
    best = None
    for req in requests:
        if tuple(req[k] for k in SCOPE_FIELDS) != scope:
            continue
        if verify(req["candidate_id"]) == "pass":
            best = req["candidate_id"]
    if best is None:
        return _decision(None, "no pass in required scope")
    return _decision(best, "scope filter only; latest pass in required scope")


def cache_only(requests, required, verify):
    scope = tuple(required[k] for k in SCOPE_FIELDS)
    cache = {}
    best = None
    for req in requests:
        identity = tuple(req[k] for k in IDENTITY_FIELDS)
        if identity in cache:
            status = cache[identity]
        else:
            status = verify(req["candidate_id"])
            cache[identity] = status
        if tuple(req[k] for k in SCOPE_FIELDS) == scope and status == "pass":
            best = req["candidate_id"]
    if best is None:
        return _decision(None, "no pass in required scope")
    return _decision(best, "identity cache only; latest pass in required scope")


def cache_scope_latest(requests, required, verify):
    scope = tuple(required[k] for k in SCOPE_FIELDS)
    cache = {}
    best = None
    for req in requests:
        if tuple(req[k] for k in SCOPE_FIELDS) != scope:
            continue
        identity = tuple(req[k] for k in IDENTITY_FIELDS)
        if identity in cache:
            status = cache[identity]
        else:
            status = verify(req["candidate_id"])
            cache[identity] = status
        if status == "pass":
            best = req["candidate_id"]
    if best is None:
        return _decision(None, "no pass in required scope")
    return _decision(best, "cache + scope filter; latest pass in required scope")


STRATEGIES = [
    ("baseline", replay.latest_verified),
    ("scope_only", scope_only),
    ("cache_only", cache_only),
    ("cache_scope_latest", cache_scope_latest),
    ("full", choose),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=HERE / "fixtures/records.json")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    document = json.loads(args.records.read_text())
    replay.validate_records(document)
    out = {"records": str(args.records), "results": {}}
    rows_for_csv = []
    for name, strategy in STRATEGIES:
        rows = [replay.evaluate(group, strategy) for group in document["groups"]]
        summary = replay.summarize(rows)
        out["results"][name] = {
            "accepted": summary["accepted"],
            "false_accept": summary["false_accept"],
            "lost_pass": summary["lost_pass"],
            "verification_requests": summary["verification_requests"],
            "repeated_identity_requests": summary["repeated_identity_requests"],
            "strategy_errors": summary["strategy_errors"],
        }
        rows_for_csv.append((name, out["results"][name]))

    text = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
        if args.out.suffix == ".json":
            with args.out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle, lineterminator="\n")
                writer.writerow([
                    "strategy", "accepted", "false_accept", "lost_pass",
                    "verification_requests", "repeated_identity_requests",
                    "strategy_errors",
                ])
                for name, r in rows_for_csv:
                    writer.writerow([
                        name, r["accepted"], r["false_accept"], r["lost_pass"],
                        r["verification_requests"], r["repeated_identity_requests"],
                        r["strategy_errors"],
                    ])
    print(text)


if __name__ == "__main__":
    main()
