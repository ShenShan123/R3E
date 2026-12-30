"""Run the pinned R3E public comparison, ablation, budget, stress, and timing studies."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import subprocess
import sys

from benchmark_replay import benchmark_replay
from export_evidence import export_comparison, read_json
from study_ablation_budget import (
    run_ablation,
    run_budget_comparison,
    run_stress_benchmark,
)


ROOT = Path(__file__).resolve().parent


def portable_path(path, directory):
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        pass
    try:
        return f"{{out}}/{resolved.relative_to(directory).as_posix()}"
    except ValueError:
        return resolved.name


def run_python(args, log):
    try:
        with log.open("wb") as output:
            subprocess.run(
                [sys.executable, "-B", "-X", "utf8", *args],
                cwd=ROOT, stdout=output, stderr=subprocess.STDOUT, check=True,
            )
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"Command failed with exit code {error.returncode}. See {log}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="New directory for output evidence")
    args = parser.parse_args()
    directory = args.out.resolve()
    directory.mkdir(parents=True, exist_ok=False)

    config_file = ROOT / "evaluation_config.json"
    config = read_json(config_file)
    course_directory = ROOT / "reference"
    if not (course_directory / "replay.py").is_file():
        course_directory = ROOT.parent
    replay = course_directory / "replay.py"
    records_path = course_directory / config["records"]
    tool_runs_path = course_directory / config["teacher_tool_runs"]
    method = ROOT / config["reuse_module"]
    no_reuse = ROOT / config["no_reuse_module"]
    example = ROOT / config["minimal_example"]
    timing = config["timing"]

    hashes = {
        name: sha256(path.read_bytes()).hexdigest()
        for name, path in (
            ("official_replay", replay),
            ("official_records", records_path),
            ("official_tool_runs", tool_runs_path),
            ("student_method", method),
            ("no_reuse_module", no_reuse),
            ("evaluation_config", config_file),
            ("runner", Path(__file__)),
            ("timing_runner", ROOT / "benchmark_replay.py"),
            ("study_runner", ROOT / "study_ablation_budget.py"),
        )
    }
    public_args = ["--records", str(records_path)]
    commands = {
        "quickstart": [str(replay), "quickstart", *public_args],
        "baseline": [str(replay), "baseline", *public_args, "--out", str(directory / "baseline")],
        "comparison": [str(replay), "compare", *public_args, "--impl", str(method),
                       "--out", str(directory / "comparison")],
        "reuse_disabled": [str(replay), "compare", *public_args, "--impl", str(no_reuse),
                           "--out", str(directory / "reuse_disabled")],
        "minimal_example": [str(replay), "compare", "--records", str(example),
                            "--impl", str(method), "--out", str(directory / "minimal_example")],
        "boundary_tests": ["-m", "unittest", "discover", "-s", "tests", "-v"],
    }
    portable_commands = {
        name: [
            "python", "-B", "-X", "utf8",
            *(portable_path(Path(token), directory) if Path(token).is_absolute() else token for token in command),
        ]
        for name, command in commands.items()
    }
    metadata = {
        "course_commit": config["course_commit"],
        "python": platform.python_version(),
        "system": platform.platform(),
        "sha256": hashes,
        "command_working_directory": "Directory containing README.md",
        "output_placeholder": "{out} denotes the directory supplied to --out",
        "timing": timing,
        "commands": portable_commands,
    }
    (directory / "environment.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    for name, command in commands.items():
        run_python(command, directory / f"{name}.log")

    records = read_json(records_path)
    tool_runs = read_json(tool_runs_path)
    report = export_comparison(directory, records, tool_runs, config["baseline_method"])
    run_ablation(replay, records, directory)
    run_budget_comparison(replay, records, directory)
    run_stress_benchmark(replay, directory)
    benchmark_replay(
        replay, records, directory,
        warmup=timing["warmup"], repeats=timing["repeats"],
    )

    formal = report["results"][config["baseline_method"]]
    student = report["results"]["student"]
    if not report["comparison"]["meets_course_improvement"]:
        raise SystemExit(f"The policy missed the public improvement criterion. See {directory}")
    print(f"Verification requests: {formal['verification_requests']} -> {student['verification_requests']}")
    print(f"Passing groups: {formal['accepted']} -> {student['accepted']} of {student['groups']}")
    print(f"Student false accepts: {student['false_accept']}. Lost passing groups: {student['lost_pass']}.")
    print("Reuse-disabled control matched the official baseline in every group.")
    print("Exported ablation_summary.csv, budget_comparison.csv, stress_benchmark.csv, and timing benchmarks.")
    print(f"Evidence: {directory}")


if __name__ == "__main__":
    main()
