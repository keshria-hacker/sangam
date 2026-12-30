"""
skills/versioning.py — versioned skill saves with a changelog
(Phase D P3-71, adapted mechanism: editing a learned procedure never
silently overwrites it — the prior content is archived and the change
is recorded, so a bad edit can be inspected and undone by hand).

Layout inside the skill directory:

    .skill-history/
      changelog.jsonl        one JSON object per recorded save
      0001-<sha8>.md         archived prior SKILL.md contents

``.skill-history`` is excluded from the bundle hash (see
``verify.skill_files``, same treatment as ``.git``): history is
Sangam-managed metadata, not part of the skill bundle's identity, so
recording a save never makes an install look tampered with.

A save whose content is byte-identical to what is already on disk
records nothing — reinstalling the same skill is not a new version.
"""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from backend.json_store import atomic_write_text

HISTORY_DIR_NAME = ".skill-history"
CHANGELOG_NAME = "changelog.jsonl"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def history_dir(skill_dir: Path) -> Path:
    return Path(skill_dir) / HISTORY_DIR_NAME


def read_changelog(skill_dir: Path) -> list[dict]:
    """Recorded saves for one skill dir, oldest first ([] if none)."""
    path = history_dir(skill_dir) / CHANGELOG_NAME
    if not path.is_file():
        return []
    entries: list[dict] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # a torn line must not hide the rest of the history
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def record_save(skill_dir: Path, prior_text: str | None, new_text: str,
                note: str = "") -> dict | None:
    """Archive ``prior_text`` and append a changelog entry for a save.

    ``prior_text=None`` means there was no SKILL.md before (first
    save): the entry is recorded with ``prior_sha256=None`` and no
    archive file. Returns the entry, or None when the save changes
    nothing (identical content — not a new version).
    """
    skill_dir = Path(skill_dir)
    if prior_text is not None and prior_text == new_text:
        return None
    entries = read_changelog(skill_dir)
    seq = len(entries) + 1
    hist = history_dir(skill_dir)
    hist.mkdir(parents=True, exist_ok=True)
    archive_name = None
    if prior_text is not None:
        archive_name = f"{seq:04d}-{_sha256(prior_text)[:8]}.md"
        (hist / archive_name).write_text(prior_text, encoding="utf-8")
    prior_lines = len(prior_text.splitlines()) if prior_text else 0
    entry = {
        "seq": seq,
        "saved_at": datetime.now(UTC).isoformat(),
        "note": (note or "").strip(),
        "prior_sha256": _sha256(prior_text) if prior_text is not None else None,
        "new_sha256": _sha256(new_text),
        "archive": archive_name,
        "line_delta": len(new_text.splitlines()) - prior_lines,
    }
    with (hist / CHANGELOG_NAME).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return entry


def save_skill_md(skill_dir: Path, new_text: str, note: str = "") -> dict | None:
    """Write SKILL.md as a versioned save (archive + changelog first).

    Returns the changelog entry, or None for a no-op identical save.
    """
    skill_dir = Path(skill_dir)
    skill_dir.mkdir(parents=True, exist_ok=True)
    md = skill_dir / "SKILL.md"
    prior = md.read_text(encoding="utf-8") if md.is_file() else None
    entry = record_save(skill_dir, prior, new_text, note=note)
    if entry is not None or prior is None:
        atomic_write_text(md, new_text)
    return entry
