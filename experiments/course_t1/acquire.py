"""Generate frozen visible evidence using the Wit-HW artifact and R3E."""
import json
from pathlib import Path
import re
import shutil
import sys

from r3e.knowledge.feedback import compare_traces, evidence_window


COMMENT_OR_STRING = re.compile(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/')


def mask_comments(source):
    def mask(match):
        text = match[0]
        if text.startswith('"'):
            return text
        return re.sub(r"[^\r\n]", " ", text)

    return COMMENT_OR_STRING.sub(mask, source)


def copy_logs(work, output):
    for path in sorted((work / "sim-tmp").glob("*/*/*.log")):
        shutil.copy2(path, output / f"{path.parent.name}-{path.name}")


def acquire(case_info, output, work, config):
    from Input_Generator_Verilator import Tarsel_Input_Generator_Verilator
    from Input_Simulator_Verilator import Tarsel_Input_Simulator_Verilator
    from Tarsel_Bug_Loc_Verilator import Tarsel_Bug_Loc_Verilator
    from verilator_coverage import read_line_coverage

    data = json.loads(Path(case_info).read_text())
    case_dir = work / "data" / data["case_name"]
    generator = Tarsel_Input_Generator_Verilator(str(work / "data"), case_info)
    try:
        generator.generate_tarsel_input(config["delta_F"], config["delta_f"])
        inputs = generator.get_input_files()
        oracle = Tarsel_Input_Simulator_Verilator(str(work / "data"), inputs, case_info)
        oracle.sim_buggy_and_correct_designs()

        results = oracle.get_sim_data()
        localizer = Tarsel_Bug_Loc_Verilator(str(work / "data"), case_info, inputs, results)
        matrix, coverage = localizer.get_cov_matrix()
        errors = localizer.get_error_matrix()
        coverage_keys = [key for key, _ in coverage]
        for _, _, coverage_path in localizer.get_sorted_result_files():
            if [key for key, _ in read_line_coverage(coverage_path)] != coverage_keys:
                raise ValueError("coverage point identities changed between prefixes")

        gold_path = next((case_dir / "sim").glob("correct-init-*-output-signals.txt"))
        bug_path = next((case_dir / "sim").glob("buggy-init-*-output-signals.txt"))
        expected = gold_path.read_text()
        observed = bug_path.read_text()
        if expected.splitlines()[0] != observed.splitlines()[0]:
            raise ValueError("expected/observed CSV headers differ")
        feedback = compare_traces(expected, observed)
        if not feedback.divergences:
            raise ValueError("R3E did not observe a visible functional divergence")
        if not any(errors):
            raise ValueError("Tarsel found no failing sampled interval")

        sources = {Path(p).name: Path(p).as_posix()
                   for p in [data["buggy_design"], *data.get("include_files", [])]}
        if "testbench.sv" in sources:
            raise ValueError("DUT filename collides with the simulation testbench")
        rtl = {p: mask_comments(Path(p).read_text()) for p in sources.values()}
        points = []
        candidates = {}
        for key in coverage_keys:
            fields = dict(item.strip().split(": ", 1) for item in key.split("|") if ": " in item)
            position = None
            if fields["f"] in sources:
                file = sources[fields["f"]]
                line = int(fields["l"])
                if not 1 <= line <= len(rtl[file].splitlines()):
                    raise ValueError(f"invalid DUT coverage position {file}:{line}")
                position = {"file": file, "line": line}
                candidates.setdefault((file, line), position)
            points.append({"position": position, "coverage_key": key})

        payload = {
            "schema": 1,
            "rtl": rtl,
            "workload": Path(data["bug_trigger_input"]).read_text(),
            "input_signals": data["input_signals"],
            "expected_trace": expected,
            "observed_trace": observed,
            "visible_feedback": feedback.to_dict(),
            "evidence_window": evidence_window(expected, observed),
            "sample_endpoints": [int(Path(path).stem.split("=")[-1]) for path in inputs],
            "interval_failures": errors,
            "interval_coverage": matrix,
            "coverage_points": points,
            "candidates": list(candidates.values()),
            "top_k": config["top_k"],
        }
        (output / "evidence.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        return "ok" if candidates else "no_candidates"
    except AssertionError as exc:
        if str(exc) == "initial input didn't trigger bug":
            return "no_trigger"
        raise
    finally:
        copy_logs(work, output)
        if (case_dir / "sim").is_dir():
            shutil.copytree(case_dir / "sim", output / "simulation")
        if (case_dir / "inputs").is_dir():
            shutil.copytree(case_dir / "inputs", output / "sampled_inputs")


if __name__ == "__main__":
    case_info, output, work, config_path, upstream = sys.argv[1:]
    sys.path[:0] = [str(Path(upstream) / name) for name in ("tarsel", "simulator")]
    config = json.loads(Path(config_path).read_text())
    status = acquire(case_info, Path(output), Path(work), config)
    (Path(output) / "acquisition.json").write_text(json.dumps({"status": status}) + "\n")
