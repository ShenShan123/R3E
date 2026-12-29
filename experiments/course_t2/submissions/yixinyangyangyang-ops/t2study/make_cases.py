"""Convert logged HDL checks and build labelled synthetic stress sequences.

This stage creates inputs for the evaluator. Only hidden-verdict callbacks are
exposed to the strategy. Existing audit tests stay out of the replay input.
"""
from itertools import product
import argparse
import hashlib
import json
from pathlib import Path
import sys

from .common import MODULE_ROOT, REPO_ROOT, read, require, sha, write

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.course_t2 import replay

ARCHIVE = MODULE_ROOT / "extension"
STATES = ("pass", "compile_fail", "functional_fail", "timeout", "missing_log", "tool_error")
# Each position specifies a source symbol, a test identifier and a configuration.
PATTERNS = {
    "distinct": ("A00", "B00", "C00"),
    "repeat": ("A00", "A00", "A00"),
    "separated": ("A00", "B00", "A00"),
    "tests_change": ("A10", "A00", "A10"),
    "config_change": ("A00", "A01", "A00"),
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def artificial():
    groups = []
    for name, ids in PATTERNS.items():
        for n, verdicts in enumerate(product(STATES, repeat=3)):
            rows = []
            for i, (triple, status) in enumerate(zip(ids, verdicts, strict=True)):
                rtl, tests, config = triple
                rows.append(dict(candidate_id=f"r{i}", rtl_sha256=digest("design"+rtl),
                                 tests_sha256=digest("suite"+tests),
                                 config_sha256=digest("config"+config), status=status))
            groups.append(dict(group_id=f"{name}_{n:03d}", origin="synthetic", pattern=name,
                               required=dict(tests_sha256=digest("suite0"), config_sha256=digest("config0")),
                               candidates=rows))
    return {"schema_version": 1, "groups": groups}


def convert():
    if not ARCHIVE.is_dir():
        raise FileNotFoundError(f"Extended archive not included in PR submission: {ARCHIVE}")
    sys.path.insert(0, str(ARCHIVE/"scripts"))
    from verify_selection_c import truth
    data = ARCHIVE / "coursework/selection_c"
    protocol = read(data/"protocol.json")
    evidence = ARCHIVE / protocol["evidence_root"]
    for rel, expected in protocol["evidence_files_sha256"].items():
        require(sha(evidence/rel) == expected, rel)
    groups = []
    for entry in protocol["cases"]:
        file = data/entry["file"]
        require(sha(file) == entry["sha256"], file)
        case = read(file)
        task = case["task_id"]
        current = read(evidence/case["policy_file"])
        contexts = {p["context_hash"]: p for p in
                    (read(evidence/"p"/task/version) for version in ("v1.json", "v2.json"))}

        def scope(policy):
            return {"tests_sha256": digest(policy["tests"]),
                    "config_sha256": digest({k: v for k, v in policy["context"].items() if k != "tests"})}

        rows = []
        for index, record in enumerate(case["records"]):
            candidate = record["candidate_id"]
            source = current["sources"][candidate]
            original = contexts[record["context_hash"]]
            # The requested suite is still the full suite when logs are incomplete.
            status = truth(record, original, evidence)
            mapping = {"COMPILE_ERROR": "compile_fail", "FAIL": "functional_fail",
                       "PASS": "pass", "TIMEOUT": "timeout", "PARTIAL": "missing_log",
                       "UNKNOWN": "tool_error"}
            verdict = mapping[status]
            if status == "UNKNOWN" and any(not (evidence/a["path"]).is_file()
                    for s in record["suites"].values() for a in s["artifacts"].values()):
                verdict = "missing_log"
            if source != record["source_sha256"]:
                verdict = "tool_error"
            rows.append(dict(candidate_id=f"{candidate}@{index}", rtl_sha256=source, **scope(original),
                             status=verdict, source_id=candidate, raw_state=status))
        groups.append(dict(group_id=case["case_id"], candidates=rows, required=scope(current),
                           origin="tool" if case["origin"] == "actual_tool_records_reordered" else "synthetic",
                           provenance=case["origin"], source_file=entry["file"], scenario=case["scenario"]))
    return {"schema_version": 1, "groups": groups}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--with-archive", action="store_true")
    opt = ap.parse_args()
    opt.out.mkdir(parents=True, exist_ok=False)
    builders = {"stress": artificial}
    if opt.with_archive:
        builders["extended"] = convert
    for name, build in builders.items():
        doc = build()
        replay.validate_records(doc)
        write(opt.out/f"{name}.json", doc)
        print(name, len(doc["groups"]), "groups")


if __name__ == "__main__":
    main()
