"""
memory/log.py — Phase 3 batch P3-2 (mem0-style ADD-only memory log).

The write side of Sangam's memory was update-in-place: a correction
rewrote the old Chroma row (``store.update_memory``) and a retraction
deleted it, so history was silently lost. This module is the
append-only alternative, adapted from mem0's single-pass ADD-only
extraction (one write, no UPDATE/DELETE — memories accumulate,
nothing is overwritten):

- Every memory write is an event in the ``memory_log`` table
  (``ADD`` / ``CORRECT`` / ``SUPERSEDE`` / ``RETRACT``).
- A correction appends a NEW Chroma record and logs a ``CORRECT``
  event carrying ``supersedes_id`` — the old row is never rewritten.
- The log has no update/delete API at all: there is deliberately no
  function in this module that mutates or removes a log row, so
  history is preserved by construction, not by discipline.
- ``superseded_memory_ids`` is the read side retrieval consults to
  demote superseded records (see ``retrieval.superseded_factors``).

The log is SQLite; Chroma stays the retrieval store. The log is the
audit/supersession authority, Chroma the search index — the two are
kept consistent by writing the log event only after the Chroma
write succeeds.

Explicit user DELETE/UPDATE via the existing endpoints remain
available (user-directed forgetting is a different act from system
correction — see D-P3-2-1 in the P3-2 batch file); the ADD-only rule
binds the *system* write path (append / correct / consolidate).
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, String, Text, desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base
from .defense import scan_text
from .models import MemoryKind, MemoryRecord

LOG_EVENTS = ("ADD", "CORRECT", "SUPERSEDE", "RETRACT")


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return f"log-{uuid.uuid4().hex[:12]}"


class MemoryLogEntry(Base):
    """One append-only memory write event. No update/delete API
    exists for this table (see module docstring)."""

    __tablename__ = "memory_log"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    memory_id: Mapped[str] = mapped_column(String(32), index=True)
    event: Mapped[str] = mapped_column(String(16))
    # Verbatim content of the record this event created (empty for
    # RETRACT, which creates no record).
    content: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(16), default="episodic")
    chat_id: Mapped[str] = mapped_column(String(64), default="")
    supersedes_id: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


def log_entry_out(row: MemoryLogEntry) -> dict:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "memory_id": row.memory_id,
        "event": row.event,
        "content": row.content,
        "kind": row.kind,
        "chat_id": row.chat_id,
        "supersedes_id": row.supersedes_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def _log_event(
    db: AsyncSession, user_id: str, memory_id: str, event: str,
    content: str = "", kind: str = "episodic", chat_id: str = "",
    supersedes_id: str | None = None,
) -> MemoryLogEntry:
    row = MemoryLogEntry(
        id=_new_id(), user_id=user_id, memory_id=memory_id, event=event,
        content=content or "", kind=kind, chat_id=chat_id,
        supersedes_id=supersedes_id,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def append_memory(
    db: AsyncSession, content: str, user_id: str = "",
    kind: MemoryKind | str = MemoryKind.EPISODIC, chat_id: str = "",
    room: str = "default", drawer: str = "general",
    linked_memory_ids: list[str] | None = None,
) -> tuple[MemoryRecord | None, dict]:
    """The canonical retain path (ADD-only).

    Runs the Memory Defense scan first: a ``block`` finding refuses
    the write (returns ``(None, scan)`` — nothing is stored); a
    ``redact`` finding stores the redacted text. On success stores
    the record verbatim in Chroma, logs the ``ADD`` event, and links
    extracted entities (best-effort, never fails the write).
    Returns ``(record, scan)`` where ``scan`` is the defense report.
    """
    from .store import save_memory  # noqa: PLC0415 — lazy: store is heavy (chromadb)

    scan = scan_text(content or "")
    if scan["action"] == "block":
        return None, scan
    text = scan["redacted_text"]
    record = await save_memory(
        text, kind=kind, chat_id=chat_id, user_id=user_id,
        room=room, drawer=drawer, linked_memory_ids=linked_memory_ids,
    )
    if record is None:
        return None, scan
    await _log_event(
        db, user_id, record.id, "ADD", content=text,
        kind=record.kind.value, chat_id=chat_id,
    )
    try:
        from .entities import link_memory_entities  # noqa: PLC0415 — lazy: avoid import cycle via graph

        await link_memory_entities(db, user_id, record.id, text)
    except Exception:  # noqa: BLE001 — entity linking never fails a retain
        pass
    return record, scan


async def correct_memory(
    db: AsyncSession, user_id: str, memory_id: str, new_content: str,
    kind: MemoryKind | str | None = None,
) -> tuple[MemoryRecord | None, dict]:
    """Correct a memory the ADD-only way.

    Appends a NEW record and logs a ``CORRECT`` event with
    ``supersedes_id`` pointing at the old record. The old Chroma row
    is left untouched — retrieval demotes it via
    ``superseded_memory_ids`` instead of rewriting it. Raises
    ``ValueError`` when the old record does not exist or belongs to
    another account; returns ``(None, scan)`` when the defense scan
    blocks the correction.
    """
    from .store import get_memory  # noqa: PLC0415 — lazy: store is heavy (chromadb)

    old = await get_memory(memory_id)
    if old is None or (user_id and old.user_id not in ("", user_id)):
        raise ValueError("Memory not found")
    scan = scan_text(new_content or "")
    if scan["action"] == "block":
        return None, scan
    from .store import save_memory  # noqa: PLC0415 — lazy: store is heavy (chromadb)

    record = await save_memory(
        scan["redacted_text"],
        kind=kind if kind is not None else old.kind,
        chat_id=old.chat_id, user_id=old.user_id or user_id,
        room=old.room, drawer=old.drawer,
        linked_memory_ids=[*old.linked_memory_ids, old.id],
    )
    if record is None:
        return None, scan
    await _log_event(
        db, record.user_id, record.id, "CORRECT",
        content=scan["redacted_text"], kind=record.kind.value,
        chat_id=record.chat_id, supersedes_id=old.id,
    )
    try:
        from .entities import link_memory_entities  # noqa: PLC0415 — lazy: avoid import cycle via graph

        await link_memory_entities(db, record.user_id, record.id, scan["redacted_text"])
    except Exception:  # noqa: BLE001 — entity linking never fails a retain
        pass
    return record, scan


async def supersede_memory(
    db: AsyncSession, user_id: str, memory_id: str, replacement_id: str | None = None,
) -> MemoryLogEntry:
    """Record that a memory is superseded (event only — no row is
    rewritten or deleted). The event's ``memory_id`` is the OLD
    record being superseded and ``supersedes_id`` the replacement
    (the opposite side from a CORRECT event, whose ``memory_id``
    is the new record — see ``superseded_memory_ids``).
    ``replacement_id`` must already exist as a memory when given;
    it is recorded on the event, not invented here. Raises
    ``ValueError`` when the memory does not exist."""
    from .store import get_memory  # noqa: PLC0415 — lazy: store is heavy (chromadb)

    old = await get_memory(memory_id)
    if old is None or (user_id and old.user_id not in ("", user_id)):
        raise ValueError("Memory not found")
    if replacement_id is not None:
        replacement = await get_memory(replacement_id)
        if replacement is None:
            raise ValueError("Replacement memory not found")
    return await _log_event(
        db, user_id, memory_id, "SUPERSEDE", content=old.content,
        kind=old.kind.value, chat_id=old.chat_id,
        supersedes_id=replacement_id,
    )


async def list_log(
    db: AsyncSession, user_id: str, memory_id: str | None = None,
    limit: int = 100,
) -> list[MemoryLogEntry]:
    """Append-only history, newest first. No filter besides owner
    (and optionally one memory id) — the log is an audit trail."""
    stmt = select(MemoryLogEntry).where(MemoryLogEntry.user_id == user_id)
    if memory_id:
        stmt = stmt.where(
            (MemoryLogEntry.memory_id == memory_id)
            | (MemoryLogEntry.supersedes_id == memory_id)
        )
    rows = (await db.execute(
        stmt.order_by(desc(MemoryLogEntry.created_at), desc(MemoryLogEntry.id))
        .limit(min(max(1, limit), 500))
    )).scalars().all()
    return list(rows)


async def superseded_memory_ids(db: AsyncSession, user_id: str) -> set[str]:
    """Ids that are superseded (the old side of a correction).

    The two events store the pair on opposite sides, by design:
    a CORRECT event's ``memory_id`` is the NEW record and its
    ``supersedes_id`` the OLD one it replaces; a SUPERSEDE event's
    ``memory_id`` is the OLD record being marked superseded and its
    ``supersedes_id`` the replacement. Either way this returns the
    OLD ids. Best-effort: a DB problem yields an empty set and
    retrieval proceeds without the demotion."""
    try:
        rows = (await db.execute(
            select(
                MemoryLogEntry.event,
                MemoryLogEntry.memory_id,
                MemoryLogEntry.supersedes_id,
            ).where(
                MemoryLogEntry.user_id == user_id,
                MemoryLogEntry.event.in_(("CORRECT", "SUPERSEDE")),
            )
        )).all()
        out: set[str] = set()
        for event, memory_id, supersedes_id in rows:
            if event == "CORRECT" and supersedes_id:
                out.add(str(supersedes_id))
            elif event == "SUPERSEDE" and memory_id:
                out.add(str(memory_id))
        return out
    except Exception:  # noqa: BLE001 — retrieval must never fail on the log
        return set()


def _no_log_mutation_api() -> None:
    """Documentation anchor, not called: this module deliberately
    exposes no update/delete function for ``memory_log`` rows. Any
    future "edit the log" need must go through a new compensating
    event, never a rewrite."""
    raise NotImplementedError("the memory log is append-only by design")


__all__: list[str] = [
    "LOG_EVENTS",
    "MemoryLogEntry",
    "append_memory",
    "correct_memory",
    "list_log",
    "log_entry_out",
    "supersede_memory",
    "superseded_memory_ids",
]
