"""Account ownership claims for legacy uploaded files.

Legacy migration Phase 2, first category (SG-0094 / SG-0147;
``docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md`` Phase 2). This
module is the single place that decides who may claim an
``UploadedFile`` row, mirroring the solved Design pattern
(``design_ownership.py`` / ``POST /designs/{project_id}/claim``):

* A row with ``owner_id`` NULL is legacy. It stays readable by any
  authenticated account (``UploadedFile.visible_to``), the same
  compatibility rule as legacy ownerless chats and designs. No
  historic row is rewritten to establish this.
* An explicit ``POST /files/{id}/claim`` records the caller as
  owner. Claiming never overwrites an existing owner: a row already
  owned by someone else is refused, and a re-claim by the same owner
  is a no-op.
* Claiming is recorded twice, never silent: the row itself (its
  ``owner_id``) and a durable audit row in the codebase's audit
  table (``security_audit``, action ``file.claim`` — the Design
  claim likewise records ``design.claim``; the migration plan
  requires row + audit log for claim endpoints, and this is the
  only durable audit table). Only an actual transition writes an audit row; a no-op
  re-claim by the current owner writes nothing.
* Claiming changes only what the existing gates already key off
  ``owner_id`` — nothing in the read/write paths is touched here.
  After a claim, preview and the Files list (``visible_to``) admit
  only the claimer, and original download and delete (which require
  ``owner_id == user.id``) go from available-to-no-one to
  available-to-the-claimer. A legacy row with ``stored_path=""``
  (a URL/crawl-ingested placeholder) gains preview/list/delete for
  the claimer, but still has no original bytes to download.

Out of scope for this slice (later Phase 2 categories): media
sidecars, chat-generated media, and chats. No enforcement change,
no quarantine, no deletion, no guessed owners.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


async def claim_uploaded_file(db: Any, file_id: str, owner_id: str | None) -> dict | None:
    """Record ``owner_id`` for ``file_id`` if it has no owner yet.

    Returns ``{"file_id", "owner_id", "legacy"}`` where ``legacy``
    says whether the row was ownerless before this call, or None
    when there is no session, no owner, no such row, or the row
    already belongs to someone else. An existing owner is never
    overwritten. The claim and its audit row commit together so a
    later request on another session can see both; a commit failure
    rolls back and returns None instead of raising.
    """
    if db is None or not owner_id or not file_id:
        return None
    try:
        from .models import UploadedFile
        from .security_guardrails import audit_row

        row = await db.get(UploadedFile, file_id)
        if row is None:
            return None
        if row.owner_id is not None and row.owner_id != owner_id:
            return None
        legacy = row.owner_id is None
        if legacy:
            row.owner_id = owner_id
            # Durable audit record for the transition (see module
            # docstring): run_id carries the file id — the audit
            # table's only key — with the claim action.
            db.add(audit_row(
                run_id=file_id,
                user_id=owner_id,
                action="file.claim",
                summary=(f"Uploaded file {file_id} ({row.filename}) claimed "
                         f"by {owner_id}; was legacy (owner NULL)."),
            ))
        await db.flush()
        await db.commit()
        return {"file_id": file_id, "owner_id": owner_id, "legacy": legacy}
    except Exception as exc:  # noqa: BLE001 — a failed claim must not break the caller
        logger.warning("uploaded-file ownership claim failed for %s: %s", file_id, exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001 — best effort after a failed claim
            pass
        return None
