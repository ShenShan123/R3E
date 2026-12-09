#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

if [[ ${1:-} == t2 ]]; then
  shift
  exec bash "$root/experiments/course_t2/run.sh" "$@"
fi

course="$root/experiments/course_t1"
suite="$course/.t1-env/toolchain/oss-cad-suite"

if [[ -x "$suite/bin/verilator" ]]; then
  export PATH="$suite/bin:$suite/py3bin:$PATH"
fi

if [[ ${1:-} == t1 && ${2:-} == quickstart ]]; then
  shift 2
  if ! command -v verilator >/dev/null; then
    bash "$course/env/install-oss-cad.sh"
    export PATH="$suite/bin:$suite/py3bin:$PATH"
  fi
  bash "$course/run.sh" t1 setup
  exec bash "$course/run.sh" t1 smoke "$@"
fi

exec bash "$course/run.sh" "$@"
