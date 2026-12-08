"""Freeze inputs, run localization, and score all cases under the same budget."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import statistics
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter_ns
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "freeze.json"
UPSTREAM_ARCHIVE = "https://codeload.github.com/magicYang1573/Wit-HW/tar.gz"
ENV_ROOT = Path(os.environ.get("T1_ENV", ROOT / ".t1-env")).resolve()
UPSTREAM = Path(os.environ.get("WIT_HW_ROOT", ENV_ROOT / "Wit-HW")).resolve()
RELEASE_SNAPSHOT = ROOT / "env" / "r3e_snapshot"
R3E_SNAPSHOT = Path(os.environ.get(
    "T1_R3E_SNAPSHOT", RELEASE_SNAPSHOT if RELEASE_SNAPSHOT.is_dir() else ENV_ROOT / "r3e_snapshot"
)).resolve()


def read_json(path):
    return json.loads(path.read_text())


def dump(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def verify(root, expected):
    for file, digest in expected.items():
        path = root / file
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"missing or modified frozen input: {path}")


def setup(config):
    ENV_ROOT.mkdir(parents=True, exist_ok=True)
    if not UPSTREAM.exists():
        UPSTREAM.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="wit-hw-fetch-", dir=UPSTREAM.parent) as temp:
            commit = config["wit_hw_commit"]
            with urlopen(f"{UPSTREAM_ARCHIVE}/{commit}", timeout=30) as response:
                with tarfile.open(fileobj=response, mode="r|gz") as archive:
                    archive.extractall(temp, filter="data")
            checkout = Path(temp) / f"Wit-HW-{commit}"
            verify(checkout, config["wit_hw_sha256"])
            checkout.rename(UPSTREAM)
    if not R3E_SNAPSHOT.exists():
        # The release includes this snapshot. A source checkout can materialize it from local git.
        paths = ["LICENSE", *config["r3e_feedback_sha256"]]
        for file in paths:
            contents = subprocess.check_output(
                ["git", "-C", str(ROOT), "show", f'{config["r3e_feedback_commit"]}:{file}']
            )
            target = R3E_SNAPSHOT / file
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)
    verify(UPSTREAM, config["wit_hw_sha256"])
    verify(R3E_SNAPSHOT, config["r3e_feedback_sha256"])
    print(f"Wit-HW prepared at {UPSTREAM}")
    print(f"R3E visible-feedback snapshot prepared at {R3E_SNAPSHOT}")


def execute(command, cwd, timeout, stdout_path, stderr_path=None, env=None):
    with stdout_path.open("w") as stdout:
        if stderr_path is None:
            stderr = subprocess.STDOUT
        else:
            stderr = stderr_path.open("w")
        try:
            proc = subprocess.Popen(command, cwd=cwd, env=env, stdout=stdout, stderr=stderr,
                                    start_new_session=True)
            try:
                return proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                return None
        finally:
            if stderr_path is not None:
                stderr.close()


def position_key(value):
    if (not isinstance(value, dict) or set(value) != {"file", "line"} or
            not isinstance(value["file"], str) or type(value["line"]) is not int):
        raise ValueError("each position must have a string file and an integer line")
    return value["file"], value["line"]


def validate_positions(positions, candidates, limit):
    if not isinstance(positions, list) or len(positions) > limit:
        raise ValueError(f"expected at most {limit} positions")
    keys = [position_key(value) for value in positions]
    if len(set(keys)) != len(keys) or not set(keys) <= candidates:
        raise ValueError("duplicate position or position outside the shared candidate set")


def rank_trials(case_dir, evidence, config, kind, implementation):
    out = case_dir / kind
    out.mkdir()
    payload = read_json(evidence)
    candidates = {position_key(value) for value in payload["candidates"]}
    trials = []
    for index in range(config["rank_trials"]):
        result = out / f"trial-{index + 1}.json"
        with tempfile.TemporaryDirectory(prefix="r3e-t1-rank-") as temp:
            # Only staged evidence is passed to the ranker. This is a trusted-code interface.
            work = Path(temp)
            visible = work / "evidence.json"
            visible.write_bytes(evidence.read_bytes())
            env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
            env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
            started = perf_counter_ns()
            code = execute([sys.executable, str(ROOT / "rank.py"), str(visible), kind,
                            str(implementation)], work, config["rank_timeout_s"],
                           result, out / f"trial-{index + 1}.log", env)
            trial_wall_ns = perf_counter_ns() - started
        if code is None:
            return {"status": "rank_timeout", "rank_wall_ns": trial_wall_ns}
        if code:
            return {"status": "rank_error", "rank_wall_ns": trial_wall_ns}
        try:
            trial = read_json(result)
            limit = len(candidates) if kind == "tarsel" else config["top_k"]
            validate_positions(trial["positions"], candidates, limit)
            if type(trial["rank_ns"]) is not int or trial["rank_ns"] < 0:
                raise ValueError("invalid timing")
        except (KeyError, TypeError, ValueError) as exc:
            return {"status": "invalid_output", "error": str(exc), "rank_wall_ns": trial_wall_ns}
        trials.append(trial)
    positions = trials[0]["positions"]
    if any(trial["positions"] != positions for trial in trials[1:]):
        return {"status": "unstable_output", "rank_ns": statistics.median(t["rank_ns"] for t in trials)}
    result = {
        "status": "ok",
        "positions": positions,
        "top_positions": positions[:config["top_k"]],
        "rank_ns": statistics.median(trial["rank_ns"] for trial in trials),
        "rank_trial_ns": [trial["rank_ns"] for trial in trials],
    }
    if kind == "tarsel":
        dump(out / "raw_coverage_ranking.json", trials[0]["coverage_ranking"])
    dump(out / "result.json", result)
    return result


def run_case(case, out, config, impl):
    case_dir = out / case["id"]
    case_dir.mkdir()
    env = os.environ.copy()
    env.update(PYTHONPATH=str(R3E_SNAPSHOT), PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
    env.pop("VERILATOR_TEST_FLAGS", None)
    with tempfile.TemporaryDirectory(prefix="r3e-t1-acq-") as temp:
        started = perf_counter_ns()
        code = execute([sys.executable, "-u", "-P", str(ROOT / "acquire.py"), case["case_info"], str(case_dir),
                        temp, str(CONFIG_PATH), str(UPSTREAM)], UPSTREAM,
                       config["case_timeout_s"] - config["rank_timeout_s"],
                       case_dir / "acquire.log", env=env)
        elapsed = perf_counter_ns() - started
        if code is None:
            for log in (Path(temp) / "sim-tmp").glob("*/*/*.log"):
                shutil.copy2(log, case_dir / f"{log.parent.name}-{log.name}")
    if code is None:
        status = "evidence_timeout"
    elif code:
        status = "evidence_error"
    else:
        status = read_json(case_dir / "acquisition.json")["status"]
    row = {"case_id": case["id"], "evidence_ns": elapsed, "evidence_status": status}
    methods = {"tarsel": UPSTREAM}
    if impl is not None:
        methods["student"] = impl
    for kind, implementation in methods.items():
        result = {"status": status}
        if status == "ok":
            result = rank_trials(case_dir, case_dir / "evidence.json", config, kind, implementation)
        full_ns = elapsed + result.get("rank_ns", result.get("rank_wall_ns", 0))
        if result["status"] == "ok" and full_ns > config["case_timeout_s"] * 10**9:
            result = {"status": "case_timeout"}
        row[kind] = {**result, "total_ns": full_ns}
    print(f'{case["id"]} ' + " ".join(f'{kind}={row[kind]["status"]}' for kind in methods), flush=True)
    dump(case_dir / "result.json", row)
    return row


def tool_version(*args):
    return subprocess.check_output(args, text=True).splitlines()[0]


def versions(config, jobs):
    return {
        "python": platform.python_version(),
        "verilator": tool_version("verilator", "--version"),
        "compiler": tool_version("g++", "--version"),
        "make": tool_version("make", "--version"),
        "os": platform.freedesktop_os_release().get("PRETTY_NAME", platform.system()),
        "machine": platform.machine(),
        "jobs": jobs,
        "wit_hw_commit": config["wit_hw_commit"],
        "r3e_feedback_commit": config["r3e_feedback_commit"],
        "model_calls": 0,
    }


def score_rows(cases, rows, config, compare):
    if len(rows) != len(cases) or [r["case_id"] for r in rows] != [c["id"] for c in cases]:
        raise ValueError("result cases or order differ from the frozen manifest")
    report = []
    methods = ["tarsel", "student"] if compare else ["tarsel"]
    for case, row in zip(cases, rows, strict=True):
        labels = {position_key({"file": l["file"], "line": l["line"]}) for l in case["labels"]}
        item = {"case_id": case["id"], "design": case["design"],
                "evidence_status": row["evidence_status"], "evidence_s": row["evidence_ns"] / 10**9}
        baseline = row["tarsel"]
        item["label_in_candidates"] = (any(position_key(p) in labels for p in baseline["positions"])
                                       if baseline["status"] == "ok" else None)
        for method in methods:
            result = row[method]
            positions = result.get("positions", []) if result["status"] == "ok" else []
            if method == "student" and len(positions) > config["top_k"]:
                raise ValueError("student result exceeds the top-k budget")
            rank = next((index for index, p in enumerate(positions, 1) if position_key(p) in labels), None)
            item.update({
                f"{method}_status": result["status"],
                f"{method}_rank": rank,
                f"{method}_top1": rank == 1,
                f"{method}_top5": rank is not None and rank <= config["top_k"],
                f"{method}_rank_ms": result["rank_ns"] / 10**6 if "rank_ns" in result else None,
                f"{method}_total_s": result["total_ns"] / 10**9,
            })
        report.append(item)

    aggregate = {}
    for method in methods:
        valid = [row for row in report if row[f"{method}_status"] == "ok"]
        statuses = sorted({r[f"{method}_status"] for r in report})
        aggregate[method] = {
            "top1": sum(r[f"{method}_top1"] for r in report),
            "top5": sum(r[f"{method}_top5"] for r in report),
            "denominator": len(report),
            "statuses": {s: sum(r[f"{method}_status"] == s for r in report) for s in statuses},
            "total_s": sum(r[f"{method}_total_s"] for r in report),
            "median_case_s": statistics.median(r[f"{method}_total_s"] for r in report),
            "median_rank_ms": statistics.median(r[f"{method}_rank_ms"] for r in valid) if valid else None,
        }
    summary = {"designs": len({c["design"] for c in cases}),
               "labels_representable": sum(r["label_in_candidates"] is True for r in report),
               "methods": aggregate}
    if compare:
        base, student = aggregate["tarsel"], aggregate["student"]
        valid = all(r["student_status"] == "ok" for r in report if r["evidence_status"] == "ok")
        paired = [r for r in report if r["tarsel_status"] == r["student_status"] == "ok"]
        base_ms = sum(r["tarsel_rank_ms"] for r in paired)
        student_ms = sum(r["student_rank_ms"] for r in paired)
        faster = bool(paired) and student_ms < base_ms
        summary["comparison"] = {
            "new_top5_hits": [r["case_id"] for r in report if r["student_top5"] and not r["tarsel_top5"]],
            "lost_top5_hits": [r["case_id"] for r in report if r["tarsel_top5"] and not r["student_top5"]],
            "new_top1_hits": [r["case_id"] for r in report if r["student_top1"] and not r["tarsel_top1"]],
            "lost_top1_hits": [r["case_id"] for r in report if r["tarsel_top1"] and not r["student_top1"]],
            "paired_timing_cases": len(paired),
            "paired_tarsel_rank_ms": base_ms,
            "paired_student_rank_ms": student_ms,
            "wins_accuracy": valid and student["top1"] >= base["top1"] and student["top5"] > base["top5"],
            "wins_latency": valid and student["top1"] >= base["top1"] and
                            student["top5"] >= base["top5"] and faster,
        }
    return report, summary


def save_score(out, cases, rows, config, compare):
    report, summary = score_rows(cases, rows, config, compare)
    with (out / "per_case.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(report[0]))
        writer.writeheader()
        writer.writerows(report)
    dump(out / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def run(args, config, cases, split):
    verify(UPSTREAM, config["wit_hw_sha256"])
    verify(R3E_SNAPSHOT, config["r3e_feedback_sha256"])
    for case in cases:
        verify(UPSTREAM, case["input_sha256"])
    if args.action == "wit-hw-smoke":
        output = Path(args.out).resolve()
        output.mkdir(parents=True)
        case = cases[0]
        with tempfile.TemporaryDirectory(prefix="r3e-t1-withw-") as temp:
            env = dict(os.environ, PYTHONPATH=str(UPSTREAM), PYTHONDONTWRITEBYTECODE="1")
            code = execute([sys.executable, "-u", str(ROOT / "wit_hw_entry.py"),
                            str(UPSTREAM), f"{temp}/data", case["case_info"]],
                           UPSTREAM, config["case_timeout_s"], output / "wit-hw.log", env=env)
            ranks = list(Path(temp).glob("data/*/result.txt"))
            if code == 0 and len(ranks) == 1:
                shutil.copy2(ranks[0], output / "raw_coverage_ranking.txt")
            else:
                return 1
        return int(code != 0)

    impl = Path(args.impl).resolve() if args.impl else None
    if impl and impl.suffix != ".py":
        impl = impl.with_suffix(".py")
    if args.action == "compare" and (impl is None or not impl.is_file()):
        raise ValueError("compare requires --impl pointing to a Python module")
    if impl is not None and args.action != "compare":
        raise ValueError("--impl is only used by compare")
    if args.jobs < 1:
        raise ValueError("--jobs must be positive")
    metadata = versions(config, args.jobs)
    out = Path(args.out).resolve()
    out.mkdir(parents=True)
    dump(out / "metadata.json", {**metadata, "split": split, "action": args.action,
                                  "implementation": impl.name if impl else None,
                                  "config": config})
    (out / "cases").mkdir()
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(lambda c: run_case(c, out / "cases", config, impl), cases))
    dump(out / "results.json", rows)
    save_score(out, cases, rows, config, impl is not None)
    if args.action == "smoke":
        row = rows[0]["tarsel"]
        if row["status"] != "ok" or row["top_positions"][0] != {
            "file": cases[0]["buggy_design"], "line": 20
        }:
            print("Smoke mismatch. Inspect acquire.log and the ranking.", file=sys.stderr)
            return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "smoke", "baseline", "compare", "score", "wit-hw-smoke"])
    parser.add_argument("--manifest", type=Path, default=ROOT / "cases.json")
    parser.add_argument("--out")
    parser.add_argument("--impl")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    config = read_json(CONFIG_PATH)
    if args.action == "setup":
        setup(config)
        return 0
    manifest = read_json(args.manifest)
    cases, split = manifest["cases"], manifest["split"]
    if not cases or len({c["id"] for c in cases}) != len(cases):
        parser.error("manifest must contain uniquely identified cases")
    if args.action in {"smoke", "wit-hw-smoke"}:
        cases = [c for c in cases if c["id"] == config["smoke_case"]]
        if not cases:
            parser.error("smoke case is absent from the manifest")
    args.out = args.out or (f"t1-{args.action}" if args.action != "score" else None)
    if args.action == "score":
        if not args.results or not args.out:
            parser.error("score requires --results and --out")
        rows = read_json(args.results)
        out = Path(args.out)
        out.mkdir(parents=True)
        save_score(out, cases, rows, config, bool(rows and "student" in rows[0]))
        return 0
    return run(args, config, cases, split)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError, tarfile.TarError) as exc:
        sys.exit(f"t1: {exc}")
