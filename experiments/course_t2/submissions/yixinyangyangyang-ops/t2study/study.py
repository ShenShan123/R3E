"""Switches, aligned comparisons, decision traces and repeated policy timings."""
import argparse
from collections import Counter
from functools import partial
import json
from pathlib import Path
import platform
import random
import sys

from .common import (BASE, COMMIT, DATA, EVIDENCE, MODULE_ROOT, REPO_ROOT, T2,
                     read, require, sha, table, timing_stats, visible, write)

for _p in (str(REPO_ROOT), str(MODULE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from experiments.course_t2 import replay
from my_method import MODES, choose, select

CONFIG = MODULE_ROOT / "t2study/protocol.json"


def policies():
    methods = {"latest_verified": replay.latest_verified, "last_candidate_control": replay.last_candidate}
    methods.update({m: partial(select, mode=m) for m in MODES})
    methods["guarded"] = choose
    return methods


def label(group, row):
    """Measure which physical version is retained, independent of duplicate IDs."""
    target = group["required"]
    eligible = [r for r in group["candidates"] if r["status"] == "pass"
                and all(r[k] == v for k, v in target.items())]
    if not eligible or not row["accepted"]:
        return False
    by_id = {r["candidate_id"]: r for r in group["candidates"]}
    return by_id[row["decision"]["candidate_id"]]["rtl_sha256"] == eligible[-1]["rtl_sha256"]


def trace(group, mode):
    records = {r["candidate_id"]: r["status"] for r in group["candidates"]}
    steps = []
    choice = select(visible(group), dict(group["required"]), records.__getitem__, mode=mode, trace=steps)
    return {"group_id": group["group_id"], "steps": steps, "decision": choice}


def compare(groups, dest, methods):
    compact, stats, logs = [], {}, []
    for name, method in methods.items():
        results = [replay.evaluate(g, method) for g in groups]
        summary = replay.summarize(results)
        require(not summary["strategy_errors"], name)
        summary["latest_passing_rtl_kept"] = sum(label(g, r) for g, r in zip(groups, results))
        stats[name] = summary
        for g, r in zip(groups, results, strict=True):
            compact.append(dict(group=g["group_id"], origin=g["origin"], method=name,
                                selected=r["decision"]["candidate_id"], status=r["decision"]["status"],
                                accepted=int(r["accepted"]), false_accept=int(r["false_accept"]),
                                lost_pass=int(r["lost_pass"]), requests=r["verification_requests"],
                                repeated_requests=r["repeated_identity_requests"], policy_ns=r["policy_replay_ns"],
                                last_passing_rtl=int(label(g, r)), order=" | ".join(r["verification_order"]),
                                reason=r["decision"]["reason"]))
            if name == "guarded":
                item = trace(g, name)
                require(item["decision"] == r["decision"], g["group_id"])
                logs.append(item)
    table(dest/"per_group.csv", compact)
    table(dest/"totals.csv", [{"method": k, **v} for k, v in stats.items()])
    write(dest/"trace.json", logs)
    write(dest/"summary.json", stats)
    return stats


def benchmark(groups, dest, methods, cfg):
    """Repeat the seven-group batch. No disk I/O inside the runner's timer."""
    order = list(methods)
    rng = random.Random(cfg["seed"])
    samples = []
    for i in range(-cfg["warmup"], cfg["repeats"]):
        rng.shuffle(order)
        for j, name in enumerate(order):
            rows = [replay.evaluate(g, methods[name]) for g in groups]
            total = replay.summarize(rows)
            require(not total["strategy_errors"], name)
            if i >= 0:
                samples.append(dict(repeat=i, position=j, method=name,
                                    batch_ns=total["policy_replay_ns"], requests=total["verification_requests"],
                                    accepted=total["accepted"], lost=total["lost_pass"], false=total["false_accept"]))
    table(dest/"timing.csv", samples)
    times = {m: timing_stats([x["batch_ns"] for x in samples if x["method"] == m]) for m in methods}
    write(dest/"timing_ns.json", times)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--inputs", type=Path, default=EVIDENCE/"inputs")
    ap.add_argument("--sets", nargs="+", default=["public"], choices=["public", "extended", "stress"])
    ap.add_argument("--modes", nargs="+", choices=list(policies()), default=list(policies()))
    args = ap.parse_args()
    cfg = read(CONFIG)
    args.out.mkdir(parents=True, exist_ok=False)
    methods = {m: policies()[m] for m in args.modes}
    paths = [DATA, T2/"replay.py", MODULE_ROOT/"my_method.py", T2/"collect.py",
             REPO_ROOT/"run.sh", T2/"run.sh", *sorted((MODULE_ROOT/"t2study").glob("*.py")), CONFIG]
    env = dict(course_commit=COMMIT, python=platform.python_version(), platform=platform.platform(),
               methods=list(methods), model_calls=0,
               files={p.relative_to(REPO_ROOT).as_posix(): sha(p) for p in paths},
               inputs={})
    for name in args.sets:
        source = DATA if name == "public" else args.inputs/(name+".json")
        env["inputs"][name] = sha(source)
        doc = read(source)
        replay.validate_records(doc)
        groups = doc["groups"]
        totals = compare(groups, args.out/name, methods)
        print(name, json.dumps({k: [r["accepted"], r["false_accept"], r["lost_pass"],
                                  r["verification_requests"], r["latest_passing_rtl_kept"]]
                                 for k, r in totals.items()}))
        if name == "public":
            benchmark(groups, args.out/name, methods, cfg["timing"])
    write(args.out/"environment.json", env)


if __name__ == "__main__":
    main()
