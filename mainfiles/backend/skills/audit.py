"""
skills/audit.py — Phase 3 P3-57 (midudev/autoskills, ADAPT): the
audited-registry security model for Sangam's own skill registry.

Adapted mechanism (the autoskills registry CONTENT is CC BY-NC 4.0 and
is NOT reused — Sangam's skills are its own; only the mechanism +
security model are adapted, no autoskills names/branding):

  * Audited registry: every skill on disk carries a recorded SHA-256
    bundle hash in a manifest (``registry-manifest.json``) plus a
    per-skill ingest audit record (``skill-audits.json``).
  * Prompt-injection review on ingest (D-P57-3): deterministic — the
    server-side supply-chain/injection scan (``scan_skill_dir``) plus
    the banned-calls AST scan, recorded as a verdict (``clean`` /
    ``flagged``) with the bundle hash, reviewer
    ``"deterministic-scan"`` and timestamp. No model is invoked at
    ingest (no provider call in the install path); the record says so
    honestly. A model review step is a future addition, not claimed.
  * Hash verification refuses: enabling a pack whose skills fail
    verification against the recorded manifest is refused (409),
    never silently installed; the lock records source + bundle hash.
  * ``skills-lock.json`` (D-P57-4) stays the single global lock at
    ``mainfiles/config/skills/skills-lock.json`` — ``{name: {version,
    hash, source, files}}`` extended with ``bundle_hash`` (explicit
    alias of ``hash``) and ``audit`` ({verdict, reviewed_at}). There
    is no per-project lock file: Sangam projects are database
    entities with no on-disk project directory, so a per-project lock
    has no home; the stack-suggest response records which workspace
    the suggestion was computed for, and the install writes the
    global lock entry (the existing semantics).

Both files are runtime-generated user-local state (like
``skills-lock.json`` and ``.pack_state.json``) — they are NOT
committed. With no manifest recorded, verification passes vacuously
and the pack enable proceeds while recording audits for the pack's
skills; the manifest is created by POST /skills/registry-audit
(the maintainer refresh), after which tampering is refused.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from backend.json_store import atomic_write_text

from . import packs as _packs
from .discovery import REPO_ROOT, discover_skills
from .scan import scan_skill_dir
from .verify import compute_skill_hash, file_hash, scan_banned_calls, skill_files

REVIEWER = "deterministic-scan"
MANIFEST_VERSION = 1


def _audit_file() -> Path:
    # Read off the packs module at call time (not import) so tests
    # can redirect packs.SKILLS_CONFIG_ROOT at a scratch tree.
    return _packs.SKILLS_CONFIG_ROOT / "skill-audits.json"


def _manifest_file() -> Path:
    return _packs.SKILLS_CONFIG_ROOT / "registry-manifest.json"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def review_skill(skill_dir: Path) -> dict:
    """Deterministic ingest review of one skill dir (D-P57-3).

    Runs the injection/supply-chain scan plus the banned-calls AST
    scan and hashes the bundle. Verdict is ``clean`` when there are
    no high-severity findings and no banned calls, else ``flagged``.
    The verdict is recorded, never silently dropped: the caller
    stores it via :func:`record_audit`.
    """
    skill_dir = Path(skill_dir)
    scan = scan_skill_dir(skill_dir)
    banned = scan_banned_calls(skill_dir)
    findings = [
        {"severity": f["severity"], "file": f["file"], "message": f["message"]}
        for f in scan["findings"]
    ]
    for call in banned:
        findings.append(
            {
                "severity": "high",
                "file": call["file"],
                "message": f"Banned call in script: {call['call']}",
            }
        )
    high = sum(1 for f in findings if f["severity"] == "high")
    verdict = "flagged" if high or banned else "clean"
    return {
        "skill": skill_dir.name,
        "bundle_hash": compute_skill_hash(skill_dir),
        "verdict": verdict,
        "high": high,
        "medium": sum(1 for f in findings if f["severity"] == "medium"),
        "low": sum(1 for f in findings if f["severity"] == "low"),
        "findings": findings,
        "banned_calls": banned,
        "reviewer": REVIEWER,
        "reviewed_at": _now_iso(),
    }


def read_audits() -> dict:
    """Stored audit records: skill id -> review dict ({} when none)."""
    try:
        data = json.loads(_audit_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_audits(data: dict) -> None:
    path = _audit_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True))


def record_audit(skill_dir: Path) -> dict:
    """Review one skill dir and store its audit record. Returns it."""
    review = review_skill(skill_dir)
    audits = read_audits()
    audits[review["skill"]] = review
    _write_audits(audits)
    return review


def audit_for(skill_id: str) -> dict | None:
    """Stored audit record for one skill id, or None when unrecorded."""
    return read_audits().get(skill_id)


def build_manifest(repo_root: Path | None = None) -> dict:
    """SHA-256 manifest over every discovered skill (config + packs).

    One entry per skill: bundle hash, per-file hashes, source path,
    pack, and the stored audit verdict (``unrecorded`` when no ingest
    review has been stored yet). Building a manifest records nothing
    — use :func:`refresh_manifest` for the maintainer refresh that
    also stores audits.
    """
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    audits = read_audits()
    skills: dict[str, dict] = {}
    for skill in discover_skills(root)["skills"]:
        if skill["status"] == "unparseable":
            continue
        skill_dir = (root / skill["path"]).parent
        if not skill_dir.is_dir():
            continue
        try:
            files = {
                p.relative_to(skill_dir).as_posix(): file_hash(p) for p in skill_files(skill_dir)
            }
            bundle_hash = compute_skill_hash(skill_dir)
        except OSError:
            continue
        audit = audits.get(skill["id"])
        skills[skill["id"]] = {
            "bundle_hash": bundle_hash,
            "files": files,
            "source": skill["path"],
            "pack": skill["pack"],
            "audit": {
                "verdict": audit["verdict"] if audit else "unrecorded",
                "reviewed_at": audit["reviewed_at"] if audit else None,
                "reviewer": audit["reviewer"] if audit else None,
            },
        }
    return {
        "version": MANIFEST_VERSION,
        "generated_at": _now_iso(),
        "registry": "sangam-native",
        "skills": skills,
    }


def read_manifest() -> dict | None:
    """Stored manifest, or None when no refresh has recorded one."""
    try:
        data = json.loads(_manifest_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_manifest(manifest: dict) -> None:
    path = _manifest_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(manifest, indent=2, sort_keys=True))


def refresh_manifest(repo_root: Path | None = None) -> dict:
    """Maintainer refresh: review every discovered skill, store the
    audits, and (re)write the manifest. Returns the manifest."""
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    for skill in discover_skills(root)["skills"]:
        if skill["status"] == "unparseable":
            continue
        skill_dir = (root / skill["path"]).parent
        if skill_dir.is_dir():
            try:
                record_audit(skill_dir)
            except OSError:
                continue
    manifest = build_manifest(root)
    _write_manifest(manifest)
    return manifest


def verify_manifest(manifest: dict | None = None, repo_root: Path | None = None) -> list[dict]:
    """Recompute every recorded bundle hash; one row per skill.

    Status: ``ok`` (hash matches), ``mismatch`` (files changed since
    the manifest was recorded — tampered or edited), ``missing``
    (skill dir gone), ``unrecorded`` (on disk but not in the
    manifest — never verified, never silently trusted). With no
    stored manifest, every skill reports ``unrecorded``.
    """
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    stored = (manifest or {}).get("skills", {}) if manifest else {}
    rows: list[dict] = []
    for skill in discover_skills(root)["skills"]:
        if skill["status"] == "unparseable":
            continue
        entry = stored.get(skill["id"])
        if entry is None:
            rows.append(
                {
                    "skill": skill["id"],
                    "status": "unrecorded",
                    "stored_hash": None,
                    "current_hash": None,
                    "source": skill["path"],
                    "pack": skill["pack"],
                }
            )
            continue
        skill_dir = (root / skill["path"]).parent
        if not skill_dir.is_dir():
            rows.append(
                {
                    "skill": skill["id"],
                    "status": "missing",
                    "stored_hash": entry.get("bundle_hash"),
                    "current_hash": None,
                    "source": skill["path"],
                    "pack": skill["pack"],
                }
            )
            continue
        current = compute_skill_hash(skill_dir)
        rows.append(
            {
                "skill": skill["id"],
                "status": "ok" if current == entry.get("bundle_hash") else "mismatch",
                "stored_hash": entry.get("bundle_hash"),
                "current_hash": current,
                "source": skill["path"],
                "pack": skill["pack"],
            }
        )
    rows.sort(key=lambda r: r["skill"])
    return rows


def verify_pack(pack_name: str, repo_root: Path | None = None) -> tuple[bool, list[dict]]:
    """Verify one pack's skills against the stored manifest.

    Returns (ok, mismatches). With no stored manifest there is
    nothing to verify against — ok=True, mismatches=[] — and the
    caller records audits instead. A mismatch refuses the enable:
    the caller must surface it, never install silently.
    """
    manifest = read_manifest()
    if manifest is None:
        return True, []
    rows = verify_manifest(manifest, repo_root)
    bad = [r for r in rows if r["pack"] == pack_name and r["status"] in ("mismatch", "missing")]
    return (not bad), bad


def audit_summary(repo_root: Path | None = None) -> dict:
    """Stored manifest + verification rows + totals (GET endpoint)."""
    manifest = read_manifest()
    rows = verify_manifest(manifest, repo_root)
    totals = {
        "total": len(rows),
        "ok": sum(1 for r in rows if r["status"] == "ok"),
        "mismatch": sum(1 for r in rows if r["status"] == "mismatch"),
        "missing": sum(1 for r in rows if r["status"] == "missing"),
        "unrecorded": sum(1 for r in rows if r["status"] == "unrecorded"),
    }
    return {
        "manifest": manifest,
        "verification": rows,
        "totals": totals,
        "reviewer": REVIEWER,
        "note": (
            "No manifest recorded yet — run the refresh to record bundle hashes and ingest audits."
        )
        if manifest is None
        else "",
    }
