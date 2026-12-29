#!/usr/bin/env bash
# 一键运行本题所有验证；输出写入新建目录。
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:-$ROOT/validation_out_$(date +%Y%m%d_%H%M%S)}"
if [[ -e "$OUT" ]]; then
  echo "输出目录已存在：$OUT" >&2
  exit 1
fi
mkdir -p "$OUT"
cd "$ROOT"

echo "[1/9] 单元与集成测试"
python3 -m unittest -v test_my_method > "$OUT/tests.log" 2>&1

echo "[2/9] 最小样例"
python3 demo_form_c.py > "$OUT/demo.log" 2>&1

echo "[3/9] 官方 quickstart"
python3 replay.py quickstart > "$OUT/quickstart.log" 2>&1

echo "[4/9] 官方基线"
python3 replay.py baseline --out "$OUT/baseline" > "$OUT/baseline.log" 2>&1

echo "[5/9] 本策略对照"
python3 replay.py compare --impl ./my_method.py --out "$OUT/compare" > "$OUT/compare.log" 2>&1

echo "[6/9] 逐组统计与重复计时"
python3 run_t2c_experiment.py --impl ./my_method.py --out "$OUT/experiment" --timing-repeats 1000 > "$OUT/experiment.log" 2>&1

echo "[7/9] 机制拆解"
python3 ablation_form_c.py --out "$OUT/experiment/ablation.json" > "$OUT/ablation.log" 2>&1

echo "[8/9] 扩展验证（97,655 穷举 + 5,000 随机序列）"
python3 extended_validation.py --out "$OUT/extended_validation.json" > "$OUT/extended_validation.log" 2>&1

echo "[9/9] 汇总检查"
python3 - "$OUT" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
summary = json.loads((out / "compare" / "summary.json").read_text())
ext = json.loads((out / "extended_validation.json").read_text())
print("输出目录:", out)
print("测试:", (out / "tests.log").read_text().splitlines()[-1])
print("comparison:", json.dumps(summary["comparison"], ensure_ascii=False))
print("逐组结果:", out / "experiment" / "per_group.csv")
print("扩展验证组数:", ext["checked_groups"], "失败:", len(ext["failures"]))
if ext["failures"]:
    raise SystemExit(1)
PY
