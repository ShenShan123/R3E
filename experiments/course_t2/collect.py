"""Collect fresh Icarus verification receipts for the frozen MEIC subset."""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import tempfile
from time import perf_counter_ns


ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
PASS = "===========Your Design Passed==========="
FAIL_MARKERS = ("please fix the error", "but the actual result", "Test completed with")
COMPILE = ["iverilog", "-g2012", "-s", "tb", "-o", "sim", "candidate.v", "testbench.v"]
SIMULATE = ["vvp", "sim"]
TIMEOUT_SECONDS = 5


def digest(data):
    return hashlib.sha256(data).hexdigest()


def frozen_bytes(root, path, expected):
    source = (root / path).resolve()
    if not source.is_relative_to(root):
        raise ValueError(f"input escapes its source root: {path}")
    data = source.read_bytes()
    if digest(data) != expected:
        raise ValueError(f"frozen SHA-256 mismatch: {path}")
    return data


def tool_run(command, work):
    start = perf_counter_ns()
    try:
        result = subprocess.run(command, cwd=work, capture_output=True, timeout=TIMEOUT_SECONDS)
        code, stdout, stderr = result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired as exc:
        code, stdout, stderr = None, exc.stdout or b"", exc.stderr or b""
    return {
        "command": command,
        "returncode": code,
        "elapsed_ns": perf_counter_ns() - start,
        "stdout": stdout.decode(errors="replace"),
        "stderr": stderr.decode(errors="replace"),
    }


def validate(rtl, testbench):
    with tempfile.TemporaryDirectory(prefix="course-t2-") as temp:
        work = Path(temp)
        (work / "candidate.v").write_bytes(rtl)
        (work / "testbench.v").write_bytes(testbench)
        compile_run = tool_run(COMPILE, work)
        if compile_run["returncode"] is None:
            return "timeout", [compile_run]
        if compile_run["returncode"] < 0:
            return "tool_error", [compile_run]
        if compile_run["returncode"] != 0:
            return "compile_fail", [compile_run]
        sim_run = tool_run(SIMULATE, work)
    logs = [compile_run, sim_run]
    if sim_run["returncode"] is None:
        return "timeout", logs
    if sim_run["returncode"] != 0 or sim_run["stderr"].strip():
        return "tool_error", logs
    lines = sim_run["stdout"].splitlines()
    passed = PASS in lines
    failed = any(marker in sim_run["stdout"] for marker in FAIL_MARKERS)
    if passed and not failed:
        return "pass", logs
    if failed and not passed:
        return "functional_fail", logs
    return "missing_log", logs


def boundary_groups(path):
    if path is None:
        return []
    groups = []
    for group in json.loads(path.read_text()):
        suite, config = group["required"]
        case = group["group_id"]
        def signed(value):
            return digest(f"synthetic:{case}:{value}".encode())

        groups.append({
            "group_id": case,
            "origin": "synthetic",
            "required": {"tests_sha256": signed(suite), "config_sha256": signed(config)},
            "candidates": [
                {"candidate_id": cid, "rtl_sha256": signed(rtl), "tests_sha256": signed(tests),
                 "config_sha256": signed(settings), "status": status}
                for cid, rtl, tests, settings, status in group["candidates"]
            ],
        })
    return groups


def collect(meic, spec, boundaries):
    versions = {
        tool: subprocess.check_output([tool, "-V"], stderr=subprocess.STDOUT, text=True).splitlines()[0]
        for tool in ("iverilog", "vvp")
    }
    config = {
        "tools": versions, "compile": COMPILE, "simulate": SIMULATE,
        "timeout_seconds_per_process": TIMEOUT_SECONDS,
        "pass_line": PASS, "failure_markers": FAIL_MARKERS,
    }
    config_hash = digest(json.dumps(config, sort_keys=True).encode())
    meic_commit = spec["meic_commit"]
    if (meic / ".git").exists():
        actual = subprocess.check_output(["git", "-C", str(meic), "rev-parse", "HEAD"], text=True).strip()
        if actual != meic_commit:
            raise ValueError(f"expected MEIC commit {meic_commit}, got {actual}")
    recordings = []
    traces = []
    for group in spec["groups"]:
        case = group["group_id"]
        tb = frozen_bytes(meic, group["testbench"], group["testbench_sha256"])
        if group.get("time_zero_barrier"):
            start = b"initial begin\n    for"
            # Wait for the separate time-zero vector initialization (IEEE inactive region).
            if tb.count(start) != 1:
                raise ValueError(f"could not find a unique stimulus loop in {case}")
            tb = tb.replace(start, b"initial begin\n    #0;\n    for", 1)
        required = {"tests_sha256": digest(tb), "config_sha256": config_hash}
        rows = []
        for spec_row in group["candidates"]:
            source = spec_row["source"]
            rtl = frozen_bytes(meic if source == "errorset" else REPO, spec_row["path"], spec_row["sha256"])
            if source == "r3e_clean":
                module = f"module verified_{case}".encode()
                if rtl.count(module) != 1:
                    raise ValueError(f"missing unique R3E module {case}")
                rtl = rtl.replace(module, f"module {case}".encode(), 1)
            status, evidence = validate(rtl, tb)
            cid = spec_row["candidate_id"]
            traces.append({"group_id": case, "candidate_id": cid, "stages": evidence})
            rows.append({"candidate_id": cid, "rtl_sha256": digest(rtl), **required,
                         "status": status, "source": source, "source_path": spec_row["path"]})
        recordings.append({"group_id": case, "origin": "tool", "required": required,
                           "testbench": group["testbench"], "candidates": rows})
    tool_results = {"meic_commit": meic_commit, "model_calls": 0,
                    "python": platform.python_version(), "platform": platform.platform(),
                    "config": config, "runs": traces}
    record = {"schema_version": 1, "groups": recordings + boundary_groups(boundaries)}
    return record, tool_results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--meic-root", type=Path, required=True)
    parser.add_argument("--spec", type=Path, default=ROOT / "fixtures/collection.json")
    parser.add_argument("--boundaries", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    boundaries = args.boundaries
    if boundaries is None and args.spec == ROOT / "fixtures/collection.json":
        boundaries = ROOT / "fixtures/boundaries.json"
    record, tool_results = collect(args.meic_root.resolve(), spec, boundaries)
    args.out.mkdir(parents=True, exist_ok=False)
    for name, data in (("records", record), ("tool_runs", tool_results)):
        (args.out / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n")
    mismatches = [
        f"{group['group_id']}/{candidate['candidate_id']}: expected {frozen['expected_status']}, got {candidate['status']}"
        for group, frozen_group in zip(record["groups"], spec["groups"])
        for candidate, frozen in zip(group["candidates"], frozen_group["candidates"], strict=True)
        if candidate["status"] != frozen["expected_status"]
    ]
    print(f"Collected {len(tool_results['runs'])} live candidate checks; model calls: 0")
    if mismatches:
        raise SystemExit("\n".join(mismatches))


if __name__ == "__main__":
    main()
