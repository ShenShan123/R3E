#!/usr/bin/env bash
set -euo pipefail

env_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
python3 -c 'import sys; assert sys.version_info[:2] == (3, 11), "Use Python 3.11 for this lockfile"'
venv=${1:-"$env_dir/../.t1-env/wit-hw-python"}
python3 -m venv "$venv"
python="$venv/bin/python"
"$python" -m ensurepip --default-pip
"$python" -m pip install -r "$env_dir/wit-hw-requirements.txt"
"$python" -m pip install --no-build-isolation fastdtw==0.3.4
"$python" -c 'import numpy, scipy, fastdtw'
printf 'Run: source %q\n' "$venv/bin/activate"
