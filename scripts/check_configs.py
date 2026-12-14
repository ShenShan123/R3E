"""Exercise adjacent JSON configurations through the unchanged course runner.

Run from the repository root: python -B scripts/check_configs.py
The same standalone module is copied to a temporary directory and loaded once
with replay.load_method. Only its adjacent JSON changes between full replays.
Repository student_config.json, my_method.py, records and scorer are read-only.
The four bundled configs/*.json samples are inputs and are never regenerated.
"""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from experiments.course_t2 import replay


METHOD = ROOT / "my_method.py"
DEFAULT_CONFIG = ROOT / "student_config.json"
RECORDS = ROOT / "experiments/course_t2/fixtures/records.json"
SCORER = ROOT / "experiments/course_t2/replay.py"
SAMPLES = ROOT / "configs"


def relative(path):
    """Keep portable repository-relative references; external outputs use null."""
    try:
        return Path(path).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return None


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def comparable(row):
    """Compare semantics and actual calls, excluding reasons and replay time."""
    return {
        "candidate_id": row["decision"]["candidate_id"],
        "status": row["decision"]["status"],
        **{key: row[key] for key in (
            "group_id", "selected_recorded_status", "accepted", "false_accept",
            "lost_pass", "verification_requests", "repeated_identity_requests", "verification_order",
        )},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path,
                        default=ROOT / "student_results/v2_checks/configs.json")
    args = parser.parse_args()
    output = args.out.resolve()
    protected = {path.resolve() for path in (METHOD, DEFAULT_CONFIG, RECORDS, SCORER, Path(__file__))}
    protected.update((SAMPLES / f"{name}.json").resolve()
                     for name in ("disabled", "fifo_b3", "reserve_b3", "default"))
    if output in protected:
        parser.error("--out must not overwrite source inputs, this script or generated configuration samples")

    paths = {name: SAMPLES / f"{name}.json"
             for name in ("disabled", "fifo_b3", "reserve_b3", "default")}
    frozen_inputs = {relative(path): sha256(path)
                     for path in (METHOD, DEFAULT_CONFIG, RECORDS, SCORER, *paths.values())}
    document = json.loads(RECORDS.read_text(encoding="utf-8"))
    replay.validate_records(document)
    groups = document["groups"]
    default_bytes = DEFAULT_CONFIG.read_bytes()
    configurations = {name: json.loads(path.read_text(encoding="utf-8"))
                      for name, path in paths.items()}

    baseline_rows = [replay.evaluate(group, replay.latest_verified) for group in groups]
    baseline = replay.summarize(baseline_rows)
    results = {}
    with tempfile.TemporaryDirectory(prefix="course_t2_config_check_") as directory:
        copied_module = Path(directory) / "my_method.py"
        adjacent_config = copied_module.with_name("student_config.json")
        copied_module.write_bytes(METHOD.read_bytes())
        # Load only once. Switching JSON must affect this same choose function.
        method = replay.load_method(copied_module)
        for name, config in configurations.items():
            adjacent_config.write_bytes(paths[name].read_bytes())
            rows = [replay.evaluate(group, method) for group in groups]
            results[name] = {
                "configuration_file": relative(paths[name]),
                "configuration": config,
                "summary": replay.summarize(rows),
                "per_group": rows,
            }

    fifo, reserved = results["fifo_b3"], results["reserve_b3"]
    checks = {
        "all_seven_public_groups_evaluated": len(groups) == 7 and all(
            len(result["per_group"]) == 7 for result in results.values()),
        "all_configurations_have_zero_strategy_errors": all(
            result["summary"]["strategy_errors"] == 0 for result in results.values()),
        "all_configurations_have_zero_false_accepts": all(
            result["summary"]["false_accept"] == 0 for result in results.values()),
        "disabled_equals_original_baseline": [comparable(row) for row in baseline_rows] == [
            comparable(row) for row in results["disabled"]["per_group"]],
        "default_sample_matches_student_config_bytes": paths["default"].read_bytes() == default_bytes,
        "default_preserves_baseline_passes": (
            results["default"]["summary"]["accepted"] == baseline["accepted"]
            and results["default"]["summary"]["lost_pass"] == baseline["lost_pass"]),
        "default_reduces_verification_requests": (
            results["default"]["summary"]["verification_requests"] < baseline["verification_requests"]),
        "both_budget_policies_respect_per_group_cap": all(
            row["verification_requests"] <= 3
            for result in (fifo, reserved) for row in result["per_group"]),
        "budget_policies_have_equal_actual_total_requests": (
            fifo["summary"]["verification_requests"] == reserved["summary"]["verification_requests"]),
        "repository_inputs_unchanged": all(
            sha256(ROOT / path) == digest for path, digest in frozen_inputs.items()),
    }
    report = {
        "schema_version": 1,
        "mode": "fixed_record_replay_adjacent_configuration_check",
        "output_file": relative(output),
        "inputs_sha256": frozen_inputs,
        "configuration_loading": "one temporary module loaded once via official replay.load_method; adjacent JSON switched between complete seven-group replays",
        "cost_scope": "verification callback requests; policy_replay_ns includes adjacent JSON reads and is not simulator wall time",
        "baseline": {"summary": baseline, "per_group": baseline_rows},
        "configurations": results,
        "budget_comparison": {
            "per_group_cap": 3,
            "fifo_summary": fifo["summary"],
            "reserve_novel_summary": reserved["summary"],
            "reserve_minus_fifo": {key: reserved["summary"][key] - fifo["summary"][key]
                                   for key in ("accepted", "false_accept", "lost_pass", "verification_requests")},
            "per_group": [{
                "group_id": left["group_id"],
                "fifo_accepted": left["accepted"], "reserve_accepted": right["accepted"],
                "fifo_verification_order": left["verification_order"],
                "reserve_verification_order": right["verification_order"],
            } for left, right in zip(fifo["per_group"], reserved["per_group"])],
        },
        "checks": checks,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": relative(output),
        "configurations": {name: result["summary"] for name, result in results.items()},
        "checks": checks,
    }, indent=2))
    if not all(checks.values()):
        raise SystemExit("configuration integration checks failed; inspect the JSON report")


if __name__ == "__main__":
    main()
