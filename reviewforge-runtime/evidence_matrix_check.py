"""Optional structural checks for review evidence ledgers. No external dependencies."""
import csv
import json
import sys
from pathlib import Path

FIELDS = ("study source locator task cohort role holdout count_unit scale "
          "estimation execution timing endpoint notes").split()
UNKNOWN = {"unknown", "outside_scope"}


def check(rows):
    studies, keys = set(), set()
    for number, raw in enumerate(rows, 2):
        def require(ok, message):
            if not ok:
                raise ValueError(f"row {number}: {message}")

        require(None not in raw, "extra CSV values")
        r = {k: (raw.get(k) or "").strip() for k in FIELDS}
        for k, value in r.items():
            require(value, f"missing {k}")
        for k in ("study", "task", "source", "locator", "endpoint"):
            require(r[k] not in UNKNOWN, f"unresolved {k}")
        key = (r["study"], r["task"], r["cohort"], r["role"])
        require(key not in keys, "duplicate evaluation")
        keys.add(key)
        studies.add(r["study"])
        role = r["role"]
        require(role in {"fit", "adaptation", "test", "simulation", "control"}, "role")
        count = r["holdout"]
        if count in UNKNOWN:
            require(r["count_unit"] == count, "missing count / unit mismatch")
        else:
            require(count.isascii() and count.isdigit() and int(count) > 0, "holdout")
            require(r["count_unit"] in {"runs", "per_split"}, "count unit")
            require(role == "test", "separate held-out testing from other roles")
        action, timing = r["execution"], r["timing"]
        require(action in UNKNOWN | {"yes", "no", "unreported"}, "execution")
        require((role == "control") == (action == "yes"), "live control requires confirmed execution")
        if role == "control":
            require(timing in {"within_run", "between_runs"}, "specify action timing")
        else:
            require(timing in UNKNOWN | {"unreported"}, "action timing without execution")
        if role == "simulation":
            require(action == "no", "simulation requires execution=no")
    if not keys:
        raise ValueError("empty ledger")
    return {"studies": len(studies), "evaluations": len(keys),
            "source_verification": "not_assessed", "visual_review": "not_assessed"}


def read(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        if len(set(headers)) != len(headers) or not set(FIELDS).issubset(headers):
            raise ValueError("duplicate or missing CSV headers")
        return check(reader)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python evidence_matrix_check.py ledger.csv")
    print(json.dumps(read(sys.argv[1]), indent=2))
