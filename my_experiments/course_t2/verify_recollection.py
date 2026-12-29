"""对比重新采集的 records.json 与 fixtures/records.json。"""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--collected", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    fixtures = json.loads(args.fixtures.read_text())
    collected = json.loads(args.collected.read_text())
    out = {
        "fixtures": str(args.fixtures),
        "collected": str(args.collected),
        "group_order_equal": (
            [g["group_id"] for g in fixtures["groups"]]
            == [g["group_id"] for g in collected["groups"]]
        ),
        "groups": [],
    }
    all_ok = out["group_order_equal"]

    for frozen, live in zip(fixtures["groups"], collected["groups"]):
        frozen_ids = [c["candidate_id"] for c in frozen["candidates"]]
        live_ids = [c["candidate_id"] for c in live["candidates"]]
        frozen_status = [c["status"] for c in frozen["candidates"]]
        live_status = [c["status"] for c in live["candidates"]]
        entry = {
            "group_id": frozen["group_id"],
            "origin": frozen["origin"],
            "candidate_ids_equal": frozen_ids == live_ids,
            "statuses_equal": frozen_status == live_status,
            "tests_sha256_equal": (
                frozen["required"]["tests_sha256"]
                == live["required"]["tests_sha256"]
            ),
            "config_sha256_equal": (
                frozen["required"]["config_sha256"]
                == live["required"]["config_sha256"]
            ),
            "frozen_statuses": frozen_status,
            "collected_statuses": live_status,
        }
        if frozen["origin"] == "synthetic":
            entry["synthetic_group_identical"] = frozen == live
            ok = (
                entry["candidate_ids_equal"]
                and entry["statuses_equal"]
                and entry["synthetic_group_identical"]
            )
        else:
            ok = (
                entry["candidate_ids_equal"]
                and entry["statuses_equal"]
                and entry["tests_sha256_equal"]
            )
        entry["ok"] = ok
        all_ok = all_ok and ok
        out["groups"].append(entry)

    out["all_ok"] = all_ok
    text = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text)
    if not all_ok:
        raise SystemExit("fresh collection does not match frozen fixtures")


if __name__ == "__main__":
    main()
