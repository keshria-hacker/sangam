"""
skills/discovery.py — SG-0099 (D-SK2-1, D-SK2-2): discover supported skills
already present in the repository.

The skill registry only *loads* the config skills plus the skill roots of
*enabled* packs, so with no pack enabled the 24 bundled pack skills sit in
the repo invisible to the app. Discovery scans the repo's skill sources and
reports every SKILL.md file it finds with its load status — it never
auto-enables a pack and never changes what the registry loads; enabling
stays an explicit user act via the existing pack endpoints.

Sources scanned (all repo-root-relative):
  * ``mainfiles/config/skills/*/SKILL.md`` — origin ``config``, always loaded.
  * ``mainfiles/backend/skills/packs/*/skills/*/SKILL.md`` — origin = pack
    name; a pack skill is ``discovered`` until its pack is enabled.
  * ``cooking/*/SKILL.md`` — origin ``cooking``; the external cooking
    reference workspace, scanned through the same path when it is present.

Status values: ``loaded`` (id is in the live registry), ``discovered``
(parseable on disk, not loaded), ``unparseable`` (the registry's own parser
rejects the file — reported with the reason, never silently dropped).

The cooking workspace is IDENTIFIED, not guessed: the Oct 2026 research
docs record it as ``D:/projects/cooking`` (66 cloned repositories —
``integration-program/analysed_md_files_for_implimentation/00-master-index-V2.md:3``,
``ALL_PROJECTS_COMPLETE_ANALYSIS.md:1``). It is not present in this checkout,
so its skills cannot be scanned here; discovery reports that explicitly
(``present: false, status: "absent"``) with the reason, and ``scanned: 0``.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .registry import (
    MAX_SKILL_FILE_BYTES,
    InvocationType,
    SkillCategory,
    _parse_skill_file,
    _slugify,
    get_registry,
)

REPO_ROOT = Path(__file__).resolve().parents[3]

# The cooking reference workspace as recorded in the Oct 2026 research docs.
COOKING_WORKSPACE_RECORDED_AS = "D:/projects/cooking (66 cloned repositories)"
COOKING_WORKSPACE_CITATION = (
    "integration-program/analysed_md_files_for_implimentation/"
    "00-master-index-V2.md:3 and ALL_PROJECTS_COMPLETE_ANALYSIS.md:1"
)

_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---", re.DOTALL)


def _parse_failure_reason(skill_file: Path) -> str:
    """Best-effort reason why the registry parser rejected a SKILL.md."""
    try:
        # FIX26-B: only the frontmatter is diagnosed; reading a
        # multi-MB rejected file whole (again, after the parser
        # already refused it) was pure waste. Prefix is far past
        # any real frontmatter; the yaml budget caps at 2 MB.
        if skill_file.stat().st_size > MAX_SKILL_FILE_BYTES:
            return (f"SKILL.md is too large "
                    f"(over {MAX_SKILL_FILE_BYTES // (1024 * 1024)} MB)")
        with skill_file.open(encoding="utf-8") as handle:
            content = handle.read(262_144)
    except OSError as exc:
        return f"unreadable: {exc}"
    if not content.startswith("---"):
        return "missing YAML frontmatter (file does not start with ---)"
    match = _FRONTMATTER_RE.match(content)
    if not match:
        return "unterminated YAML frontmatter (no closing ---)"
    try:
        from ..yaml_safety import safe_load_bounded

        metadata = safe_load_bounded(match.group(1)) or {}
    except (ValueError, yaml.YAMLError) as exc:
        return f"invalid YAML frontmatter: {exc}"
    if not isinstance(metadata, dict):
        return "frontmatter is not a mapping"
    category = metadata.get("category", "misc")
    if category not in {c.value for c in SkillCategory}:
        return f"unknown category: {category!r}"
    invocation = metadata.get("invocation", "both")
    if invocation not in {i.value for i in InvocationType}:
        return f"unknown invocation: {invocation!r}"
    return "unparseable (registry parser rejected the file)"


def _scan_source(
    skill_files: list[Path],
    origin: str,
    pack: str | None,
    pack_enabled: bool,
    repo_root: Path,
    loaded_ids: set[str],
    seen: dict[str, str],
    out: list[dict],
) -> None:
    for skill_file in sorted(skill_files):
        try:
            rel_path = skill_file.relative_to(repo_root).as_posix()
        except ValueError:
            rel_path = skill_file.as_posix()
        parsed = _parse_skill_file(skill_file)
        skill_id = parsed.id if parsed else _slugify(skill_file.parent.name)
        duplicate_of = seen.get(skill_id)
        if duplicate_of is None:
            seen[skill_id] = rel_path
        if parsed is None:
            out.append({
                "id": skill_id,
                "name": skill_file.parent.name,
                "description": "",
                "category": "",
                "origin": origin,
                "pack": pack,
                "pack_enabled": pack_enabled,
                "path": rel_path,
                "status": "unparseable",
                "reason": _parse_failure_reason(skill_file),
                "duplicate_of": duplicate_of,
            })
            continue
        status = "loaded" if skill_id in loaded_ids else "discovered"
        out.append({
            "id": parsed.id,
            "name": parsed.name,
            "description": parsed.description,
            "category": parsed.category.value,
            "origin": origin,
            "pack": pack,
            "pack_enabled": pack_enabled,
            "path": rel_path,
            "status": status,
            "reason": "",
            "duplicate_of": duplicate_of,
        })


def discover_skills(
    repo_root: Path | None = None,
    *,
    loaded_ids: set[str] | None = None,
    enabled_packs: set[str] | None = None,
) -> dict:
    """Scan the repo's skill sources and report every SKILL.md found.

    ``loaded_ids`` defaults to the live registry's ids; ``enabled_packs``
    defaults to the packs module's enabled set. Both are injectable so
    tests can scan a scratch tree without touching the live app state.
    """
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    if loaded_ids is None:
        try:
            loaded_ids = set(get_registry().skills.keys())
        except Exception:  # noqa: BLE001 — discovery must not fail on registry errors
            loaded_ids = set()
    if enabled_packs is None:
        try:
            from .packs import _read_enabled

            enabled_packs = _read_enabled()
        except Exception:  # noqa: BLE001 — assume no pack enabled
            enabled_packs = set()

    skills: list[dict] = []
    seen: dict[str, str] = {}

    config_root = root / "mainfiles" / "config" / "skills"
    if config_root.exists():
        _scan_source(
            list(config_root.rglob("SKILL.md")), "config", None, True,
            root, loaded_ids, seen, skills,
        )

    packs_root = root / "mainfiles" / "backend" / "skills" / "packs"
    if packs_root.exists():
        for pack_dir in sorted(p for p in packs_root.iterdir() if p.is_dir()):
            skills_root = pack_dir / "skills"
            if not skills_root.exists():
                continue
            _scan_source(
                list(skills_root.rglob("SKILL.md")), "pack", pack_dir.name,
                pack_dir.name in enabled_packs,
                root, loaded_ids, seen, skills,
            )

    cooking: dict = {
        "identified_as": COOKING_WORKSPACE_RECORDED_AS,
        "citation": COOKING_WORKSPACE_CITATION,
        "present": False,
        "status": "absent",
        "reason": (
            "The Oct 2026 research-cycle workspace D:/projects/cooking is a "
            "Windows path on the user's machine and is not present in this "
            "checkout, so its skills cannot be scanned here."
        ),
        "scanned": 0,
    }
    cooking_dir = root / "cooking"
    if cooking_dir.exists():
        found = list(cooking_dir.rglob("SKILL.md"))
        before = len(skills)
        _scan_source(
            found, "cooking", None, True, root, loaded_ids, seen, skills,
        )
        cooking = {
            "identified_as": COOKING_WORKSPACE_RECORDED_AS,
            "citation": COOKING_WORKSPACE_CITATION,
            "present": True,
            "status": "present",
            "reason": "",
            "scanned": len(skills) - before,
        }

    skills.sort(key=lambda s: s["id"])
    totals = {
        "total": len(skills),
        "loaded": sum(1 for s in skills if s["status"] == "loaded"),
        "discovered": sum(1 for s in skills if s["status"] == "discovered"),
        "unparseable": sum(1 for s in skills if s["status"] == "unparseable"),
    }
    return {"skills": skills, "totals": totals, "cooking": cooking}
