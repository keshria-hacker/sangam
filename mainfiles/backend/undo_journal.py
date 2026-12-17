"""undo_journal.py — P48-UNDO: the real undo journal (REQ-C §7/§10).

Before this batch undo was per-tool: a delete descriptor for things
just created, a plain-language note for restores, and an honest
"can't undo" for every delete and file write. Now every wired
mutation records its inverse here, owner-scoped, in the same
transaction where the handler has one:

- settings / model switch: the previous value;
- note / document (artifact) / workflow create: delete it again
  (a workflow that was since turned on is refused, plainly);
- update: the previous snapshot, restored for real;
- delete: the full snapshot (soft-delete — the row goes, the
  journal keeps the way back, same id);
- automation / workflow on-off: the previous state;
- file write/edit: the pre-write text snapshot (size-capped;
  secret-shaped files like ``.env`` are never snapshotted).

Rules that never bend:

- **Secrets are never journaled.** Payloads are scrubbed recursively
  (any key naming a secret/token/password/key/authorization loses
  its value) before storage, snapshots exclude webhook/share
  secrets by construction, and only allowlisted settings can be
  restored.
- **Exactly once.** Undo claims the entry with a conditional
  pending -> undoing update; a second undo (double click, retry,
  another tab) is refused in plain words, never applied twice.
  A restore that fails returns the entry to pending with the
  reason, so the person can fix the cause and try again.
- **Owner-scoped.** Another account's entry does not exist as far
  as list/undo are concerned.
- **Bounded.** Payloads over the cap are not journaled at all (the
  caller says so honestly instead of offering a broken Undo), and
  only the newest ``MAX_ENTRIES_PER_USER`` entries are kept.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .undo_journal_models import UndoJournalEntry

#: One inverse payload may hold at most this many JSON characters
#: (a document snapshot with versions, a file snapshot). Bigger
#: actions are honestly not journaled.
MAX_PAYLOAD_CHARS = 2_000_000
#: File snapshots are text-only and capped tighter.
MAX_FILE_SNAPSHOT_CHARS = 1_000_000
#: Retention: newest entries per account; older ones (and their
#: soft-deleted snapshots) are dropped when a new entry lands.
MAX_ENTRIES_PER_USER = 500

INVERSE_KINDS = frozenset({
    "setting_restore", "note_delete", "note_restore",
    "artifact_delete", "artifact_restore", "workflow_delete",
    "workflow_restore", "automation_restore", "file_restore",
})

_SECRET_KEY_RE = re.compile(
    r"(secret|token|password|passwd|api[_-]?key|apikey|"
    r"authorization|credential|private[_-]?key|share[_-]?token|"
    r"webhook|cookie|session[_-]?id)", re.IGNORECASE)
# Content fields are the user's own words; key-based scrubbing still
# applies inside structured content (a workflow definition's http
# headers), but a note body that merely mentions a password is the
# user's text and is kept whole.
_CONTENT_KEYS = frozenset({"body", "content", "previous_content",
                           "title", "name", "label"})


class UndoError(Exception):
    """Plain-words undo refusal (the API/tool shows it as-is)."""


def scrub_payload(value: Any, _key: str = "") -> Any:
    """Drop secret values from an inverse payload, recursively.

    Any mapping key naming a secret loses its value entirely (the
    key stays, marked redacted, so a restore can see something was
    withheld rather than silently inventing a value). Strings that
    are themselves credential-shaped (``sk-...``, ``Bearer ...``)
    are redacted wherever they sit outside user-content fields.
    """
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            name = str(key)
            if _SECRET_KEY_RE.search(name) and name not in _CONTENT_KEYS:
                out[name] = "[redacted — never journaled]"
            else:
                out[name] = scrub_payload(item, name)
        return out
    if isinstance(value, (list, tuple)):
        return [scrub_payload(item, _key) for item in value]
    if isinstance(value, str) and _key not in _CONTENT_KEYS:
        if re.match(r"^(sk-[A-Za-z0-9_-]{16,}|Bearer\s+\S{16,}|"
                    r"gh[pousr]_[A-Za-z0-9]{20,})$", value.strip()):
            return "[redacted — never journaled]"
    return value


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def journal_add(db: AsyncSession, user_id: str, *, action: str,
                      surface: str, label: str, inverse_kind: str,
                      payload: dict[str, Any],
                      actor: str = "agent") -> UndoJournalEntry | None:
    """Add one entry to ``db``'s transaction (caller commits).

    Returns None — journaling honestly skipped — when the kind is
    unknown or the scrubbed payload is over the cap. Never raises
    for those; a database failure still raises so a same-transaction
    caller fails closed rather than acting without its undo.
    """
    if not user_id or inverse_kind not in INVERSE_KINDS:
        return None
    clean = scrub_payload(payload)
    encoded = json.dumps(clean, ensure_ascii=False, default=str)
    if len(encoded) > MAX_PAYLOAD_CHARS:
        return None
    entry = UndoJournalEntry(
        user_id=user_id, action=action[:64], surface=surface[:32],
        label=(label or action)[:200], inverse_kind=inverse_kind,
        payload_json=encoded, status="pending", actor=actor[:16])
    db.add(entry)
    await db.flush()
    # Retention, in the same transaction: keep the newest entries.
    stale = (await db.execute(
        select(UndoJournalEntry.id)
        .where(UndoJournalEntry.user_id == user_id)
        .order_by(desc(UndoJournalEntry.created_at),
                  desc(UndoJournalEntry.id))
        .offset(MAX_ENTRIES_PER_USER))).scalars().all()
    for stale_id in stale:
        row = await db.get(UndoJournalEntry, stale_id)
        if row is not None:
            await db.delete(row)
    return entry


async def journal_record(user_id: str, **kwargs: Any) -> str | None:
    """Record in its own transaction; best-effort for post-commit
    callers (settings/model/file paths). Returns the entry id or
    None — the caller must not offer Undo without an id."""
    from .database import AsyncSessionLocal

    try:
        async with AsyncSessionLocal() as db:
            entry = await journal_add(db, user_id, **kwargs)
            if entry is None:
                await db.rollback()
                return None
            entry_id = entry.id
            await db.commit()
            return entry_id
    except Exception:  # noqa: BLE001 — action stands; undo not offered
        return None


def entry_out(entry: UndoJournalEntry) -> dict[str, Any]:
    """Public shape: no payload (snapshots are not list output)."""
    return {
        "id": entry.id,
        "action": entry.action,
        "surface": entry.surface,
        "label": entry.label,
        "inverse_kind": entry.inverse_kind,
        "status": entry.status,
        "actor": entry.actor,
        "error": entry.error or "",
        "created_at": entry.created_at.isoformat()
        if entry.created_at else None,
        "undone_at": entry.undone_at.isoformat()
        if entry.undone_at else None,
    }


async def list_entries(db: AsyncSession, user_id: str, *,
                       limit: int = 50,
                       pending_only: bool = True) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 50), 200))
    stmt = select(UndoJournalEntry).where(
        UndoJournalEntry.user_id == user_id)
    if pending_only:
        stmt = stmt.where(UndoJournalEntry.status == "pending")
    rows = (await db.execute(stmt.order_by(
        desc(UndoJournalEntry.created_at),
        desc(UndoJournalEntry.id)).limit(limit))).scalars().all()
    return [entry_out(row) for row in rows]


# ---------------------------------------------------------------------------
# Restore implementations. Each runs inside the undo transaction and
# raises UndoError with plain words when it cannot restore; the
# caller then returns the entry to pending.
# ---------------------------------------------------------------------------

async def _restore_setting(db: AsyncSession, user_id: str,
                           payload: dict[str, Any]) -> str:
    key = str(payload.get("key") or "")
    from .capability_manifest import READABLE_SETTINGS

    # defaultModel is the model switch's setting; everything else
    # must be on the assistant-operable allowlist. A journal row can
    # never become a back door into prompts, engine URLs or secrets.
    if key != "defaultModel" and key not in READABLE_SETTINGS:
        raise UndoError(
            f"I cannot restore a setting called {key!r} from the "
            "undo journal. Nothing was changed.")
    from .models import UserPreference
    from .schema_migration import INTERNAL_SETTINGS_KEYS, migrate_settings
    from .settings_blob import SettingsBlobCorrupt, parse_settings_blob

    pref = await db.get(UserPreference, user_id)
    try:
        stored = parse_settings_blob(
            pref.settings_json if pref else None, for_write=True)
        blob, _report = migrate_settings(stored)
    except (SettingsBlobCorrupt, ValueError) as exc:
        raise UndoError(str(exc)) from exc
    blob[key] = payload.get("previous")
    for internal in INTERNAL_SETTINGS_KEYS:
        if internal in stored and internal not in blob:
            blob[internal] = stored[internal]
    if pref is None:
        pref = UserPreference(user_id=user_id)
        db.add(pref)
    pref.settings_json = json.dumps(blob)
    await db.flush()
    return f"{key} is back to its previous value."


async def _restore_note(db: AsyncSession, user_id: str,
                        payload: dict[str, Any]) -> str:
    from .quick_note_models import QuickNote

    snap = payload.get("note") or {}
    note_id = str(snap.get("id") or "")
    if not note_id:
        raise UndoError("That journal entry has no note to restore.")
    note = await db.get(QuickNote, note_id)
    if note is not None and note.user_id != user_id:
        raise UndoError("That note is not yours, so nothing changed.")
    if note is None:
        # Soft-delete restore: same id, unshared (the share secret
        # was never journaled, so the old link stays dead).
        note = QuickNote(id=note_id, user_id=user_id)
        db.add(note)
    note.title = str(snap.get("title") or "")[:200]
    note.body = str(snap.get("body") or "")
    note.pinned = bool(snap.get("pinned"))
    note.updated_at = _now()
    await db.flush()
    return f"Note '{note.title or 'Untitled'}' is back as it was."


async def _delete_note(db: AsyncSession, user_id: str,
                       payload: dict[str, Any]) -> str:
    from .quick_note_models import QuickNote

    note = await db.get(QuickNote, str(payload.get("note_id") or ""))
    if note is None or note.user_id != user_id:
        raise UndoError("That note is already gone, so there is "
                        "nothing to undo.")
    title = note.title
    await db.delete(note)
    await db.flush()
    return f"Removed the note '{title or 'Untitled'}' that was created."


async def _restore_artifact(db: AsyncSession, user_id: str,
                            payload: dict[str, Any]) -> str:
    from .models import Artifact, ArtifactVersion

    snap = payload.get("artifact") or {}
    artifact_id = str(snap.get("id") or "")
    if not artifact_id:
        raise UndoError("That journal entry has no document to restore.")
    artifact = await db.get(Artifact, artifact_id)
    if artifact is not None and artifact.user_id != user_id:
        raise UndoError("That document is not yours, so nothing changed.")
    mode = payload.get("mode")
    if artifact is None:
        if mode != "recreate":
            raise UndoError("That document is gone, so its previous "
                            "version cannot be put back.")
        artifact = Artifact(
            id=artifact_id, user_id=user_id,
            title=str(snap.get("title") or "Untitled")[:200],
            type=str(snap.get("type") or "doc")[:16],
            language=snap.get("language"),
            created_at=_now(), updated_at=_now())
        db.add(artifact)
        await db.flush()
        for version in payload.get("versions") or []:
            db.add(ArtifactVersion(
                id=str(version.get("id") or
                       f"ver-{uuid.uuid4().hex[:12]}"),
                artifact_id=artifact_id,
                version=int(version.get("version") or 1),
                content=str(version.get("content") or ""),
                created_at=_now()))
        await db.flush()
        return f"Document '{artifact.title}' is back, with its history."
    # Update undo: previous title + previous content as a NEW
    # version — history is never rewritten.
    artifact.title = str(snap.get("title") or artifact.title)[:200]
    artifact.updated_at = _now()
    latest = (await db.execute(
        select(ArtifactVersion)
        .where(ArtifactVersion.artifact_id == artifact_id)
        .order_by(desc(ArtifactVersion.version)).limit(1))
    ).scalar_one_or_none()
    db.add(ArtifactVersion(
        id=f"ver-{uuid.uuid4().hex[:12]}", artifact_id=artifact_id,
        version=(latest.version if latest else 0) + 1,
        content=str(payload.get("previous_content") or ""),
        created_at=_now()))
    await db.flush()
    return f"Document '{artifact.title}' is back to its previous text."


async def _delete_artifact(db: AsyncSession, user_id: str,
                           payload: dict[str, Any]) -> str:
    from .models import Artifact

    artifact = await db.get(Artifact,
                            str(payload.get("artifact_id") or ""))
    if artifact is None or artifact.user_id != user_id:
        raise UndoError("That document is already gone, so there is "
                        "nothing to undo.")
    title = artifact.title
    await db.delete(artifact)
    await db.flush()
    return f"Removed the document '{title}' that was created."


async def _restore_workflow(db: AsyncSession, user_id: str,
                            payload: dict[str, Any]) -> str:
    from .automations import parse_schedule
    from .models import Workflow

    snap = payload.get("workflow") or {}
    workflow_id = str(snap.get("id") or "")
    if not workflow_id:
        raise UndoError("That journal entry has no workflow to restore.")
    wf = await db.get(Workflow, workflow_id)
    if wf is not None and wf.user_id != user_id:
        raise UndoError("That workflow is not yours, so nothing changed.")
    mode = payload.get("mode")
    if wf is None:
        if mode != "recreate":
            raise UndoError("That workflow is gone, so its previous "
                            "state cannot be put back.")
        # Recreated OFF, always: undoing a delete must not silently
        # reactivate a schedule. Webhook secrets were never
        # journaled; fresh ones are minted on the next save/rotate.
        wf = Workflow(
            id=workflow_id, user_id=user_id,
            name=str(snap.get("name") or "Untitled workflow")[:200],
            definition_json=str(snap.get("definition_json") or "{}"),
            version=int(snap.get("version") or 1),
            trigger=str(snap.get("trigger") or "manual")[:64],
            enabled=False, next_run=None,
            created_at=_now(), updated_at=_now())
        db.add(wf)
        await db.flush()
        return (f"Workflow '{wf.name}' is back, turned off. "
                "Review it, then turn it on when ready.")
    if mode == "enabled":
        wf.enabled = bool(snap.get("enabled"))
        wf.next_run = (parse_schedule(wf.trigger)
                       if wf.enabled and wf.trigger != "manual"
                       and not wf.trigger.startswith("event:")
                       else None)
        wf.updated_at = _now()
        await db.flush()
        state = "on" if wf.enabled else "off"
        return f"Workflow '{wf.name}' is {state} again."
    wf.name = str(snap.get("name") or wf.name)[:200]
    wf.definition_json = str(snap.get("definition_json")
                             or wf.definition_json)
    wf.trigger = str(snap.get("trigger") or wf.trigger)[:64]
    wf.version = int(wf.version or 1) + 1
    wf.next_run = (parse_schedule(wf.trigger)
                   if wf.enabled and wf.trigger != "manual"
                   and not wf.trigger.startswith("event:")
                   else (wf.next_run if wf.enabled else None))
    wf.updated_at = _now()
    await db.flush()
    return f"Workflow '{wf.name}' is back to its previous steps."


async def _delete_workflow(db: AsyncSession, user_id: str,
                           payload: dict[str, Any]) -> str:
    from .models import Workflow

    wf = await db.get(Workflow, str(payload.get("workflow_id") or ""))
    if wf is None or wf.user_id != user_id:
        raise UndoError("That workflow is already gone, so there is "
                        "nothing to undo.")
    if wf.enabled:
        raise UndoError(
            f"Workflow '{wf.name}' has been turned on since it was "
            "created, so undo will not delete a live workflow. "
            "Turn it off first, then undo.")
    name = wf.name
    await db.delete(wf)
    await db.flush()
    return f"Removed the workflow draft '{name}' that was created."


async def _restore_automation(db: AsyncSession, user_id: str,
                              payload: dict[str, Any]) -> str:
    from .automations import compute_next_run, config_timezone
    from .models import Automation

    auto = await db.get(Automation,
                        str(payload.get("automation_id") or ""))
    if auto is None or auto.user_id != user_id:
        raise UndoError("That automation is gone, so its previous "
                        "state cannot be put back.")
    auto.enabled = bool(payload.get("previous_enabled"))
    if auto.enabled:
        try:
            config = json.loads(auto.config_json or "{}")
        except (ValueError, RecursionError):
            config = {}
        auto.next_run = compute_next_run(
            auto.trigger, auto.expires_at,
            tz_name=config_timezone(config))
    else:
        auto.next_run = None
    await db.flush()
    state = "on" if auto.enabled else "off"
    return f"Automation '{auto.name}' is {state} again."


_SECRET_FILE_RE = re.compile(
    r"(^\.env($|\.)|\.(key|pem|p12|pfx)$|credential|secret|"
    r"id_rsa|id_ed25519|\.netrc$)", re.IGNORECASE)


def file_snapshot_payload(target: Path, root: Path, *,
                          existed: bool,
                          previous_content: str | None,
                          after_content: str) -> dict[str, Any] | None:
    """Inverse payload for a file write/edit, or None when the file
    must not be snapshotted (secret-shaped name, oversize)."""
    if _SECRET_FILE_RE.search(target.name):
        return None
    if previous_content is not None and \
            len(previous_content) > MAX_FILE_SNAPSHOT_CHARS:
        return None
    return {
        "path": str(target),
        "root": str(root),
        "existed": existed,
        "previous_content": previous_content or "",
        "after_sha256": hashlib.sha256(
            after_content.encode("utf-8")).hexdigest(),
    }


async def _restore_file(db: AsyncSession, user_id: str,
                        payload: dict[str, Any]) -> str:
    target = Path(str(payload.get("path") or ""))
    root = Path(str(payload.get("root") or ""))
    try:
        target.resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        raise UndoError("That file is outside the workspace it was "
                        "written in, so nothing was changed.") from None
    # Conflict guard: if the file changed again after the journaled
    # write, restoring would silently destroy newer work.
    after_sha = str(payload.get("after_sha256") or "")
    if target.is_file():
        try:
            current = target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise UndoError(
                f"I could not read {target.name} to undo safely: "
                f"{exc}") from exc
        if after_sha and hashlib.sha256(
                current.encode("utf-8")).hexdigest() != after_sha:
            raise UndoError(
                f"{target.name} has changed since that write, so "
                "undo would overwrite newer work. Nothing was "
                "changed; edit it back by hand if you still want "
                "the old text.")
    elif payload.get("existed"):
        raise UndoError(f"{target.name} is already gone, so there "
                        "is nothing to put back.")
    if not payload.get("existed"):
        try:
            target.unlink(missing_ok=True)
        except OSError as exc:
            raise UndoError(f"Could not remove {target.name}: "
                            f"{exc}") from exc
        return f"Removed {target.name}, which that write created."
    from .json_store import atomic_write_text

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(target, str(payload.get("previous_content")
                                      or ""), encoding="utf-8")
    except OSError as exc:
        raise UndoError(f"Could not restore {target.name}: "
                        f"{exc}") from exc
    return f"{target.name} is back to its previous text."


_RESTORERS = {
    "setting_restore": _restore_setting,
    "note_delete": _delete_note,
    "note_restore": _restore_note,
    "artifact_delete": _delete_artifact,
    "artifact_restore": _restore_artifact,
    "workflow_delete": _delete_workflow,
    "workflow_restore": _restore_workflow,
    "automation_restore": _restore_automation,
    "file_restore": _restore_file,
}


async def undo_entry(db: AsyncSession, user_id: str,
                     entry_id: str | None = None, *,
                     via: str = "api") -> dict[str, Any]:
    """Undo one entry (or the newest pending one). Exactly once.

    Raises UndoError with plain words for: nothing to undo, not
    yours / not found, already undone, or a restore that cannot
    run (entry returns to pending for a later retry).
    """
    if entry_id:
        entry = await db.get(UndoJournalEntry, entry_id)
        if entry is None or entry.user_id != user_id:
            raise UndoError("That undo entry was not found. It may "
                            "be too old, or it belongs to another "
                            "account.")
    else:
        entry = (await db.execute(
            select(UndoJournalEntry)
            .where(UndoJournalEntry.user_id == user_id,
                   UndoJournalEntry.status == "pending")
            .order_by(desc(UndoJournalEntry.created_at),
                      desc(UndoJournalEntry.id)).limit(1))
        ).scalar_one_or_none()
        if entry is None:
            raise UndoError("There is nothing to undo.")
    # Capture plain values before any commit expires the row.
    entry_id = entry.id
    label = entry.label
    action = entry.action
    inverse_kind = entry.inverse_kind
    payload_json = entry.payload_json
    if entry.status == "undone":
        raise UndoError(f"'{label}' was already undone. "
                        "Undo works once, so nothing changed.")
    # The exactly-once claim: only the caller that flips
    # pending -> undoing may restore.
    claimed = await db.execute(
        update(UndoJournalEntry)
        .where(UndoJournalEntry.id == entry_id,
               UndoJournalEntry.user_id == user_id,
               UndoJournalEntry.status == "pending")
        .values(status="undoing"))
    if claimed.rowcount != 1:
        await db.rollback()
        raise UndoError(f"'{label}' is already being undone, "
                        "so nothing changed.")
    await db.commit()
    try:
        payload = json.loads(payload_json or "{}")
        if not isinstance(payload, dict):
            payload = {}
        restorer = _RESTORERS.get(inverse_kind)
        if restorer is None:
            raise UndoError("That kind of action cannot be undone "
                            "from the journal.")
        message = await restorer(db, user_id, payload)
        fresh = await db.get(UndoJournalEntry, entry_id)
        if fresh is not None:
            fresh.status = "undone"
            fresh.undone_at = _now()
            fresh.undone_via = via[:16]
            fresh.error = ""
        await db.commit()
    except UndoError as exc:
        await db.rollback()
        fresh = await db.get(UndoJournalEntry, entry_id)
        if fresh is not None and fresh.status == "undoing":
            fresh.status = "pending"
            fresh.error = str(exc)
            await db.commit()
        raise
    except Exception as exc:  # noqa: BLE001 — plain words, retryable
        await db.rollback()
        fresh = await db.get(UndoJournalEntry, entry_id)
        if fresh is not None and fresh.status == "undoing":
            fresh.status = "pending"
            fresh.error = f"Undo failed: {exc}"
            await db.commit()
        raise UndoError(f"Undo failed: {exc}. Nothing was marked "
                        "undone; you can try again.") from exc
    result = {"ok": True, "id": entry_id, "label": label,
              "action": action, "message": message}
    if inverse_kind == "setting_restore":
        # Callers apply the same live side effects as saving in
        # Settings, and tell the frontend to repaint / re-select.
        result["setting_key"] = str(payload.get("key") or "")
        result["setting_value"] = payload.get("previous")
    return result


async def apply_restored_setting_effects(user_id: str,
                                         key: str) -> None:
    """Live side effects after a setting undo (LAN gate, indexes).

    Best-effort, exactly like set_setting: the stored value stands
    even if a side effect fails.
    """
    if not key:
        return
    try:
        from .database import AsyncSessionLocal
        from .models import UserPreference
        from .settings_blob import apply_settings_side_effects, parse_settings_blob

        async with AsyncSessionLocal() as db:
            pref = await db.get(UserPreference, user_id)
            blob = parse_settings_blob(
                pref.settings_json if pref else None)
        await apply_settings_side_effects(blob, {key})
    except Exception:  # noqa: BLE001 — stored value stands
        pass
