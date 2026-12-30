"""Regenerate / check the checked-in skill index (Phase 3 P3-7).

The index (``mainfiles/backend/skills/index.json``) is generated from
skill frontmatter — the same idea as the source repo's
INDEX-regeneration check: one generated file, one command that fails
when it is stale, so a skill edit that forgets the index cannot slip
through.

The file list comes from ``skills.discovery.discover_skills`` (the
same sources discovery scans), and each entry carries the frontmatter
fields the router/benchmark need (id, name, description, category,
invocation, tags, triggers) plus origin/pack/path. Unparseable files
are reported on stderr but do not fail the check — discovery already
reports them with reasons.

Usage (from the repo root):
    python scripts/check_skill_index.py           # check; exit 1 + drift list when stale
    python scripts/check_skill_index.py --write   # regenerate index.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))

from backend.skills.discovery import discover_skills  # noqa: E402
from backend.skills.package import list_packages  # noqa: E402
from backend.skills.registry import _parse_skill_file  # noqa: E402

INDEX_PATH = ROOT / "mainfiles" / "backend" / "skills" / "index.json"


def build_index(repo_root: Path | None = None) -> dict:
    """Build the index dict from the skills discovery scans."""
    root = Path(repo_root) if repo_root is not None else ROOT
    report = discover_skills(root, loaded_ids=set(), enabled_packs=set())
    skills: list[dict] = []
    unparseable: list[str] = []
    for entry in report["skills"]:
        parsed = _parse_skill_file(root / entry["path"])
        if parsed is None:
            unparseable.append(entry["path"])
            continue
        skills.append({
            "id": parsed.id,
            "name": parsed.name,
            "description": parsed.description,
            "category": parsed.category.value,
            "invocation": parsed.invocation.value,
            "tags": list(parsed.tags),
            "triggers": list(parsed.triggers),
            "origin": entry["origin"],
            "pack": entry["pack"],
            "path": entry["path"],
        })
    skills.sort(key=lambda s: s["id"])
    # P3-21 (pi package model): the same generated file also lists
    # the installable packages (name + version + skills + templates
    # + themes) — one index, one check command, no second file.
    # Invalid package directories are skipped by list_packages (log
    # line); a pack that fails validation is a broken package, and
    # its absence from the index is the signal, not a silent pass.
    packages = [pkg.to_dict() for pkg in list_packages()]
    packages.sort(key=lambda p: p["name"])
    return {
        "generated_by": "scripts/check_skill_index.py",
        "skills": skills,
        "packages": packages,
        "unparseable": sorted(unparseable),
    }


def _diff(checked_in: dict, generated: dict) -> list[str]:
    """Human-readable drift lines between the checked-in and fresh index."""
    old = {s["id"]: s for s in checked_in.get("skills", [])}
    new = {s["id"]: s for s in generated.get("skills", [])}
    drift: list[str] = []
    for skill_id in sorted(set(old) | set(new)):
        if skill_id not in old:
            drift.append(f"added: {skill_id}")
        elif skill_id not in new:
            drift.append(f"removed: {skill_id}")
        elif old[skill_id] != new[skill_id]:
            changed = sorted(
                k for k in new[skill_id]
                if old[skill_id].get(k) != new[skill_id][k]
            )
            drift.append(f"changed: {skill_id} ({', '.join(changed)})")
    if checked_in.get("unparseable") != generated.get("unparseable"):
        drift.append(
            f"changed: unparseable "
            f"({checked_in.get('unparseable')} -> {generated.get('unparseable')})"
        )
    # P3-21: the packages section is diffed the same way, so a stale
    # package manifest fails the check instead of passing silently.
    old_pkgs = {p["name"]: p for p in checked_in.get("packages", [])}
    new_pkgs = {p["name"]: p for p in generated.get("packages", [])}
    for name in sorted(set(old_pkgs) | set(new_pkgs)):
        if name not in old_pkgs:
            drift.append(f"added package: {name}")
        elif name not in new_pkgs:
            drift.append(f"removed package: {name}")
        elif old_pkgs[name] != new_pkgs[name]:
            changed = sorted(
                k for k in new_pkgs[name]
                if old_pkgs[name].get(k) != new_pkgs[name][k]
            )
            drift.append(f"changed package: {name} ({', '.join(changed)})")
    return drift


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true",
        help="regenerate index.json instead of checking it",
    )
    args = parser.parse_args(argv)
    generated = build_index()
    if args.write:
        INDEX_PATH.write_text(
            json.dumps(generated, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(f"wrote {INDEX_PATH.relative_to(ROOT)} "
              f"({len(generated['skills'])} skills)")
        return 0
    if not INDEX_PATH.exists():
        print(f"missing: {INDEX_PATH.relative_to(ROOT)} — run with --write")
        return 1
    checked_in = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    drift = _diff(checked_in, generated)
    if not drift:
        print(f"skill index OK ({len(generated['skills'])} skills)")
        return 0
    print("skill index is stale — run `python scripts/check_skill_index.py --write`:")
    for line in drift:
        print(f"  {line}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
