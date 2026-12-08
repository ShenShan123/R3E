#!/usr/bin/env bash
set -euo pipefail

if [[ "$(uname -s)-$(uname -m)" != Linux-x86_64 ]]; then
  echo "This recipe uses the pinned Linux x86-64 build." >&2
  exit 2
fi
env_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
install_dir=${1:-"$env_dir/../.t1-env/toolchain"}
mkdir -p -- "$install_dir"
install_dir=$(cd -- "$install_dir" && pwd)
suite="$install_dir/oss-cad-suite"
expected_verilator='Verilator 5.035 devel rev v5.034-106-ge6a997e31'

if [[ ! -e "$suite" ]]; then
  staging=$(mktemp -d "$install_dir/.oss-cad.XXXXXX")
  trap 'rm -rf -- "$staging"' EXIT
  url=https://github.com/YosysHQ/oss-cad-suite-build/releases/download/2025-03-30/oss-cad-suite-linux-x64-20250330.tgz
  curl --fail --show-error --location --retry 2 "$url" -o "$staging/suite.tgz"
  tar -xzf "$staging/suite.tgz" -C "$staging"
  "$staging/oss-cad-suite/bin/verilator" --version | grep -Fx -- "$expected_verilator"
  mv -T -- "$staging/oss-cad-suite" "$suite"
fi

"$suite/bin/verilator" --version | grep -Fx -- "$expected_verilator"
printf 'Run: export PATH=%q:"$PATH"\n' "$suite/bin:$suite/py3bin"
