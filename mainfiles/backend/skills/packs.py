"""
skills/packs.py — curated skill-pack system.

A pack is a bundle of related SKILL.md skills shipped with Sangam, inspired
by external skill libraries (the spec chain, typed diagram IR, science pack,
pi). Packs live under backend/skills/packs/<name>/:

    pack.yaml               manifest: name, version, description, source
    skills/<skill>/SKILL.md one directory per skill (Claude-style frontmatter)

Packs are enabled/disabled as a unit (no file copying — the skill registry
loads enabled pack directories directly). State lives in
mainfiles/config/skills/.pack_state.json (gitignored).
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..json_store import atomic_write_text

logger = logging.getLogger(__name__)

PACKS_ROOT = Path(__file__).resolve().parent / "packs"
SKILLS_CONFIG_ROOT = Path(__file__).resolve().parents[2] / "config" / "skills"
PACK_STATE_FILE = Path(os.environ.get("SANGAM_SKILL_PACK_STATE_PATH") or SKILLS_CONFIG_ROOT / ".pack_state.json")  # frozen desktop: SangamData
# Batch 5: pack name -> pinned version (local only, never fetched).
PACKS_LOCK_FILE = Path(os.environ.get("SANGAM_SKILL_PACKS_LOCK_PATH") or SKILLS_CONFIG_ROOT / "packs-lock.json")  # frozen desktop: SangamData


@dataclass
class SkillPack:
    name: str
    version: str = "1.0.0"
    description: str = ""
    source: str = ""  # upstream repo that inspired the pack
    skills: list[str] = field(default_factory=list)  # skill dir names
    enabled: bool = False
    pinned_version: str | None = None  # Batch 5: version pinned in packs-lock.json
    # Phase 3 P3-21 (pi package model): a pack is a package — it may
    # also carry prompt templates (names in
    # skills.templates.AGENT_TASK_TEMPLATES) and themes (names of
    # JSON files under pack/themes/, token-validated). Both default
    # to empty; a pack without them is unchanged.
    templates: list[str] = field(default_factory=list)
    themes: list[str] = field(default_factory=list)

    @property
    def root(self) -> Path:
        return PACKS_ROOT / self.name

    @property
    def skills_root(self) -> Path:
        return self.root / "skills"

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            # Batch 5: available = on-disk pack.yaml version; pinned = packs-lock.
            "available_version": self.version,
            "pinned_version": self.pinned_version,
            "description": self.description,
            "source": self.source,
            "skills": self.skills,
            "skill_count": len(self.skills),
            "enabled": self.enabled,
            # P3-21: package members beyond skills (additive — empty
            # for packs that do not declare them).
            "templates": list(self.templates),
            "themes": list(self.themes),
        }


def _load_manifest(pack_dir: Path) -> SkillPack | None:
    manifest = pack_dir / "pack.yaml"
    if not manifest.exists():
        return None
    try:
        from ..yaml_safety import read_text_capped, safe_load_bounded

        data = safe_load_bounded(read_text_capped(manifest)) or {}
    except (OSError, ValueError, yaml.YAMLError) as exc:
        # FIX14-BACKEND: one corrupt pack.yaml (list, non-UTF-8,
        # alias bomb) must not crash the whole pack catalogue.
        logger.warning("pack %s: bad pack.yaml: %s", pack_dir.name, exc)
        return None
    if not isinstance(data, dict):
        logger.warning("pack %s: pack.yaml is not a mapping", pack_dir.name)
        return None
    skills_dir = pack_dir / "skills"
    skill_names = []
    if skills_dir.exists():
        skill_names = sorted(
            p.name for p in skills_dir.iterdir()
            if p.is_dir() and (p / "SKILL.md").exists()
        )
    return SkillPack(
        name=str(data.get("name", pack_dir.name)),
        version=str(data.get("version", "1.0.0")),
        description=str(data.get("description", "")),
        source=str(data.get("source", "")),
        skills=([str(s) for s in data["skills"]]
                if isinstance(data.get("skills"), list) else skill_names),
        # P3-21: optional package members (templates + themes).
        templates=[str(t) for t in data["templates"]]
        if isinstance(data.get("templates"), list) else [],
        themes=[str(t) for t in data["themes"]]
        if isinstance(data.get("themes"), list) else [],
    )


def _read_enabled() -> set[str]:
    try:
        data = json.loads(PACK_STATE_FILE.read_text(encoding="utf-8"))
        enabled = data.get("enabled", [])
        return set(enabled) if isinstance(enabled, list) else set()
    except (OSError, ValueError):
        return set()


def _write_enabled(enabled: set[str]) -> None:
    try:
        SKILLS_CONFIG_ROOT.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            PACK_STATE_FILE,
            json.dumps({"enabled": sorted(enabled)}, indent=2),
        )
    except OSError as exc:
        logger.warning("pack state write failed: %s", exc)


def _read_packs_lock() -> dict:
    """Batch 5: pack name -> pinned version (packs-lock.json, local only)."""
    try:
        data = json.loads(PACKS_LOCK_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def list_packs() -> list[SkillPack]:
    """All bundled packs with their enabled state."""
    enabled = _read_enabled()
    pins = _read_packs_lock()
    packs: list[SkillPack] = []
    if not PACKS_ROOT.exists():
        return packs
    for pack_dir in sorted(p for p in PACKS_ROOT.iterdir() if p.is_dir()):
        pack = _load_manifest(pack_dir)
        if pack is not None:
            pack.enabled = pack.name in enabled
            pack.pinned_version = pins.get(pack.name)
            packs.append(pack)
    return packs


def get_pack(name: str) -> SkillPack | None:
    for pack in list_packs():
        if pack.name == name:
            return pack
    return None


def enable_pack(name: str) -> SkillPack | None:
    """Enable a pack; returns the pack, or None if unknown.

    P3-57: a pack whose skills fail verification against the recorded
    registry manifest is REFUSED (ValueError — the route turns it
    into a 409), never silently enabled; with no manifest recorded
    there is nothing to verify against and the enable proceeds while
    recording an ingest audit for each of the pack's skills.
    """
    pack = get_pack(name)
    if pack is None:
        return None
    try:
        from .audit import verify_pack  # noqa: PLC0415 — lazy: audit imports packs (circular at top level)

        ok, mismatches = verify_pack(name)
    except Exception as exc:  # noqa: BLE001 — audit must not block enable
        logger.warning("pack audit verification failed: %s", exc)
        ok, mismatches = True, []
    if not ok:
        raise ValueError(
            "Pack {!r} failed hash verification against the recorded "
            "registry manifest ({}): re-run the registry audit to "
            "re-record the pack, or restore the tampered files.".format(
                name, ", ".join(
                    f"{m['skill']} ({m['status']})" for m in mismatches)))
    enabled = _read_enabled()
    enabled.add(name)
    _write_enabled(enabled)
    pack.enabled = True
    # Record an ingest audit for each member skill (best effort).
    try:
        from .audit import record_audit  # noqa: PLC0415 — lazy: same reason as above

        for skill_dir in sorted(pack.skills_root.iterdir()):
            if skill_dir.is_dir() and (skill_dir / "SKILL.md").exists():
                record_audit(skill_dir)
    except Exception as exc:  # noqa: BLE001 — audit must not block enable
        logger.warning("pack audit recording failed: %s", exc)
    # Reload the skill registry so the pack's skills become visible.
    try:
        from .registry import reload_registry

        reload_registry()
    except Exception as exc:  # noqa: BLE001
        logger.warning("skill registry reload failed: %s", exc)
    return pack


def disable_pack(name: str) -> SkillPack | None:
    pack = get_pack(name)
    if pack is None:
        return None
    enabled = _read_enabled()
    enabled.discard(name)
    _write_enabled(enabled)
    pack.enabled = False
    try:
        from .registry import reload_registry

        reload_registry()
    except Exception as exc:  # noqa: BLE001
        logger.warning("skill registry reload failed: %s", exc)
    return pack


def enabled_pack_skill_roots() -> list[Path]:
    """Skill directories of enabled packs (fed to the skill registry)."""
    roots: list[Path] = []
    enabled = _read_enabled()
    for name in enabled:
        skills_root = PACKS_ROOT / name / "skills"
        if skills_root.exists():
            roots.append(skills_root)
    return roots


def register_pack_extensions() -> int:
    """Project packs into the unified extension registry. Returns count."""
    try:
        from ..extensions import ExtensionKind, ExtensionManifest, extensions
    except ImportError:
        return 0
    count = 0
    for pack in list_packs():
        extensions.register(
            ExtensionManifest(
                name=f"skill-pack:{pack.name}",
                version=pack.version,
                kind=ExtensionKind.SKILL,
                description=f"Skill pack: {pack.description or pack.name}",
                enabled_by_default=pack.enabled,
            )
        )
        count += 1
    return count
