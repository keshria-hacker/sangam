"""Account ownership claims for legacy media sidecars.

Legacy migration Phase 2, second category (SG-0094 / SG-0147;
``docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md`` Phase 2). A
media sidecar is the JSON file ``<UPLOAD_DIR>/media/<id>.json``
(``api_routes/media_routes.py``) holding one media file's
``MediaAttachment`` metadata — ``id`` (12 hex chars), ``kind``,
``filename``, ``mime_type``, ``size_bytes``, ``url``, ``created_at``
(plus optional ``requires_vision`` / ``vision_provider`` /
``generated``) — with an optional top-level ``owner_id`` key that
``save_media_file`` writes only when it is given a non-None owner.
A sidecar with no ``owner_id`` key is legacy. Every current
``save_media_file`` caller passes an owner, so new sidecars are
owned; legacy sidecars are historic (pre-ownership) ones.

What the audit found, and what this slice does about it:

* Identity: the sidecar *is* the ownership record for its media —
  one sidecar describes exactly one byte file
  ``<UPLOAD_DIR>/media/<id>.<ext>`` — so sidecars can be claimed
  independently, by writing ``owner_id`` into the sidecar JSON.
  Bytes are never moved or renamed.
* Gates: ``load_media_attachment`` already enforces an owner match
  whenever ``owner_id`` is present, and ``GET /media/{id}``
  serves legacy sidecars to any authenticated account
  (``require_owner=False``). Claiming therefore needs no gate
  change: after a claim the media is servable only by the claimer,
  via the existing check — the same shape as the UploadedFile
  claim, which flips ``visible_to`` / download / delete by setting
  ``owner_id``.
* List/delete surface: there is none for media — no list route and
  no delete route exist — so a claim proves servability only, and
  this batch adds neither. (P16-LEFTOVERS later added an owner-only
  ``DELETE /media/{id}`` so agent-created media can be undone; still
  no list route.) A sidecar with no bytes is still
  claimable (the JSON write succeeds; ``GET /media/{id}`` then
  404s for everyone, bytes missing), the analogue of the
  ``stored_path=""`` UploadedFile placeholder.
* Not claimable here: byte files with no sidecar have no owner
  record at all (the inventory counts them as unknown
  provenance); the claim endpoint returns 404 for them, and a
  malformed sidecar (unparseable JSON, or not a JSON object)
  cannot be rewritten safely, so it also returns 404 rather than
  being claimed. Neither is touched on disk.
* Claiming is recorded twice, never silent: the sidecar itself
  (its ``owner_id``) and a durable audit row in the codebase's
  audit table (``security_audit``, action ``media.claim`` —
  ``run_id`` carries the media id, the table's only key). Only an
  actual transition writes an audit row; a no-op re-claim by the
  current owner writes nothing. The sidecar write is atomic
  (temp file + ``os.replace`` in the same directory); if the
  audit commit then fails, the original sidecar bytes are
  restored and the claim returns None instead of raising, so a
  claim never leaves the sidecar and the audit log disagreeing.

Out of scope for this slice (later Phase 2 categories):
chat-generated media and chats. No enforcement change, no
quarantine, no deletion, no guessed owners. The Phase 1
follow-up (owner delete of a URL-ingested UploadedFile leaving a
dangling notebook ``NotebookSource``) is untouched.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_MEDIA_ID = re.compile(r"[a-f0-9]{12}")
_MEDIA_DIR_NAME = "media"

# FIX10-PERF: a sidecar is a few hundred bytes by design. Reading
# one whole however large a corrupt/planted file grew was an
# unbounded memory load on every claim/serve check.
_MAX_SIDECAR_BYTES = 1024 * 1024

# FIX10-PERF: one claim lock per media id. The claim was
# read-check-replace with no serialisation, so two accounts
# claiming the same legacy sidecar concurrently both saw
# "ownerless", both wrote, both got success + an audit row —
# last writer silently won the ownership record. Sangam is a
# single-process desktop app, so an in-process lock per id is
# the whole critical section (the annotate-race precedent,
# CrossLoopLock included). Locks are only created for sidecars
# that exist, so the registry cannot grow on junk ids.
# FIX11-PERF: refcounted and forgotten when idle — the registry
# otherwise kept one lock per media id ever claimed, forever, in
# a long-lived desktop process. The refcount (guarded by a plain
# threading lock, claims may run on different loops) is taken
# before waiting and dropped after release, so a lock is only
# removed when no holder or waiter can still reference it.
_claim_locks: dict[str, list] = {}
_claim_locks_guard = threading.Lock()


class _ClaimLock:
    def __init__(self, media_id: str):
        self._media_id = media_id
        self._lock = None

    async def __aenter__(self):
        from .single_call_once import CrossLoopLock

        with _claim_locks_guard:
            entry = _claim_locks.get(self._media_id)
            if entry is None:
                entry = _claim_locks[self._media_id] = [CrossLoopLock(), 0]
            entry[1] += 1
            self._lock = entry[0]
        await self._lock.__aenter__()
        return self

    async def __aexit__(self, *exc):
        await self._lock.__aexit__(*exc)
        with _claim_locks_guard:
            entry = _claim_locks.get(self._media_id)
            if entry is not None and entry[0] is self._lock:
                entry[1] -= 1
                if entry[1] <= 0:
                    del _claim_locks[self._media_id]
        return False


def _claim_lock(media_id: str):
    return _ClaimLock(media_id)


def _sidecar_path(media_id: str) -> Path:
    # Mirrors ``api_routes/media_routes._sidecar_path`` (importing
    # that module here would be circular: the media routes import
    # this module for the claim endpoint).
    from .config import settings

    return Path(settings.UPLOAD_DIR) / _MEDIA_DIR_NAME / f"{media_id}.json"


def get_sidecar_record(media_id: str) -> dict | None:
    """Return the parsed sidecar JSON for ``media_id``, or None.

    None covers every unclaimable shape: a malformed id, a
    missing sidecar, unparseable JSON, or a JSON value that is
    not an object. The caller maps None to 404.
    """
    if not isinstance(media_id, str) or not _MEDIA_ID.fullmatch(media_id):
        return None
    try:
        with _sidecar_path(media_id).open("rb") as fh:
            raw = fh.read(_MAX_SIDECAR_BYTES + 1)
        if len(raw) > _MAX_SIDECAR_BYTES:
            return None
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        # RecursionError: a deeply-nested planted sidecar used to
        # 500 the claim/serve path instead of reading as malformed.
        return None
    return data if isinstance(data, dict) else None


def _sidecar_owner(data: dict) -> str | None:
    """The owner recorded in a sidecar, if it is a usable one.

    A missing, empty, or non-string ``owner_id`` is legacy: the
    old ``load_media_attachment`` gate refuses everyone for such
    a value, so claiming it writes a real owner rather than
    preserving a broken one.
    """
    owner = data.get("owner_id")
    return owner if isinstance(owner, str) and owner else None


async def claim_media_sidecar(db: Any, media_id: str, owner_id: str | None) -> dict | None:
    """Record ``owner_id`` in the sidecar for ``media_id``.

    Returns ``{"media_id", "owner_id", "legacy"}`` where
    ``legacy`` says whether the sidecar was ownerless before this
    call, or None when there is no session, no owner, no such
    sidecar, or the sidecar already belongs to someone else. An
    existing owner is never overwritten. A failed claim (including
    a failed audit commit, which restores the original sidecar
    bytes) returns None instead of raising.
    """
    if db is None or not owner_id or not media_id:
        return None
    # FIX10-PERF: serialise claims of the same sidecar (see
    # _claim_locks). The existence pre-check bounds lock creation
    # to real sidecars; the locked body re-reads the record, so a
    # claim that landed while this call waited is seen and the
    # loser returns None instead of overwriting the winner.
    if get_sidecar_record(media_id) is None:
        return None
    async with _claim_lock(media_id):
        return await _claim_media_sidecar_locked(db, media_id, owner_id)


async def _claim_media_sidecar_locked(
        db: Any, media_id: str, owner_id: str) -> dict | None:
    try:
        from .security_guardrails import audit_row

        record = get_sidecar_record(media_id)
        if record is None:
            return None
        existing = _sidecar_owner(record)
        if existing is not None and existing != owner_id:
            return None
        legacy = existing is None
        if legacy:
            path = _sidecar_path(media_id)
            with path.open("rb") as fh:
                original = fh.read(_MAX_SIDECAR_BYTES + 1)
            if len(original) > _MAX_SIDECAR_BYTES:
                return None
            claimed = dict(record)
            claimed["owner_id"] = owner_id
            payload = json.dumps(claimed).encode("utf-8")
            tmp = path.with_name(f".{media_id}.json.tmp-{uuid.uuid4().hex[:12]}")
            try:
                tmp.write_bytes(payload)
                os.replace(tmp, path)
            except Exception:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            try:
                db.add(audit_row(
                    run_id=media_id,
                    user_id=owner_id,
                    action="media.claim",
                    summary=(f"Media sidecar {media_id} "
                             f"({record.get('filename')}) claimed by "
                             f"{owner_id}; was legacy (no owner_id)."),
                ))
                await db.flush()
                await db.commit()
            except Exception:
                # The audit row did not land: put the sidecar back
                # so the two records cannot disagree.
                try:
                    restore = path.with_name(
                        f".{media_id}.json.tmp-{uuid.uuid4().hex[:12]}")
                    restore.write_bytes(original)
                    os.replace(restore, path)
                except OSError:
                    logger.warning(
                        "media sidecar claim rollback failed for %s", media_id)
                raise
        return {"media_id": media_id, "owner_id": owner_id, "legacy": legacy}
    except Exception as exc:  # noqa: BLE001 — a failed claim must not break the caller
        logger.warning("media sidecar ownership claim failed for %s: %s", media_id, exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001 — best effort after a failed claim
            pass
        return None
