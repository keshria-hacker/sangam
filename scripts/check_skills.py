"""Run the per-skill checks over every skill on disk (Phase 3 P3-22).

The checks themselves live in ``backend.skills.verify.run_skill_checks``
(the ``scan_skills.py`` equivalent: frontmatter, links, script parse,
deterministic evals, authoring contract, and — since P3-22 — the
validation-checklist check). This script is the repo-wide runner for
them, the skill-tests CI pattern adapted from the source repo: one
command that fails when any skill on disk fails any check, so a bad
skill edit cannot slip through.

Usage (from the repo root):
    python scripts/check_skills.py          # check all skills; exit 1 on any failure
    python scripts/check_skills.py --pack science-essentials   # one pack only
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))

from backend.skills.packs import PACKS_ROOT  # noqa: E402
from backend.skills.verify import USER_SKILLS_ROOT, run_skill_checks  # noqa: E402


def _skill_dirs(pack: str | None) -> list[Path]:
    dirs: list[Path] = []
    if pack is None and USER_SKILLS_ROOT.exists():
        dirs.extend(p for p in USER_SKILLS_ROOT.iterdir() if p.is_dir())
    if PACKS_ROOT.exists():
        for pack_dir in sorted(PACKS_ROOT.iterdir()):
            if pack is not None and pack_dir.name != pack:
                continue
            skills_root = pack_dir / "skills"
            if skills_root.exists():
                dirs.extend(p for p in skills_root.iterdir() if p.is_dir())
    return sorted(
        (d for d in dirs if (d / "SKILL.md").exists()),
        key=lambda p: p.name,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pack", default=None,
        help="only check skills in this pack (default: all skills)",
    )
    args = parser.parse_args(argv)
    dirs = _skill_dirs(args.pack)
    if args.pack is not None and not dirs:
        print(f"no skills found for pack: {args.pack}")
        return 1
    failed: list[str] = []
    for skill_dir in dirs:
        result = run_skill_checks(skill_dir)
        problems = [
            f"{c['check']}: {c['detail']}"
            for c in result["checks"]
            if c["status"] == "failed"
        ]
        if problems:
            failed.append(skill_dir.name)
            print(f"FAILED {skill_dir.name}:")
            for problem in problems:
                print(f"  {problem}")
    if failed:
        print(f"skill checks FAILED: {len(failed)} skill(s) with failures "
              f"({', '.join(failed)}) out of {len(dirs)} checked")
        return 1
    print(f"skill checks OK ({len(dirs)} skills)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
