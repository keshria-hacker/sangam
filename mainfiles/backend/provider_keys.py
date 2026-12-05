"""Per-account provider-key ownership helpers (SG-0094 / SG-0147).

Provider keys used to be global: ``ProviderKey`` was keyed by
``provider_id`` alone, with no owner column, so any authenticated
account could read (masked), overwrite, or delete the one shared key
for a provider — and every LLM call resolved that shared key for
everyone.

Scoping decision (recorded in ``docs/planning/CODEX_PROGRESS.md`` and
``docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md`` §5):

* ``provider_keys`` now carries a nullable ``user_id`` (FK to
  ``users``) and the primary key is ``(provider_id, user_id)``, so
  each account holds at most one key per provider.
* Existing rows keep ``user_id = NULL`` — legacy/global, unattributed.
  Provenance does not exist for them and must not be guessed, and
  there is deliberately NO claim flow for legacy keys (unlike
  files/chats, there is no project/chat/file linkage to check a claim
  against, so any account could seize a key it never owned).
* Resolution order for user U: U's own DB key -> the operator env key
  (explicit fallback) -> no key. Legacy (NULL-owner) rows are NEVER
  resolved. This is fail-closed: no account silently spends a key
  another account stored.
* Legacy rows are preserved (never deleted by this batch), listed as
  legacy presence only — no masked fragment, not even 6+4 chars of a
  key the viewer does not own — deletable by any authenticated account
  (they are ownerless), and a re-PUT by an account creates an owned
  row for that account (re-entry, not silent re-assignment).
* Key set/delete writes a ``security_audit`` row (actions
  ``provider_key.set`` / ``provider_key.delete``); refusals write
  nothing. No key material ever appears in an audit row, a log line,
  an error message, or a list response.

This module is the single place that loads provider-key rows by
``(provider_id, user_id)`` — ``db.get(ProviderKey, provider_id)``
stopped working when the primary key became composite, and every
caller must go through here so the owned/legacy distinction cannot
drift apart.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select

from .models import ProviderKey


def mask_key(api_key: str) -> str:
    """Mask a key for display: first 6 + last 4 chars, or a stub."""
    if not api_key:
        return "···"
    return f"{api_key[:6]}···{api_key[-4:]}" if len(api_key) > 10 else "···"


def _owner_clause(provider_id: str, user_id: str | None):
    if user_id is None:
        return (ProviderKey.provider_id == provider_id) & ProviderKey.user_id.is_(None)
    return (ProviderKey.provider_id == provider_id) & (ProviderKey.user_id == user_id)


async def get_provider_key_row(
    db: Any, provider_id: str, user_id: str | None
) -> ProviderKey | None:
    """Load the row for ``(provider_id, user_id)``.

    ``user_id=None`` loads the legacy (ownerless) row for the provider.
    """
    return await db.scalar(select(ProviderKey).where(_owner_clause(provider_id, user_id)))


async def get_owned_provider_key_row(
    db: Any, provider_id: str, user_id: str
) -> ProviderKey | None:
    """Load the caller's own row for a provider (never a legacy row)."""
    return await get_provider_key_row(db, provider_id, user_id)


async def get_legacy_provider_key_row(
    db: Any, provider_id: str
) -> ProviderKey | None:
    """Load the legacy (ownerless) row for a provider, if one exists."""
    return await get_provider_key_row(db, provider_id, None)


async def list_provider_key_rows(
    db: Any, user_id: str
) -> list[ProviderKey]:
    """All rows the caller may see: their own keys plus legacy rows."""
    result = await db.execute(
        select(ProviderKey).where(
            (ProviderKey.user_id == user_id) | ProviderKey.user_id.is_(None)
        )
    )
    return list(result.scalars().all())


async def delete_provider_key_row(
    db: Any, provider_id: str, user_id: str | None
) -> bool:
    """Delete the ``(provider_id, user_id)`` row; True when one existed.

    A Core DELETE, not ``session.delete``: SQLAlchemy's ORM delete
    refuses a row whose primary-key column is NULL ("Can't delete
    from table provider_keys using NULL for primary key value"), and
    legacy rows have ``user_id`` NULL. Every provider-key delete in
    the codebase goes through here. The caller should ``db.expunge``
    any ORM-loaded instance of the same row first.
    """
    from sqlalchemy import delete

    result = await db.execute(delete(ProviderKey).where(_owner_clause(provider_id, user_id)))
    return bool(result.rowcount)


def audit_provider_key(db: Any, *, user_id: str, action: str, provider_id: str) -> None:
    """Record a key set/delete in the audit table. Never carries key material."""
    from .security_guardrails import audit_row

    db.add(audit_row(
        run_id=provider_id,
        user_id=user_id,
        action=action,
        summary=f"Provider key {provider_id} {action.split('.', 1)[-1]} by {user_id}.",
    ))
