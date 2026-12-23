#!/usr/bin/env python3
"""Count and validate the 122 given-entries same-rubric recount.

Totals in docs/planning/packet0/GIVEN_122_RECOUNT.md come from this
script's output; do not hand-type them. Run from the repo root:

    python3 scripts/count_given_recount.py [--json]
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECOUNT = ROOT / "docs/planning/packet0/GIVEN_122_RECOUNT.json"
STATUSES = ("have", "partial", "missing", "flagged", "not-required", "unverified")


def load(path: pathlib.Path = RECOUNT) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(data: dict, root: pathlib.Path = ROOT) -> list[str]:
    errors: list[str] = []
    entries = data["entries"]
    if [e["entry"] for e in entries] != list(range(1, 123)):
        errors.append("entries must be exactly #1-#122 in order")
    for e in entries:
        if e["status"] not in STATUSES:
            errors.append(f"#{e['entry']}: unknown status {e['status']!r}")
        if e["status"] == "have" and not (e["code_paths"] and e["test_paths"]):
            errors.append(f"#{e['entry']}: have without code+test pointer")
        if e["name_only"] and e["url"] is not None:
            errors.append(f"#{e['entry']}: name-only row carries a URL")
        for pointer in e["evidence"]:
            if not (root / pointer).is_file():
                errors.append(f"#{e['entry']}: evidence pointer not in tree: {pointer}")
    unverified = [e["entry"] for e in entries if e["status"] == "unverified"]
    if unverified != [117, 118, 119, 120, 121, 122]:
        errors.append(f"unverified must be name-only #117-#122, got {unverified}")
    not_required = [e["entry"] for e in entries if e["status"] == "not-required"]
    if not_required != [59, 100, 101, 109, 116]:
        errors.append(f"not-required must be duplicate/container rows, got {not_required}")
    unique = [e for e in entries if e["counts_in_unique"]]
    ids = [e["unique_project_id"] for e in unique]
    if len(ids) != len(set(ids)):
        errors.append("unique_project_id values repeat inside the unique denominator")
    if len(data["nested_97"]) != 30:
        errors.append("nested #97 must list 30 skills")
    if len(data["nested_98"]) != 10:
        errors.append("nested #98 must list 10 repos")
    for key in ("nested_97", "nested_98"):
        for item in data[key]:
            if item["status"] not in STATUSES:
                errors.append(f"{key} {item['name']}: unknown status {item['status']!r}")
            for pointer in item["evidence"]:
                if not (root / pointer).is_file():
                    errors.append(f"{key} {item['name']}: pointer not in tree: {pointer}")
    return errors


def counts(data: dict) -> dict:
    def tally(rows):
        c = collections.Counter(r["status"] for r in rows)
        return {s: c.get(s, 0) for s in STATUSES} | {"total": len(rows)}

    return {
        "date": data["meta"]["date"],
        "head": data["meta"]["head"],
        "entries_122": tally(data["entries"]),
        "unique_projects": tally([e for e in data["entries"] if e["counts_in_unique"]]),
        "nested_97_skills": tally(data["nested_97"]),
        "nested_98_repos": tally(data["nested_98"]),
    }


def render(result: dict) -> str:
    lines = [f"date: {result['date']}", f"head: {result['head']}"]
    for key in ("entries_122", "unique_projects", "nested_97_skills", "nested_98_repos"):
        row = result[key]
        parts = ", ".join(f"{s} {row[s]}" for s in STATUSES)
        lines.append(f"{key}: total {row['total']} ({parts})")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print counts as JSON")
    args = parser.parse_args()
    data = load()
    errors = validate(data)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    result = counts(data)
    print(json.dumps(result, indent=1) if args.json else render(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
