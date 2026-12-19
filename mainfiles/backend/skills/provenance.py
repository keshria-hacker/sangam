"""
skills/provenance.py — SG-0109 (D-SK2-4, D-SK2-5): complete per-skill
license review.

One provenance record per tracked skill (derived from the discovery scan,
so a skill added to the repo automatically gains a record): source, author
if known, license, and attribution requirement.

License determination (grounded, never guessed):
  * No ``license:`` frontmatter is declared in any of the repo's SKILL.md
    files, and ``ADAPTED_CODE_REGISTER.md`` §1 records "Third-party source
    files copied into ``mainfiles/``: None. ``mainfiles/`` is original
    Sangam code" — so every skill text in this repo is original
    Sangam-authored text, licensed under the project ``LICENSE`` (MIT,
    Copyright (c) 2026 UniversalAI contributors).
  * Attribution: the MIT notice preserved in ``LICENSE``; no separate
    in-app attribution display is required (P0 cluster D
    display-requirement audit).
  * Author is UNKNOWN for every skill: no author is recorded in any
    SKILL.md frontmatter or pack.yaml, and per-skill authorship is not
    recorded in the repo — it is never invented from git log (commit
    authorship is collective repo history, not per-skill authorship).

Upstream inspiration is recorded separately from the license. Two packs
declare a non-Sangam-native ``source`` in ``pack.yaml`` (``agent-loop`` ←
``earendil-works/pi``, ``spec-driven`` ← ``github/the spec chain``); both
are inspiration only (``packs.py``: "inspired by external skill
libraries"; ``ADAPTED_CODE_REGISTER.md`` A4: Spec Kit templates "studied,
not copied"). Their upstream licenses are UNKNOWN — "Not legally assessed"
in ``REFERENCE_INVENTORY.json`` — and no upstream code was copied, so no
upstream license obligation attaches to the skill text.

This review covers *skills*. It does not duplicate ``THIRD_PARTY_NOTICES.md``
or ``SBOM.json`` (dependency scope, P0 cluster D); it cross-references them.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from .discovery import REPO_ROOT, discover_skills

PROJECT_LICENSE = "MIT (Sangam project LICENSE)"
LICENSE_BASIS = (
    "Skill text is original Sangam code: ADAPTED_CODE_REGISTER.md §1 "
    "records no third-party source files copied into mainfiles/, and no "
    "license: frontmatter is declared in any SKILL.md."
)
ATTRIBUTION = (
    "MIT notice preserved in LICENSE; no separate in-app attribution "
    "display required (P0 cluster D display-requirement audit)."
)
AUTHOR_UNKNOWN_NOTE = (
    "No author is recorded in any SKILL.md frontmatter or pack.yaml; "
    "per-skill authorship is not recorded in the repo."
)

# Upstream inspiration source (pack.yaml `source`) -> inventory repository
# name, for the upstream license lookup in REFERENCE_INVENTORY.json.
_UPSTREAM_INVENTORY_NAMES = {
    "earendil-works/pi": "pi",
    "github/the spec chain": "spec-kit",
}


def _pack_source(pack_dir: Path) -> str:
    """The `source` declared in a pack's pack.yaml ("" when absent)."""
    try:
        from ..yaml_safety import read_text_capped, safe_load_bounded

        data = safe_load_bounded(
            read_text_capped(pack_dir / "pack.yaml")) or {}
    except (OSError, ValueError, yaml.YAMLError):
        return ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("source") or "")


def _inventory_entry(repo_root: Path, repository: str) -> dict | None:
    try:
        data = json.loads(
            (repo_root / "docs" / "planning" / "REFERENCE_INVENTORY.json")
            .read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    for entry in data if isinstance(data, list) else []:
        if entry.get("repository") == repository:
            return entry
    return None


def _upstream_record(source: str, repo_root: Path) -> dict | None:
    """Upstream-inspiration record for a non-Sangam-native pack source."""
    if not source or source == "sangam-native":
        return None
    inventory_name = _UPSTREAM_INVENTORY_NAMES.get(source)
    entry = _inventory_entry(repo_root, inventory_name) if inventory_name else None
    if entry is not None:
        note = (
            f"Not legally assessed (REFERENCE_INVENTORY.json: {entry.get('repository')}, "
            f"review_status {entry.get('review_status')!r}, license "
            f"{str(entry.get('license') or '')[:80]!r}); no upstream code copied, "
            "so no upstream license obligation attaches to the skill text."
        )
    else:
        note = (
            "Not legally assessed (no matching REFERENCE_INVENTORY.json entry); "
            "no upstream code copied, so no upstream license obligation "
            "attaches to the skill text."
        )
    return {
        "inspiration": source,
        "upstream_license": "UNKNOWN",
        "upstream_license_note": note,
    }


def skill_provenance(
    repo_root: Path | None = None,
    *,
    loaded_ids: set[str] | None = None,
    enabled_packs: set[str] | None = None,
) -> dict:
    """Per-skill provenance review for every discovered skill."""
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    discovery = discover_skills(
        root, loaded_ids=loaded_ids, enabled_packs=enabled_packs
    )
    packs_root = root / "mainfiles" / "backend" / "skills" / "packs"
    pack_sources = {
        p.name: _pack_source(p)
        for p in packs_root.iterdir()
        if p.is_dir() and (p / "pack.yaml").exists()
    } if packs_root.exists() else {}

    records: list[dict] = []
    for skill in discovery["skills"]:
        pack_source = pack_sources.get(skill["pack"] or "", "") if skill["pack"] else ""
        if skill["status"] == "unparseable":
            records.append({
                "id": skill["id"],
                "name": skill["name"],
                "source": skill["path"],
                "origin": skill["origin"],
                "pack": skill["pack"],
                "pack_source": pack_source or None,
                "author": "UNKNOWN",
                "author_note": AUTHOR_UNKNOWN_NOTE,
                "license": "UNKNOWN",
                "license_basis": (
                    "Skill is unparseable "
                    f"({skill.get('reason') or 'registry parser rejected the file'}); "
                    "provenance cannot be determined until it parses."
                ),
                "attribution_required": "UNKNOWN — see license_basis.",
                "upstream": _upstream_record(pack_source, root),
            })
            continue
        records.append({
            "id": skill["id"],
            "name": skill["name"],
            "source": skill["path"],
            "origin": skill["origin"],
            "pack": skill["pack"],
            "pack_source": pack_source or None,
            "author": "UNKNOWN",
            "author_note": AUTHOR_UNKNOWN_NOTE,
            "license": PROJECT_LICENSE,
            "license_basis": LICENSE_BASIS,
            "attribution_required": ATTRIBUTION,
            "upstream": _upstream_record(pack_source, root),
        })

    records.sort(key=lambda r: r["id"])
    totals = {
        "total": len(records),
        "licensed": sum(1 for r in records if r["license"] != "UNKNOWN"),
        "unknown_license": sum(1 for r in records if r["license"] == "UNKNOWN"),
    }
    return {"skills": records, "totals": totals, "cooking": discovery["cooking"]}
