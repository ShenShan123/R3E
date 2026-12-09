#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ ${1:-} == collect ]]; then
  shift
  exec python3 "$root/collect.py" "$@"
fi

exec python3 "$root/replay.py" "$@"
