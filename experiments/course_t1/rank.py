"""Run the default author ranker or a course module on the same evidence."""
from contextlib import redirect_stdout
import importlib.util
import json
from pathlib import Path
import sys
from time import perf_counter_ns


def tarsel_rank(evidence, upstream):
    sys.path[:0] = [str(upstream / name) for name in ("tarsel", "simulator")]
    from Tarsel_Bug_Loc_Verilator import Tarsel_Bug_Loc_Verilator

    scores = Tarsel_Bug_Loc_Verilator.cal_suspicious(
        None, evidence["interval_coverage"], evidence["interval_failures"]
    )
    indices = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    points = evidence["coverage_points"]
    full = [dict(points[index], score=scores[index]) for index in indices]
    seen = set()
    positions = []
    for point in full:
        position = point["position"]
        if position is None:
            continue
        key = position["file"], position["line"]
        if key not in seen:
            seen.add(key)
            positions.append(position)
    return positions, full


def student_rank(evidence, module_path):
    spec = importlib.util.spec_from_file_location("course_t1_impl", module_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    sys.path.insert(0, str(module_path.parent))
    spec.loader.exec_module(module)
    return module.rank(evidence)


if __name__ == "__main__":
    evidence_path, kind, implementation = sys.argv[1:]
    evidence = json.loads(Path(evidence_path).read_text())
    start = perf_counter_ns()
    with redirect_stdout(sys.stderr):
        if kind == "tarsel":
            positions, coverage_ranking = tarsel_rank(evidence, Path(implementation))
        else:
            positions, coverage_ranking = student_rank(evidence, Path(implementation)), None
    elapsed = perf_counter_ns() - start
    print(json.dumps({"positions": positions, "coverage_ranking": coverage_ranking, "rank_ns": elapsed},
                     allow_nan=False))
