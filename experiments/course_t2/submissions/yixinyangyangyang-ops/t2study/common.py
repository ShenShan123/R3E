from pathlib import Path
import csv
import hashlib
import json
import statistics

MODULE_ROOT = Path(__file__).resolve().parents[1]


def _find_repo_root(start):
    for candidate in (start, *start.parents):
        if (candidate / "experiments/course_t2/replay.py").is_file():
            return candidate
    raise FileNotFoundError(f"Cannot locate experiments/course_t2/replay.py above {start}")


REPO_ROOT = _find_repo_root(MODULE_ROOT)
BASE = MODULE_ROOT
T2 = REPO_ROOT / "experiments/course_t2"
DATA = T2 / "fixtures/records.json"
EVIDENCE = MODULE_ROOT / "evidence"
COMMIT = "7d00194161f6fc27c47d6c614c3a4e17bd627706"
MEIC = "5ad0d8a82efdcf8a93fdf99b2cdbbbe4981665c6"
IDENTITY = ("rtl_sha256", "tests_sha256", "config_sha256")


def require(condition, context):
    if not condition:
        raise ValueError(f"Consistency check failed: {context}")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(value, out, indent=2, ensure_ascii=False)
        out.write("\n")


def table(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def visible(group):
    return [{k: row[k] for k in ("candidate_id", *IDENTITY)}
            for row in group["candidates"]]


def timing_stats(values):
    data = sorted(values)
    return {"median": statistics.median(data), "p95_nearest_rank": data[(95*len(data)-1)//100],
            "min": data[0], "max": data[-1]}
