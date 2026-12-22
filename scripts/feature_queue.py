"""Show Sangam's requirement coverage and a short continuation queue."""

import argparse
import json
from collections import Counter
from itertools import islice
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "docs" / "planning" / "FEATURE_TRACEABILITY.json"
STATUSES = ("Implemented", "Partially implemented", "Not implemented", "Not audited")


def read_requirements():
    rows = json.loads(INDEX.read_text(encoding="utf-8"))
    expected = [f"SG-{index:04d}" for index in range(1, 734)]
    if [row["feature_id"] for row in rows] != expected:
        raise ValueError("Expected 733 sequential, unique requirement IDs")
    for row in rows:
        if row["observed_status"] not in STATUSES:
            raise ValueError(f"Invalid status for {row['feature_id']}")
        if row["observed_status"] != "Not audited" and not (row["evidence"] and row["tests"]):
            raise ValueError(f"Audited row is missing evidence or checks: {row['feature_id']}")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", action="append", help="Print the complete requirement as JSON. Repeat for more IDs.")
    parser.add_argument("--after", default="SG-0000", help="Start after this requirement ID")
    parser.add_argument("--limit", type=int, default=15, help="Maximum queued rows")
    parser.add_argument("--priority", choices=("P0", "P1", "P2", "P3"))
    parser.add_argument("--status", choices=STATUSES, default="Not audited")
    args = parser.parse_args()
    rows = read_requirements()
    if args.id:
        by_id = {row["feature_id"]: row for row in rows}
        unknown = [feature_id for feature_id in args.id if feature_id not in by_id]
        if unknown:
            parser.error("unknown requirement ID: " + ", ".join(unknown))
        print(json.dumps([by_id[feature_id] for feature_id in dict.fromkeys(args.id)], indent=2, ensure_ascii=False))
        return
    if args.limit < 0:
        parser.error("--limit must be non-negative")
    if args.after != "SG-0000" and args.after not in {row["feature_id"] for row in rows}:
        parser.error("--after must name an existing requirement")
    counts = Counter(row["observed_status"] for row in rows)
    print(", ".join(f"{counts[status]} {status.lower()}" for status in STATUSES))
    eligible = (
        row for row in rows
        if row["feature_id"] > args.after
        and row["observed_status"] == args.status
        and (args.priority is None or row["priority"] == args.priority)
    )
    for row in islice(eligible, args.limit):
        print(f"{row['feature_id']} {row['priority']} {row['feature_name']}")


if __name__ == "__main__":
    main()
