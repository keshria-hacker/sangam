"""Validate docs/planning/REFERENCE_INVENTORY.json (SG-0113).

The inventory records 95 reference projects (counted 2026-12-20;
23 reviewed / 43 mentioned-only / 29 not-reviewed — largely
2026-12-05/09, stale for given references #106-#122, which are
recorded in ALL_GIVEN_LINKS.md / REQ-D..REQ-L / fix46 instead;
see REFERENCE_ASSESSMENT.md banner) with source URL, version/commit,
license evidence, purpose, architecture and extracted ideas. Every entry must
carry all six fields with either a value or an explicit audited marker, plus a
``review_status`` in {reviewed, mentioned-only, not-reviewed} and a citation
(``reviewed_from``) for every reviewed entry. No review may be invented:
entries that were not substantively reviewed say so explicitly.

``review_status`` meanings (decision D3, RESUME.md "December 5 P0 cluster D
acceptance checklists"):
- reviewed: purpose, architecture and extracted ideas filled from a cited
  source (master-report finding or a dedicated analysed-doc section).
- mentioned-only: named in the research docs with no substantive findings.
- not-reviewed: absent from the research docs; retained as candidate index only.

Run: ``python scripts/check_reference_inventory.py`` (exit 0 = valid).
Used by tests/test_cluster_d_records.py.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "docs" / "planning" / "REFERENCE_INVENTORY.json"

REQUIRED_KEYS = {
    "repository",
    "source_url",
    "commit",
    "manifests",
    "license_evidence",
    "license",
    "purpose",
    "architecture",
    "decision",
    "review_status",
    "reviewed_from",
    "extracted_ideas",
}

REVIEW_STATUSES = {"reviewed", "mentioned-only", "not-reviewed"}
NOT_AUDITED = "Not audited"
NOT_REVIEWED_MARKER = "Not reviewed"


def check(inventory_path: Path = INVENTORY) -> list[str]:
    """Return a list of validation errors (empty = valid)."""
    errors: list[str] = []
    try:
        entries = json.loads(inventory_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        return [f"{inventory_path}: cannot load: {exc}"]
    if not isinstance(entries, list) or not entries:
        return [f"{inventory_path}: expected a non-empty list of entries"]
    seen: set[str] = set()
    for i, entry in enumerate(entries):
        where = f"entry {i} ({entry.get('repository', '?')})"
        if not isinstance(entry, dict):
            errors.append(f"{where}: not an object")
            continue
        missing = REQUIRED_KEYS - set(entry)
        if missing:
            errors.append(f"{where}: missing keys {sorted(missing)}")
        repo = entry.get("repository") or ""
        if repo in seen:
            errors.append(f"{where}: duplicate repository name")
        seen.add(repo)
        url = entry.get("source_url")
        if url is None:
            if "origin not recorded" not in str(entry.get("decision", "")).lower():
                errors.append(f"{where}: source_url is null but decision does not say 'origin not recorded'")
        elif not (isinstance(url, str) and url.startswith("https://")):
            errors.append(f"{where}: source_url must be an https URL or null (with the reason in decision)")
        commit = entry.get("commit")
        if commit is None:
            if "origin not recorded" not in str(entry.get("decision", "")).lower():
                errors.append(f"{where}: commit is null but decision does not say 'origin not recorded'")
        elif not (isinstance(commit, str) and len(commit) >= 7 and all(c in "0123456789abcdef" for c in commit)):
            errors.append(f"{where}: commit must be a hex revision or null (with the reason in decision)")
        if not isinstance(entry.get("manifests"), list):
            errors.append(f"{where}: manifests must be a list")
        if not isinstance(entry.get("license_evidence"), list):
            errors.append(f"{where}: license_evidence must be a list")
        if not entry.get("license_evidence") and "not legally assessed" not in str(entry.get("license", "")).lower():
            errors.append(f"{where}: no license evidence but license does not say 'not legally assessed'")
        status = entry.get("review_status")
        if status not in REVIEW_STATUSES:
            errors.append(f"{where}: review_status {status!r} not in {sorted(REVIEW_STATUSES)}")
            continue
        ideas = entry.get("extracted_ideas")
        if not isinstance(ideas, list):
            errors.append(f"{where}: extracted_ideas must be a list")
            continue
        if status == "reviewed":
            if entry.get("purpose") in (None, "", NOT_AUDITED) or entry.get("architecture") in (None, "", NOT_AUDITED):
                errors.append(f"{where}: reviewed but purpose/architecture still 'Not audited'")
            if not ideas:
                errors.append(f"{where}: reviewed but extracted_ideas is empty")
            if not entry.get("reviewed_from"):
                errors.append(f"{where}: reviewed but reviewed_from citation is empty")
            if "reviewed" not in str(entry.get("decision", "")).lower():
                errors.append(f"{where}: reviewed but decision does not say so")
        else:
            if ideas:
                errors.append(f"{where}: {status} but extracted_ideas is non-empty (invented review)")
            if entry.get("reviewed_from"):
                errors.append(f"{where}: {status} but reviewed_from citation is set")
            if entry.get("purpose") not in (None, "", NOT_AUDITED) and NOT_REVIEWED_MARKER not in str(entry.get("purpose")):
                errors.append(f"{where}: {status} but purpose looks like a review finding")
            if entry.get("architecture") not in (None, "", NOT_AUDITED) and NOT_REVIEWED_MARKER not in str(entry.get("architecture")):
                errors.append(f"{where}: {status} but architecture looks like a review finding")
    return errors


def main() -> int:
    errors = check()
    if errors:
        print(f"REFERENCE_INVENTORY invalid: {len(errors)} error(s)")
        for error in errors:
            print(f"  - {error}")
        return 1
    entries = json.loads(INVENTORY.read_text(encoding="utf-8"))
    from collections import Counter

    counts = Counter(e["review_status"] for e in entries)
    print(f"REFERENCE_INVENTORY valid: {len(entries)} entries "
          f"(reviewed={counts.get('reviewed', 0)}, "
          f"mentioned-only={counts.get('mentioned-only', 0)}, "
          f"not-reviewed={counts.get('not-reviewed', 0)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
