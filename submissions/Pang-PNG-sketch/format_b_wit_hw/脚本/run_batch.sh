#!/usr/bin/env bash
# Reproducible 10-defect batch for Tarsel vs. Wit-HW.
# Both tools receive the identical case configuration (including its original
# bug-trigger input).  The tools' own test-generation procedures remain
# unchanged.  This script never reads the manually checked fault labels.

set -u

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

ITER=10
DELTA_F=2
DELTA_f=1
TIMEOUT_SECONDS=180
RUN_TAG="formal_10_iter${ITER}"

LOG_DIR="logs/${RUN_TAG}"
TARSEL_DATA="example/${RUN_TAG}/tarsel"
WITHW_DATA="example/${RUN_TAG}/withw"
STATUS_FILE="${LOG_DIR}/status.tsv"

CASES=(
  "alu_1|buggy_designs/alu/bug-info-1.json"
  "alu_2|buggy_designs/alu/bug-info-2.json"
  "alu_3|buggy_designs/alu/bug-info-3.json"
  "alu_4|buggy_designs/alu/bug-info-4.json"
  "counter-1|buggy_designs/counter/bug-info-1.json"
  "counter-2|buggy_designs/counter/bug-info-2.json"
  "counter-3|buggy_designs/counter/bug-info-3.json"
  "fsm_16-1|buggy_designs/fsm_16/bug-info-1.json"
  "fsm_16-2|buggy_designs/fsm_16/bug-info-2.json"
  "fsm_16-3|buggy_designs/fsm_16/bug-info-3.json"
)

mkdir -p "${LOG_DIR}/tarsel" "${LOG_DIR}/withw" "$TARSEL_DATA" "$WITHW_DATA"
printf 'algorithm\tcase_id\tcase_info\tstatus\telapsed_seconds\texit_code\tlog_file\n' > "$STATUS_FILE"

printf '%s\n' \
  'Benchmark cases: 10 (ALU 4, Counter 3, FSM 3)' \
  "Wit-HW iterations: ${ITER}" \
  "Tarsel delta_F: ${DELTA_F}" \
  "Tarsel delta_f: ${DELTA_f}" \
  "Per-case timeout: ${TIMEOUT_SECONDS} seconds" \
  'Shared input: each tool receives the same bug-info JSON and its configured initial bug-trigger input.' \
  > "${LOG_DIR}/run_config.txt"

run_one() {
  local algorithm="$1"
  local case_id="$2"
  local case_info="$3"
  local log_file="$4"
  shift 4
  local started ended elapsed exit_code status

  printf '\n=== %s | %s ===\n' "$algorithm" "$case_id"
  started=$(date +%s)
  timeout "${TIMEOUT_SECONDS}" "$@" >"$log_file" 2>&1
  exit_code=$?
  ended=$(date +%s)
  elapsed=$((ended - started))

  if [ "$exit_code" -eq 0 ]; then
    status="success"
  elif [ "$exit_code" -eq 124 ]; then
    status="timeout"
  else
    status="error"
  fi

  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$algorithm" "$case_id" "$case_info" "$status" "$elapsed" "$exit_code" "$log_file" \
    >> "$STATUS_FILE"
  printf '%s: %s (%ss; log: %s)\n' "$algorithm" "$status" "$elapsed" "$log_file"
}

for entry in "${CASES[@]}"; do
  case_id="${entry%%|*}"
  case_info="${entry#*|}"

  run_one "tarsel" "$case_id" "$case_info" "${LOG_DIR}/tarsel/${case_id}.log" \
    python3 tarsel/run_case.py \
      --case_info_file "$case_info" \
      --data_dir "$TARSEL_DATA" \
      --delta_F "$DELTA_F" \
      --delta_f "$DELTA_f"

  run_one "wit_hw" "$case_id" "$case_info" "${LOG_DIR}/withw/${case_id}.log" \
    python3 withw/run.py \
      --case_info_file "$case_info" \
      --data_dir "$WITHW_DATA" \
      --iter "$ITER"
done

printf '\nBatch complete. Status table: %s\n' "$STATUS_FILE"
