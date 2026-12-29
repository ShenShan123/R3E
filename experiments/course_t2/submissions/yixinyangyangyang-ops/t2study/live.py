"""Paired Icarus benchmark. No inference from recorded durations.

Preparation and hashing are outside the timed section. Inside select/choose,
each verify call runs the course's unmodified collect.validate, including its
temporary workspace, subprocesses and log classification.
"""
import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

from .common import (BASE, DATA, EVIDENCE, MEIC, MODULE_ROOT, REPO_ROOT, T2,
                     read, require, sha, table, timing_stats, visible, write)

for _p in (str(REPO_ROOT), str(MODULE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from experiments.course_t2 import collect, replay
from my_method import choose

POLICIES = {"latest_verified": replay.latest_verified, "guarded": choose}


def prepare(meic, recorded):
    spec = read(T2 / "fixtures/collection.json")
    require(spec["meic_commit"] == MEIC, "MEIC version")
    if (meic / ".git").exists():
        actual = subprocess.check_output(["git", "-C", str(meic), "rev-parse", "HEAD"], text=True)
        require(actual.strip() == MEIC, "MEIC checkout")
    versions = {tool: subprocess.check_output([tool, "-V"], stderr=subprocess.STDOUT,
                                               text=True).splitlines()[0] for tool in ("iverilog", "vvp")}
    conf = dict(tools=versions, compile=collect.COMPILE, simulate=collect.SIMULATE,
                timeout_seconds_per_process=collect.TIMEOUT_SECONDS, pass_line=collect.PASS,
                failure_markers=collect.FAIL_MARKERS)
    config_sha = collect.digest(json.dumps(conf, sort_keys=True).encode())
    work = {}
    for group, test in zip(recorded, spec["groups"], strict=True):
        name = test["group_id"]
        require(group["group_id"] == name, name)
        tb = collect.frozen_bytes(meic, test["testbench"], test["testbench_sha256"])
        if test.get("time_zero_barrier"):
            marker = b"initial begin\n    for"
            require(tb.count(marker) == 1, "stimulus start")
            tb = tb.replace(marker, b"initial begin\n    #0;\n    for", 1)
        scope = {"tests_sha256": collect.digest(tb), "config_sha256": config_sha}
        require(group["required"] == scope, (name, "testbench/config"))
        for row, entry in zip(group["candidates"], test["candidates"], strict=True):
            cid = entry["candidate_id"]
            source = meic if entry["source"] == "errorset" else REPO_ROOT
            rtl = collect.frozen_bytes(source, entry["path"], entry["sha256"])
            if entry["source"] == "r3e_clean":
                marker = f"module verified_{name}".encode()
                require(rtl.count(marker) == 1, "module name")
                rtl = rtl.replace(marker, f"module {name}".encode(), 1)
            require(row["candidate_id"] == cid and row["rtl_sha256"] == collect.digest(rtl)
                    and all(row[k] == v for k, v in scope.items()), (name, cid, "identity"))
            work[name, cid] = rtl, tb
    return work, conf


def run_group(group, work, policy):
    gid = group["group_id"]
    requests = visible(group)
    scope = dict(group["required"])
    receipts = []

    def verify(cid):
        status, stages = collect.validate(*work[gid, cid])
        receipts.append(dict(candidate_id=cid, status=status, stages=stages))
        return status

    start = time.perf_counter_ns()
    decision = policy(requests, scope, verify)
    elapsed = time.perf_counter_ns() - start
    return dict(group_id=gid, wall_ns=elapsed, decision=decision, receipts=receipts)


def totals(batch):
    calls = [r for group in batch["runs"] for r in group["receipts"]]
    return dict(round=batch["round"], position=batch["position"], method=batch["method"],
                compilations=len(calls), simulations=sum(len(c["stages"]) == 2 for c in calls),
                compile_ms=sum(c["stages"][0]["elapsed_ns"] for c in calls)/1e6,
                simulation_ms=sum(c["stages"][1]["elapsed_ns"] for c in calls if len(c["stages"]) == 2)/1e6,
                wall_ms=sum(g["wall_ns"] for g in batch["runs"])/1e6)


def aggregate(data):
    rows = [totals(b) for b in data["blocks"] if b["round"]]
    result = {}
    for name in POLICIES:
        subset = [r for r in rows if r["method"] == name]
        result[name] = {metric: timing_stats([r[metric] for r in subset]) for metric in
                        ("compilations", "simulations", "compile_ms", "simulation_ms", "wall_ms")}
    paired = []
    for r in range(1, data["repeats"]+1):
        times = {x["method"]: x["wall_ms"] for x in rows if x["round"] == r}
        diff = times["latest_verified"] - times["guarded"]
        paired.append(dict(round=r, saved_ms=diff, reduction_pct=100*diff/times["latest_verified"]))
    result["paired"] = dict(median_saved_ms=statistics.median(r["saved_ms"] for r in paired),
                            median_reduction_pct=statistics.median(r["reduction_pct"] for r in paired),
                            faster_pairs=sum(r["saved_ms"] > 0 for r in paired), pairs=len(paired))
    return rows, paired, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--meic-root", required=True, type=Path)
    parser.add_argument("--records", type=Path, default=EVIDENCE/"collected/records.json")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=10)
    opt = parser.parse_args()
    require(opt.repeats >= 2 and opt.repeats % 2 == 0, "even number of paired rounds")
    records = [g for g in read(opt.records)["groups"] if g["origin"] == "tool"]
    work, conf = prepare(opt.meic_root.resolve(), records)
    opt.out.mkdir(parents=True, exist_ok=False)
    raw = dict(repeats=opt.repeats, warmup=1, order="AB then BA, round 0 excluded",
               config=conf, python=platform.python_version(), system=platform.platform(), model_calls=0,
               files={p.relative_to(REPO_ROOT).as_posix(): sha(p) for p in
                      (MODULE_ROOT/"my_method.py", T2/"collect.py", T2/"replay.py", Path(__file__).resolve(), DATA)},
               records_sha256=sha(opt.records), meic_commit=MEIC, blocks=[])
    for r in range(opt.repeats+1):
        order = list(POLICIES) if r % 2 else list(reversed(POLICIES))
        for pos, name in enumerate(order, 1):
            runs = [run_group(group, work, POLICIES[name]) for group in records]
            raw["blocks"].append(dict(round=r, position=pos, method=name, runs=runs))
        print(f"completed pair {r}/{opt.repeats}", flush=True)
    write(opt.out/"tool_runs.json", raw)
    rows, paired, summary = aggregate(raw)
    table(opt.out/"timing.csv", rows)
    table(opt.out/"paired.csv", paired)
    write(opt.out/"summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
