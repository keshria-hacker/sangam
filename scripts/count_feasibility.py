"""Count + validate the Packet 0 feasibility matrix and requirement totals.

Script-counted numbers only: matrix verdicts/efforts, FEATURE_TRACEABILITY
statuses, REQ-B requirement rows, ALL_GIVEN_LINKS numbered rows.
Exits non-zero on any integrity failure (missing evidence path, bad
verdict/effort, duplicate id, empty licence/acceptance/current-state).
"""
from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "docs/planning/packet0/FEASIBILITY_MATRIX.json"


def main() -> int:
    doc = json.loads(MATRIX.read_text(encoding="utf-8"))
    meta, rows = doc["meta"], doc["clusters"]
    errors: list[str] = []
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)):
        errors.append("duplicate cluster id")
    for r in rows:
        if r["verdict"] not in meta["verdicts"]:
            errors.append(f"{r['id']}: bad verdict {r['verdict']}")
        if r["effort"] not in meta["efforts"]:
            errors.append(f"{r['id']}: bad effort {r['effort']}")
        for field in ("cluster", "licence_route", "acceptance_test",
                      "current_state", "source"):
            if not str(r.get(field, "")).strip():
                errors.append(f"{r['id']}: empty {field}")
        if not r["evidence_paths"]:
            errors.append(f"{r['id']}: no evidence paths")
        for p in r["evidence_paths"]:
            if not (ROOT / p).exists():
                errors.append(f"{r['id']}: evidence missing {p}")
    verdicts = collections.Counter(r["verdict"] for r in rows)
    efforts = collections.Counter(r["effort"] for r in rows)

    trace = json.loads((ROOT / "docs/planning/FEATURE_TRACEABILITY.json")
                       .read_text(encoding="utf-8"))
    trace_counts = collections.Counter(x["observed_status"] for x in trace)
    partial_ids = [x["feature_id"] for x in trace
                   if x["observed_status"] != "Implemented"]

    reqb = (ROOT / "docs/planning/requirements/REQ-B-BIG-APPS.md") \
        .read_text(encoding="utf-8")
    reqb_rows = re.findall(r"^\| ([A-J]\d+) \|", reqb, re.M)
    given = (ROOT / "docs/planning/ALL_GIVEN_LINKS.md") \
        .read_text(encoding="utf-8")
    given_rows = re.findall(r"^\| (\d+) \|", given, re.M)

    print(f"date: {meta['date']}")
    print(f"head: {meta['head']}")
    print(f"clusters: total {len(rows)} (" + ", ".join(
        f"{v} {verdicts[v]}" for v in meta["verdicts"]) + ")")
    print("effort: " + ", ".join(f"{e} {efforts[e]}" for e in meta["efforts"]))
    print(f"traceability: total {len(trace)} (" + ", ".join(
        f"{k} {v}" for k, v in sorted(trace_counts.items())) +
        f"); partials {', '.join(partial_ids)}")
    print(f"req_b_rows: {len(reqb_rows)}")
    print(f"given_link_rows: {len(given_rows)}")
    if errors:
        print("INTEGRITY ERRORS:", *errors, sep="\n- ")
        return 1
    print("integrity: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
