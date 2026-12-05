"""Account ownership claims for legacy chats.

Legacy migration Phase 2, last category (SG-0094 / SG-0147;
``docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md`` Phase 2).
This module is the single place that decides who may claim a
``Chat`` row, mirroring the solved Design pattern
(``design_ownership.py`` / ``POST /designs/{project_id}/claim``)
and the UploadedFile claim (``file_ownership.py``):

* A chat with ``owner_id`` NULL is legacy. It stays readable
  by any authenticated account (``Chat.visible_to``) — for a
  chat with no project, ``owner_id`` NULL means visible to
  everyone; for a chat in a project, visibility keys off the
  project's owner (``Project.user_id``), so a project chat is
  visible to its project owner whether or not ``owner_id`` is
  set. No historic row is rewritten to establish this.
* An explicit ``POST /chats/{chat_id}/claim`` records the
  caller as owner. Claiming never overwrites an existing
  owner: a chat effectively owned by someone else is refused,
  and a re-claim by the current owner is a no-op.
* Claiming is recorded twice, never silent: the row itself
  (its ``owner_id``) and a durable audit row in the codebase's
  audit table (``security_audit``, action ``chat.claim`` — the
  migration plan requires row + audit log for claim endpoints).
  Only an actual transition writes an audit row; a no-op
  re-claim by the current owner writes nothing.
* The claim rule, exactly — the chat's effective owner is
  ``Chat.owner_id`` when set, else the owning user of its
  project (``Project.user_id`` where ``Chat.project_id`` is
  set and the project row exists), else None (ownerless
  legacy chat), the same ownership ``Chat.visible_to`` keys
  off and the same rule the chat-generated-media claim uses
  for its referencing chats:
  - Missing chat: not claimable here (the route returns 404).
  - Effective owner is another account: refused — the caller
    does not own the chat, directly or via its project, and
    claiming it would take it from that account. This covers
    a chat directly owned by another account, an ownerless
    chat in another account's project, and an ownerless chat
    whose direct owner was set by someone else. Nothing is
    changed and no audit row is written.
  - Effective owner is the caller via the project only
    (``owner_id`` NULL, project owned by the caller): the
    claim records the caller as the direct owner — the chat
    was ownerless in the direct column (``legacy`` True) and
    gains an explicit owner; visibility via the project is
    unchanged.
  - Effective owner is None (no direct owner, no project,
    or a project row that no longer exists): the claim
    records the caller as owner (``legacy`` True).
  - ``owner_id`` already the caller: a 200 no-op
    (``legacy`` False).
* Claiming changes only what the existing gates already key
  off ``owner_id`` / ``visible_to`` — nothing in the read,
  write or delete paths is touched here. After a claim, a
  chat with no project is listed, read and deleted only by
  the claimer (before the claim, per the plan §1, a legacy
  chat was deletable by any authenticated account); a project
  chat's visibility via its project is unchanged, but its
  direct owner is now recorded. Messages and their
  attachments inherit the chat owner for access, as they
  already do — the message, attachment and export routes all
  gate on ``visible_chat_scope`` / ``_chat_scope`` — so
  claiming a chat also restricts its messages and attachments
  to the claimer, and a chat-generated-media blob referenced
  only by the newly claimed chat becomes claimable afterwards
  (the previous Phase 2 category's 409 loop closes here).
* Out of scope: no enforcement change, no quarantine, no
  deletion, no guessed owners. The Phase 1 follow-up (owner
  delete leaving a dangling notebook ``NotebookSource``) is
  untouched. Phase 2 is complete with this category; the next
  steps are Phase 3 (inferable auto-adoption, dry-run first),
  Phase 4 (quarantine) and Phase 5 (enforcement).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


async def effective_chat_owner(db: Any, chat: Any) -> str | None:
    """Return the chat's effective owner id, or None for a legacy chat.

    The same rule the claim uses and ``Chat.visible_to`` keys off:
    ``Chat.owner_id`` when set, else the owning user of its project
    (``Project.user_id`` where ``Chat.project_id`` is set and the
    project row exists), else None. The delete gate
    (``DELETE /api/chats/{chat_id}``) shares this helper so the two
    routes can never drift apart on who owns a chat.
    """
    if chat.owner_id is not None:
        return chat.owner_id
    if chat.project_id is None:
        return None
    from sqlalchemy import select

    from .models import Project

    return await db.scalar(
        select(Project.user_id).where(Project.id == chat.project_id)
    )


async def claim_chat(db: Any, chat_id: str, owner_id: str | None) -> dict | None:
    """Record ``owner_id`` for ``chat_id`` if it has no effective owner yet.

    Returns ``{"chat_id", "owner_id", "legacy"}`` where ``legacy``
    says whether the chat was ownerless in the direct column
    before this call, or None when there is no session, no owner,
    no such chat, or the chat is effectively owned by someone
    else. An existing owner — direct or via the chat's project —
    is never overwritten. The claim and its audit row commit
    together so a later request on another session can see both;
    a commit failure rolls back and returns None instead of
    raising.
    """
    if db is None or not owner_id or not chat_id:
        return None
    try:
        from sqlalchemy import select

        from .models import Chat, Project
        from .security_guardrails import audit_row

        chat = await db.get(Chat, chat_id)
        if chat is None:
            return None
        if chat.owner_id is not None and chat.owner_id != owner_id:
            return None
        effective_owner = chat.owner_id
        if effective_owner is None and chat.project_id is not None:
            effective_owner = await db.scalar(
                select(Project.user_id).where(Project.id == chat.project_id)
            )
        if effective_owner is not None and effective_owner != owner_id:
            return None
        legacy = chat.owner_id is None
        if legacy:
            chat.owner_id = owner_id
            # Durable audit record for the transition (see module
            # docstring): run_id carries the chat id — the audit
            # table's only key — with the claim action.
            db.add(audit_row(
                run_id=chat_id,
                user_id=owner_id,
                action="chat.claim",
                summary=(f"Chat {chat_id} ({chat.title}) claimed by "
                         f"{owner_id}; was legacy (owner NULL)."),
            ))
        await db.flush()
        await db.commit()
        return {"chat_id": chat_id, "owner_id": owner_id, "legacy": legacy}
    except Exception as exc:  # noqa: BLE001 — a failed claim must not break the caller
        logger.warning("chat ownership claim failed for %s: %s", chat_id, exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001 — best effort after a failed claim
            pass
        return None
