#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ $# -gt 1 ]]; then
  printf '%s\n' 'Usage: bash run_all.sh [new-output-directory]' >&2
  exit 1
fi
python=${PYTHON:-python3}
out=${1:-student_results/rerun_$(date +%Y%m%d_%H%M%S)}
if [[ -e "$out" || -L "$out" ]]; then
  printf '%s\n' 'Choose an output directory that does not already exist.' >&2
  exit 1
fi
mkdir -p -- "$out"
"$python" -B experiments/course_t2/replay.py quickstart --out "$out/quickstart"
"$python" -B experiments/course_t2/replay.py baseline --out "$out/baseline"
"$python" -B experiments/course_t2/replay.py compare --impl ./my_method.py --out "$out/compare"
"$python" -B experiments/course_t2/replay.py compare --impl ./my_method_uncached.py --out "$out/compare_disabled"
"$python" -B -c 'import pathlib, sys, unittest
suite = unittest.defaultTestLoader.discover("tests", pattern="test_student_method.py")
with open(sys.argv[1], "w", encoding="utf-8") as log:
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
print(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"), end="")
raise SystemExit(0 if result.wasSuccessful() else 1)' "$out/unittest.log"
"$python" -B scripts/check_configs.py --out "$out/checks/configs.json"
"$python" -B scripts/check_coverage.py --out "$out/checks/coverage.json"
"$python" -B scripts/student_analysis_v2.py --no-figures --out "$out/analysis" --compare "$out/compare/per_group.json"
printf 'All public checks completed. Results: %s\n' "$out"
