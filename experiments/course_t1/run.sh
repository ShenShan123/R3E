#!/usr/bin/env bash
set -euo pipefail
if [[ ${1:-} != t1 ]]; then
  echo "Usage: bash run.sh t1 {setup|smoke|baseline|compare|score|wit-hw-smoke} [options]" >&2
  exit 2
fi
shift
exec python3 "$(dirname -- "${BASH_SOURCE[0]}")/course.py" "$@"
