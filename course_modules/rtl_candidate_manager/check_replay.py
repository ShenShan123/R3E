"""Replay the official public set and compare it with the saved course T2 runs."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
SCORER = HERE.parents[1] / "experiments" / "course_t2" / "replay.py"


def without_timing(value):
    if isinstance(value, dict):
        return {k: without_timing(v) for k, v in value.items() if k != "policy_replay_ns"}
    if isinstance(value, list):
        return [without_timing(v) for v in value]
    return value


def replay(folder, module, out):
    command = [sys.executable, "-B", "-X", "utf8", str(SCORER), "compare",
               "--impl", str(HERE / module), "--out", str(out)]
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    data = {}
    for name in ("per_group.json", "summary.json"):
        live = json.loads((out / name).read_text(encoding="utf-8"))
        saved = json.loads((HERE / "evidence" / folder / name).read_text(encoding="utf-8"))
        if without_timing(live) != without_timing(saved):
            raise SystemExit(f"Public replay differs from evidence/{folder}/{name}")
        data[name] = live
    return data["per_group.json"], data["summary.json"]["results"]


def main():
    with TemporaryDirectory() as tmp:
        first, summary = replay("compare", "my_method.py", Path(tmp) / "compare")
        latest, alternate = replay("latest", "latest_mode.py", Path(tmp) / "latest")

    print("Group                         baseline   first  rollback    first ID / rollback ID")
    for base, early, full in zip(first["latest_verified"], first["student"],
                                 latest["student"], strict=True):
        ids = [row["decision"]["candidate_id"] or "-" for row in (early, full)]
        print(f'{base["group_id"]:<30}{base["verification_requests"]:>8}'
              f'{early["verification_requests"]:>8}{full["verification_requests"]:>10}'
              f'    {ids[0]} / {ids[1]}')
    print("\nPolicy                  accepted   false   lost   requests  repeats   live ns")
    for label, result in (("latest_verified", summary["latest_verified"]),
                          ("first", summary["student"]),
                          ("rollback", alternate["student"]),
                          ("last_candidate_control", summary["last_candidate_control"])):
        print(f'{label:<24}{result["accepted"]:>5}/{result["groups"]}  '
              f'{result["false_accept"]:>6}{result["lost_pass"]:>7}'
              f'{result["verification_requests"]:>11}{result["repeated_identity_requests"]:>9}'
              f'{result["policy_replay_ns"]:>10}')
    print("Both replays match the recorded decisions, calls and totals (timings excluded).")


if __name__ == "__main__":
    main()
