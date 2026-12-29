"""Portable acceptance: python accept.py [--full | --records file.json] [--out new_dir]."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
sys.dont_write_bytecode = True
_MOD = Path(__file__).resolve().parent
if str(_MOD) not in sys.path:
    sys.path.insert(0, str(_MOD))
from t2study.common import BASE, DATA, EVIDENCE as E, MODULE_ROOT, REPO_ROOT, T2, read, require, sha, write
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def run(*args, cwd=MODULE_ROOT):
    cmd = [sys.executable, "-B", "-X", "utf8", *map(str, args)]
    existing_pp = os.environ.get("PYTHONPATH")
    py_path = f"{REPO_ROOT}{os.pathsep}{MODULE_ROOT}"
    if existing_pp:
        py_path = f"{py_path}{os.pathsep}{existing_pp}"
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, encoding="utf-8",
                       env={**os.environ, "PYTHONPATH": py_path, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"})
    if p.returncode:
        raise RuntimeError(f"{args[0]} failed: {p.stdout}\n{p.stderr}")
    return p.stdout or p.stderr


def replay(action, out, records=None, method=None):
    args = [T2/"replay.py", action, "--out", out]
    if records is not None:
        args.extend(["--records", records])
    if method is not None:
        args.extend(["--impl", method])
    return json.loads(run(*args))


def match(actual, reference):
    for name, expected in read(reference/"per_group.json").items():
        rows = read(actual/"per_group.json")[name]
        for a, b in zip(rows, expected, strict=True):
            for k, v in b.items():
                if k != "policy_replay_ns":
                    require(v == a[k], (name, a["group_id"], k))


def evaluate(out, custom, full):
    if full and not ((MODULE_ROOT/"checksums.json").is_file() and (MODULE_ROOT/"extension").is_dir()):
        raise SystemExit("--full requires the full course archive (checksums.json + extension/). In this PR directory, run accept.py without --full.")
    if full:
        manifest = read(MODULE_ROOT/"checksums.json")
        for path, digest in manifest.items():
            require(sha(MODULE_ROOT/path) == digest, path)
        print(f"SHA256  {len(manifest)} files OK")
    if not custom:
        replay("quickstart", out/"quickstart")
        replay("baseline", out/"baseline")
    summary = replay("compare", out/"compare", custom, MODULE_ROOT/"my_method.py")
    result = summary["results"]["student"]
    print("group                      base -> ours    choice                 decision")
    groups = read(custom or DATA)["groups"]
    rows = read(out/"compare/per_group.json")
    from t2study.study import trace
    traces = []
    for g, b, s in zip(groups, rows["latest_verified"], rows["student"], strict=True):
        d = s["decision"]
        print(f"{g['group_id']:<26} {b['verification_requests']:>3} -> {s['verification_requests']:<4} "
              f"{str(d['candidate_id']):<22} {d['status']}")
        item = trace(g, "guarded")
        require(item["decision"] == d, g["group_id"])
        traces.append(item)
        if custom:
            print("  " + d["reason"])
    write(out/"trace.json", traces)
    require(result["strategy_errors"] == result["false_accept"] == result["lost_pass"] == 0, result)
    print("accepted={accepted}/{groups}   false={false_accept}   lost={lost_pass}   "
          "requests={verification_requests}   repeated={repeated_identity_requests}".format(**result))
    print("meets_course_improvement =", summary["comparison"]["meets_course_improvement"])
    extra = {}
    if not custom:
        require(summary["comparison"]["meets_course_improvement"] and
                (result["groups"], result["accepted"], result["verification_requests"]) == (7,4,19), summary)
        replay("compare", out/"off", method=MODULE_ROOT/"t2study/off.py")
        off = read(out/"off/per_group.json")["student"]
        for b, r in zip(rows["latest_verified"], off, strict=True):
            require(b["verification_order"] == r["verification_order"] and
                    all(b["decision"][k] == r["decision"][k] for k in ("candidate_id", "status")), "off")
        if (E/"official/compare/per_group.json").is_file():
            match(out/"compare", E/"official/compare")
        tests = run("-m", "unittest", "discover", "-s", "tests", "-p", "test_t2_selection.py", "-v", cwd=MODULE_ROOT)
        (out/"regression.txt").write_text(tests, encoding="utf-8")
        require("Ran 22 tests" in tests and "OK" in tests, "regression")
        print("Quickstart, baseline, off switch and 22 regression tests OK")
    if full:
        from check_results import check
        extra["independent_metrics"] = check()
        run("-m", "t2study.make_cases", "--with-archive", "--out", out/"inputs")
        for name in ("extended", "stress"):
            path = out/"inputs"/(name+".json")
            require(read(path) == read(E/"inputs"/path.name), name)
            replay("compare", out/name, path, MODULE_ROOT/"my_method.py")
            match(out/name, E/name)
        archive = MODULE_ROOT/"extension"
        old = run("-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "-v", cwd=archive)
        (out/"archive_regression.txt").write_text(old, encoding="utf-8")
        require("Ran 43 tests" in old and "OK" in old, "extension tests")
        extra["archive"] = json.loads(run("scripts/verify_selection_c.py", cwd=archive))
        require(extra["archive"]["status"] == "PASS", "extension check")
        print("Rebuilt inputs and decisions for 128 + 1080 groups, verified raw logs and 43 archive tests")
    write(out/"acceptance.json", {"status":"PASS", "full": full, "student": result,
                                  "comparison": summary["comparison"], **extra})
    print("PASS")
    if custom:
        print("PASS checks the run and evidence. Improvement is reported separately.")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true", help="verify complete submission including frozen logs")
    mode.add_argument("--records", type=Path, help="other course schema v1 records")
    ap.add_argument("--out", type=Path, help="new directory to retain current evidence")
    args = ap.parse_args()
    custom = args.records.resolve() if args.records else None
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        evaluate(args.out.resolve(), custom, args.full)
    else:
        with tempfile.TemporaryDirectory(prefix="t2c-") as temp:
            evaluate(Path(temp), custom, args.full)


if __name__ == "__main__":
    main()
