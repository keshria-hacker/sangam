"""
api_routes/memory_routes.py — long-term memory management API.

Sangam-native: typed memories (episodic/semantic/procedural) with
importance-ranked recall, user-curated via these endpoints.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Literal

from fastapi import Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..auth import get_current_user
from ..database import get_db
from ..memory import (
    MemoryKind,
    MemoryRecord,
    claim_memory,
    consolidate,
    delete_memory,
    get_memory,
    list_memories,
    memory_stats,
    recall,
    save_memory,
)
from ..memory.entities import prune_entity_links_for_memory
from ..memory.store import list_memories_page, memory_export_pages, update_memory
from .common import router
from .memory_access import require_visible_memory, visible_memory_filters


# P51B22-B: plain words for a memory kind ("fact", "event",
# "how-to") map to the stored vocabulary; the jargon names
# stay accepted in any case. Junk still refuses naming choices.
_MEMORY_KIND_WORDS = {
    "fact": "semantic", "facts": "semantic",
    "event": "episodic", "events": "episodic",
    "experience": "episodic",
    "how-to": "procedural", "how to": "procedural",
    "skill": "procedural", "procedure": "procedural",
}


def _clean_memory_kind(value):
    if isinstance(value, str):
        kind = " ".join(value.strip().lower().split())
        return _MEMORY_KIND_WORDS.get(kind, kind)
    return value

class MemoryIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=2000)
    kind: Literal["episodic", "semantic", "procedural"] = "semantic"
    _kind_words = field_validator("kind", mode="before")(
        classmethod(lambda cls, v: _clean_memory_kind(v)))
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    room: str = Field(default="default", max_length=64)
    drawer: str = Field(default="general", max_length=64)
    # P8-MEM-1: scope is a privacy boundary. project scope requires
    # project_id of a project the caller owns (validated in route).
    scope: Literal["personal", "project", "chat"] = "personal"
    project_id: str = Field(default="", max_length=32)
    chat_id: str = Field(default="", max_length=32)
    valid_from: str = Field(default="", max_length=40)
    valid_until: str = Field(default="", max_length=40)


def _parse_validity(value: str, label: str):
    # FIX16: junk/reversed validity bounds saved happily and were
    # then silently ignored (junk) or hid the memory forever
    # (reversed window) at recall time.
    from datetime import UTC, datetime

    text = (value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=f"{label} must be an ISO date or datetime.") from None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _validate_memory_write(content: str, room: str, drawer: str,
                           valid_from: str, valid_until: str,
                           *, check_room_chars: bool = True):
    """FIX16: plain refusals before any save. A whitespace-only
    memory used to reach save_memory, return None and surface as
    a 500 "Could not save memory" (the edit path already refused
    blank text plainly); blank room/drawer saved as blank rooms
    in the rooms list. Returns cleaned (room, drawer)."""
    if not (content or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Write the memory first.")
    room = (room or "").strip() or "default"
    drawer = (drawer or "").strip() or "general"
    if check_room_chars and ("/" in room or "/" in drawer):
        raise HTTPException(
            status_code=422,
            detail="Room and drawer names cannot contain '/'.")
    start = _parse_validity(valid_from, "valid_from")
    end = _parse_validity(valid_until, "valid_until")
    if start is not None and end is not None and end < start:
        raise HTTPException(
            status_code=422,
            detail="valid_until must not be before valid_from.")
    return room, drawer


class MemoryOut(BaseModel):
    id: str
    content: str
    kind: str
    importance: float
    chat_id: str = ""
    access_count: int = 0
    created_at: str = ""
    score: float | None = None
    room: str = "default"
    drawer: str = "general"
    scope: str = "personal"
    project_id: str = ""
    status: str = "active"
    source_quote: str = ""
    origin: str = "legacy"
    confidence: float = 0.0
    valid_from: str = ""
    valid_until: str = ""

    @classmethod
    def from_record(cls, record: MemoryRecord, with_score: bool = False) -> "MemoryOut":
        return cls(
            id=record.id,
            content=record.content,
            kind=record.kind.value,
            importance=round(record.importance, 3),
            chat_id=record.chat_id,
            access_count=record.access_count,
            created_at=record.created_at.isoformat(),
            score=round(record.score, 4) if with_score else None,
            room=record.room,
            drawer=record.drawer,
            scope=record.scope,
            project_id=record.project_id,
            status=record.status,
            source_quote=record.source_quote,
            origin=record.origin,
            confidence=round(record.confidence, 3),
            valid_from=record.valid_from,
            valid_until=record.valid_until,
        )


@router.get("/memory", response_model=list[MemoryOut])
async def search_memories(
    response: Response,
    q: str = "",
    kind: Literal["episodic", "semantic", "procedural"] | None = None,
    limit: int = 20,
    offset: int = 0,
    scope_filter: Literal["personal", "project", "chat", "all"] = Query(
        default="all", alias="scope"),
    project_id: str = "",
    status: Literal["active", "pending", "rejected"] | None = None,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Search memories (q) or list recent ones. Ranked best-first on search.

    P16-LEFTOVERS: ``offset`` pages both paths (Settings showed only
    the first 30). The list shape is unchanged for existing callers;
    paging truth rides in headers — ``X-Sangam-Total`` (exact on the
    list path; a ranked search has no honest total, so it is absent
    there) and ``X-Sangam-Has-More``.
    """
    if offset < 0:
        raise HTTPException(status_code=422,
                            detail="offset must not be negative")
    # FIX30-BACKEND: huge offset overflowed SQLite / recall top_k.
    offset = min(offset, 100_000_000)
    limit = min(max(1, limit), 100)
    kinds = [MemoryKind(kind)] if kind else None
    scope = await visible_memory_filters(db, user.id)
    if q.strip():
        # Management search sees every scope the caller owns when
        # scope=all (default): recall per scope and merge by score.
        # Fetch one past the page to know has_more; a status filter
        # post-filters, so widen the fetch until the page fills or
        # recall stops returning more (bounded).
        # P17-PERF: scope=all used to recall personal+project+chat
        # per page. With no project_id the project recall provably
        # returns [] (memory_in_scope requires the id), and with no
        # context chat the chat recall returns exactly the personal
        # candidate set (chat records need their chat_id; personal
        # records pass both) — same merged ranking, 3 recalls -> 1
        # (2 when a project is named). Explicit scopes unchanged.
        if scope_filter == "all":
            wanted = ["personal"] + (["project"] if project_id else [])
        else:
            wanted = [scope_filter]
        fetch_k = offset + limit + 1
        while True:
            merged: list[MemoryRecord] = []
            saturated = False
            for one in wanted:
                found = await recall(
                    q, top_k=fetch_k, kinds=kinds, touch=False, scope=one,
                    project_id=project_id,
                    include_pending=status in (None, "pending"), **scope)
                saturated = saturated or len(found) >= fetch_k
                merged += found
            merged.sort(key=lambda r: (r.score, r.id), reverse=True)
            seen: set[str] = set()
            ranked = []
            for record in merged:
                if record.id not in seen:
                    seen.add(record.id)
                    ranked.append(record)
            if status is not None:
                ranked = [r for r in ranked if r.status == status]
            if (len(ranked) > offset + limit or not saturated
                    or fetch_k >= 1000):
                break
            fetch_k = min(1000, fetch_k * 2)
        records = ranked[offset:offset + limit]
        response.headers["X-Sangam-Has-More"] = (
            "true" if len(ranked) > offset + limit else "false")
        return [MemoryOut.from_record(r, with_score=True) for r in records]
    records, total = await list_memories_page(
        kind=MemoryKind(kind) if kind else None, limit=limit,
        offset=offset,
        scope=None if scope_filter == "all" else scope_filter,
        project_id=project_id or None, status=status, **scope)
    response.headers["X-Sangam-Total"] = str(total)
    response.headers["X-Sangam-Has-More"] = (
        "true" if offset + len(records) < total else "false")
    return [MemoryOut.from_record(r) for r in records]


@router.post("/memory", response_model=MemoryOut, status_code=201)
async def create_memory(payload: MemoryIn, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """Explicitly save a memory (the user telling Sangam to remember).

    P8-MEM-1: the defense scan now runs here too (it was bypassed) —
    a secret-shaped paste is refused with the pattern names, PII is
    stored redacted. Project scope requires owning the project.
    """
    from ..memory.defense import scan_text

    room, drawer = _validate_memory_write(
        payload.content, payload.room, payload.drawer,
        payload.valid_from, payload.valid_until)
    scan = scan_text(payload.content)
    if scan["action"] == "block":
        raise HTTPException(status_code=422, detail={
            "code": "memory_defense_block",
            "message": "This looks like a secret, so it was not saved.",
            "patterns": [f["pattern"] for f in scan["findings"]],
        })
    if payload.scope == "project":
        from sqlalchemy import select as _select

        from ..models import Project

        owned = await db.scalar(_select(Project.id).where(
            Project.id == payload.project_id, Project.user_id == user.id))
        if not owned:
            raise HTTPException(status_code=404, detail="Project not found")
    if payload.scope == "chat" and not payload.chat_id:
        raise HTTPException(status_code=422,
                            detail="chat scope needs a chat_id")
    record = await save_memory(
        scan["redacted_text"],
        user_id=user.id,
        kind=MemoryKind(payload.kind),
        importance=payload.importance if payload.importance is not None else 0.9,
        room=room,
        drawer=drawer,
        scope=payload.scope,
        project_id=payload.project_id,
        chat_id=payload.chat_id,
        origin="manual",
        source_quote=scan["redacted_text"],
        valid_from=payload.valid_from,
        valid_until=payload.valid_until,
    )
    if record is None:
        raise HTTPException(status_code=500, detail="Could not save memory")
    return MemoryOut.from_record(record)


def _export_str(record: MemoryRecord, field: str, default: str = "") -> str:
    """Export fields are always JSON strings; a record missing a
    newer field (legacy/mock) exports its default, never a 500."""
    value = getattr(record, field, default)
    return value if isinstance(value, str) else default


def _memory_export_row(record: MemoryRecord) -> dict:
    return {
        "id": record.id,
        "content": record.content,
        "kind": record.kind.value,
        "importance": round(record.importance, 3),
        "room": record.room,
        "drawer": record.drawer,
        "chat_id": record.chat_id,
        "access_count": record.access_count,
        "created_at": record.created_at.isoformat(),
        # Exports-owner-fields batch (SG-0094/SG-0147): the opaque
        # owner id ("" for a legacy row). No owner identity
        # (email/name) is ever exported.
        "user_id": record.user_id,
        "scope": _export_str(record, "scope", "personal"),
        "project_id": _export_str(record, "project_id", ""),
        "status": _export_str(record, "status", "active"),
        "source_quote": _export_str(record, "source_quote", ""),
        "origin": _export_str(record, "origin", ""),
        "valid_from": _export_str(record, "valid_from", ""),
        "valid_until": _export_str(record, "valid_until", ""),
    }


def _stream_memory_export(pages: Iterator[list[MemoryRecord]]) -> Iterator[bytes]:
    yield b"["
    sep = b""
    for page in pages:
        if page:
            payload = ",".join(json.dumps(_memory_export_row(record), ensure_ascii=False) for record in page)
            yield sep + payload.encode("utf-8")
            sep = b","
    yield b"]"


@router.get("/memory/export")
async def export_memories(
    kind: Literal["episodic", "semantic", "procedural"] | None = None,
    all_records: bool = Query(default=False, alias="all"),
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Return a bounded export by default and stream the visible inventory on request.

    Exports-owner-fields batch (SG-0094/SG-0147): exports are scoped to
    the caller's own memories only (``include_installation=False``) —
    legacy (``user_id=""``) memories are no longer exported to any
    account. List/read paths are untouched: legacy memories stay
    readable in-app, and the Knowledge Bundle's memory section calls
    this endpoint, so it closes with it. Legacy memories regain an
    honest path via POST /memory/import (restores them as legacy)
    and POST /memory/{id}/claim.
    """
    scope = await visible_memory_filters(db, user.id, include_installation=False)
    memory_kind = MemoryKind(kind) if kind else None
    headers = {
        "Content-Disposition": "attachment; filename=sangam-memories.json",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    try:
        if all_records:
            pages = await run_in_threadpool(memory_export_pages, memory_kind, **scope)
            return StreamingResponse(_stream_memory_export(pages), media_type="application/json", headers=headers)
        records = await list_memories(kind=memory_kind, limit=200, strict=True, **scope)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Saved memories are temporarily unavailable.") from exc
    return JSONResponse(content=[_memory_export_row(record) for record in records], headers=headers)


class MemoryImportRow(BaseModel):
    """One row of a memory export, as accepted by POST /memory/import.

    Extra export fields (``id``, ``chat_id``, ``access_count``,
    ``created_at``, ``linked_memory_ids``, ``status``, ``origin``)
    are named and ignored: imports get fresh ids, land pending
    with import origin whatever the file claimed, and a
    ``chat_id`` / linked id from another installation must never
    re-link a memory to a chat that is not its own. RAH-E: any
    other key (a misspelt ``kindd`` / ``valid_untill``) refuses
    the whole file instead of importing with defaults.
    """

    model_config = ConfigDict(extra="forbid")

    # Export-only fields, accepted and ignored (see docstring).
    id: object = None
    chat_id: object = None
    access_count: object = None
    created_at: object = None
    linked_memory_ids: object = None
    status: object = None
    origin: object = None

    content: str = Field(min_length=1, max_length=2000)
    kind: Literal["episodic", "semantic", "procedural"] = "semantic"
    _kind_words = field_validator("kind", mode="before")(
        classmethod(lambda cls, v: _clean_memory_kind(v)))
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    room: str = Field(default="default", max_length=64)
    drawer: str = Field(default="general", max_length=64)
    # Opaque owner id from the export row; "" or absent = legacy.
    user_id: str = Field(default="", max_length=32)
    scope: Literal["personal", "project", "chat"] = "personal"
    project_id: str = Field(default="", max_length=32)
    source_quote: str = Field(default="", max_length=500)
    valid_from: str = Field(default="", max_length=40)
    valid_until: str = Field(default="", max_length=40)


@router.post("/memory/import", status_code=201)
async def import_memories(payload: list[MemoryImportRow],
                          db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Restore exported memories. Legacy rows restore as legacy; the importer's own rows restore as theirs.

    Exports-owner-fields batch (SG-0094/SG-0147): the honest re-entry
    path for memory exports (previously only POST /memory, which
    silently laundered everything into the caller's fresh rows, or
    POST /memory/ops/apply ADD). A row whose ``user_id`` is another
    account's on this installation is refused with 422 and nothing
    is imported. A row with no ``user_id`` (an old export, which
    carries no provenance) restores as legacy. Imports get fresh
    ids; the import is recorded in the audit log (``memory.import``).
    """
    from uuid import uuid4

    from ..security_guardrails import audit_row

    if not payload:
        raise HTTPException(
            status_code=422,
            detail="That memories file is empty, so there is "
                   "nothing to import. Export your memories "
                   "from Sangam first, then import that file.")
    if len(payload) > 1000:
        raise HTTPException(
            status_code=413,
            detail="That file has more than 1,000 memories. "
                   "Split it and import it in parts. Nothing "
                   "was imported.")
    # FIX16: validate every row before saving any — a blank,
    # secret-shaped or bad-window row mid-list used to 500 after
    # the earlier rows were already imported (partial import
    # reported as total failure; a retry then duplicated them).
    from ..memory.defense import scan_text as _scan_text

    for row in payload:
        _validate_memory_write(
            row.content, row.room, row.drawer,
            row.valid_from, row.valid_until,
            check_room_chars=False)
        if _scan_text(row.content)["action"] == "block":
            raise HTTPException(
                status_code=422,
                detail="An imported memory looks like a secret, "
                       "so nothing was imported.")
    foreign = [row for row in payload if row.user_id not in ("", user.id)]
    if foreign:
        raise HTTPException(
            status_code=422,
            detail="Some memories in that file belong to "
                   "another account, so nothing was imported.",
        )
    # FIX9-SPEED: project ownership for the whole import in one
    # query (was one query per project-scoped row, up to 1,000).
    owned_projects: set[str] = set()
    project_ids = list(dict.fromkeys(
        row.project_id for row in payload
        if row.scope == "project" and row.project_id))
    if project_ids:
        from sqlalchemy import select as _select

        from ..models import Project

        owned_projects = set((await db.scalars(_select(Project.id).where(
            Project.id.in_(project_ids),
            Project.user_id == user.id))).all())
    imported: list[str] = []
    legacy_count = 0
    # RAH-E: exact duplicate rows in one file piled up as
    # separate pending memories; import each once, count rest.
    seen_rows: set = set()
    skipped_duplicates = 0
    for row in payload:
        dedup_key = (
            row.content.strip(), row.kind, row.importance,
            row.room, row.drawer, row.user_id, row.scope,
            row.project_id, row.source_quote,
            row.valid_from, row.valid_until)
        if dedup_key in seen_rows:
            skipped_duplicates += 1
            continue
        seen_rows.add(dedup_key)
        # Project scope only restores into a project the importer
        # owns; otherwise it honestly lands as personal.
        restore_scope, restore_project = row.scope, row.project_id
        if restore_scope == "project" \
                and restore_project not in owned_projects:
            restore_scope, restore_project = "personal", ""
        if restore_scope == "chat":
            restore_scope = "personal"  # chat ids never re-link on import
        record = await save_memory(
            row.content,
            user_id=row.user_id,
            kind=MemoryKind(row.kind),
            importance=row.importance if row.importance is not None else 0.9,
            room=row.room,
            drawer=row.drawer,
            scope=restore_scope,
            project_id=restore_project,
            source_quote=row.source_quote,
            origin="import",
            # SAFE-0 Batch 2: imported memories are untrusted
            # until the owner reviews them — never live on import,
            # whatever status the file claimed.
            status="pending",
            valid_from=row.valid_from,
            valid_until=row.valid_until,
            defense_scan=True,
        )
        if record is None:
            raise HTTPException(status_code=500, detail="Could not import memories")
        imported.append(record.id)
        if not row.user_id:
            legacy_count += 1
    db.add(audit_row(
        run_id=f"memory-import-{uuid4().hex[:12]}", user_id=user.id, action="memory.import",
        summary=(f"{len(imported)} memories imported by {user.id} "
                 f"({legacy_count} legacy, {len(imported) - legacy_count} owned)."),
    ))
    await db.commit()
    return {"imported": len(imported), "legacy": legacy_count,
            "owned": len(imported) - legacy_count, "ids": imported,
            "skipped_duplicates": skipped_duplicates,
            "pending_review": len(imported)}


@router.post("/memory/{memory_id}/claim")
async def claim_memory_endpoint(memory_id: str,
                                db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Claim a legacy (ownerless) memory for the signed-in account.

    Exports-owner-fields batch (SG-0094/SG-0147): the missing memory
    claim endpoint, following the file-claim precedent — a legacy
    memory had no honest path at all before this. A memory owned by
    another account returns 404 with the same "Memory not found"
    message as a missing memory (D-STAB7-4) and is unchanged, with
    no audit row; a re-claim by the current owner is a 200 no-op
    that writes no second audit row. Only the ``user_id`` metadata
    changes. (Chroma and the SQL audit log are separate stores, so
    the audit write is best-effort after the claim itself succeeds.)
    """
    import logging

    from ..security_guardrails import audit_row

    record = await get_memory(memory_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    if record.user_id not in ("", user.id):
        raise HTTPException(status_code=404, detail="Memory not found")
    if record.user_id == user.id:
        return {"memory_id": memory_id, "owner_id": user.id, "legacy": False}
    claimed = await claim_memory(memory_id, user.id)
    if claimed is None:
        raise HTTPException(status_code=500, detail="Could not claim memory")
    try:
        db.add(audit_row(
            run_id=memory_id, user_id=user.id, action="memory.claim",
            summary=f"Memory {memory_id} claimed by {user.id}; was legacy (user_id empty).",
        ))
        await db.commit()
    except Exception as exc:  # noqa: BLE001 — the claim itself already succeeded
        logging.getLogger(__name__).warning("memory claim audit failed for %s: %s", memory_id, exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001 — best effort after a failed audit write
            pass
    return {"memory_id": memory_id, "owner_id": user.id, "legacy": True}


class MemoryForgetIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    kind: Literal["episodic", "semantic", "procedural"] | None = None
    room: str | None = Field(default=None, max_length=64)
    older_than_days: int | None = Field(default=None, ge=1)
    confirm: StrictBool = False


@router.post("/memory/forget")
async def forget_memories(payload: MemoryForgetIn, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Bulk forget by filter. Two guards against accidents: at least
    one filter must be given (no wipe-all), and ``confirm: true`` is
    required. Returns the deleted count and ids."""
    from datetime import datetime, timedelta, timezone

    if not payload.confirm:
        raise HTTPException(status_code=422, detail="Tick confirm first — forgetting many memories cannot be undone.")
    if payload.kind is None and payload.room is None and payload.older_than_days is None:
        raise HTTPException(status_code=422, detail="Choose at least one filter first (kind, room, or older than days).")
    if payload.older_than_days is not None \
            and payload.older_than_days > 36500:
        # FIX18: huge values overflowed timedelta into a bare 500.
        raise HTTPException(
            status_code=422,
            detail="older_than_days must be at most 36500")
    cutoff = None
    if payload.older_than_days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=payload.older_than_days)
    scope = await visible_memory_filters(db, user.id)
    records = await list_memories(kind=MemoryKind(payload.kind) if payload.kind else None, limit=200, **scope)
    from ..undo_journal import journal_add, memory_snapshot

    deleted: list[str] = []
    undo_ids: list[str] = []
    for r in records:
        if payload.room is not None and (r.room or "default") != payload.room:
            continue
        if cutoff is not None:
            created = r.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created >= cutoff:
                continue
        if await delete_memory(r.id):
            deleted.append(r.id)
            entry = await journal_add(
                db, user.id, action="memory_forget", surface="memory",
                label=f"Forgot memory: {r.content[:80]}",
                inverse_kind="memory_restore",
                payload={"memory": memory_snapshot(r),
                         "expected_content": None},
                actor="user")
            if entry is not None:
                undo_ids.append(entry.id)
            # P4-B2 (P2-9): drop the dead memory's entity links too;
            # commit once after the loop, not per row.
            await prune_entity_links_for_memory(db, r.id)
    if deleted:
        await db.commit()
    return {"deleted": len(deleted), "ids": deleted,
            "undo_entry_ids": undo_ids}


@router.get("/memory/stats")
async def get_memory_stats(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Totals by kind for the settings UI."""
    return await memory_stats(**await visible_memory_filters(db, user.id))


@router.delete("/memory/{memory_id}")
async def remove_memory(memory_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Forget one memory by id. Journaled (SAFE-0 Batch 2): undo
    restores the exact record, status/provenance included."""
    record = await require_visible_memory(db, user.id, memory_id)
    if not await delete_memory(memory_id):
        raise HTTPException(status_code=500, detail="Could not delete memory")
    # P4-B2 (P2-9): the memory is gone — drop its entity links too.
    await prune_entity_links_for_memory(db, memory_id)
    from ..undo_journal import journal_add, memory_snapshot

    entry = await journal_add(
        db, user.id, action="memory_delete", surface="memory",
        label=f"Forgot memory: {record.content[:80]}",
        inverse_kind="memory_restore",
        payload={"memory": memory_snapshot(record),
                 "expected_content": None},
        actor="user")
    await db.commit()
    return {"deleted": memory_id,
            "undo_entry_id": entry.id if entry is not None else None}


@router.post("/memory/consolidate")
async def run_consolidation(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Decay stale memories and prune dead ones. Safe to run on a schedule."""
    return await consolidate(db=db, **await visible_memory_filters(db, user.id))


class MemoryMoveIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    room: str = Field(min_length=1, max_length=64)
    drawer: str = Field(min_length=1, max_length=64)


@router.get("/memory/rooms")
async def get_memory_rooms(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Get the rooms/drawers hierarchy with memory counts.

    Returns: {rooms: [{name, drawers: [{name, count}], total}]}
    """
    records = await list_memories(limit=200, **await visible_memory_filters(db, user.id))
    rooms: dict[str, dict[str, int]] = {}
    for r in records:
        room = r.room or "default"
        drawer = r.drawer or "general"
        if room not in rooms:
            rooms[room] = {}
        rooms[room][drawer] = rooms[room].get(drawer, 0) + 1

    result = []
    for room_name in sorted(rooms.keys()):
        drawers = [
            {"name": d, "count": c}
            for d, c in sorted(rooms[room_name].items())
        ]
        result.append({
            "name": room_name,
            "drawers": drawers,
            "total": sum(rooms[room_name].values()),
        })
    return {"rooms": result}


@router.get("/memory/rooms/{room}/{drawer}")
async def get_drawer_memories(room: str, drawer: str, limit: int = 50,
                              db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """List memories in a specific room/drawer."""
    records = await list_memories(limit=200, **await visible_memory_filters(db, user.id))
    filtered = [r for r in records if (r.room or "default") == room and (r.drawer or "general") == drawer]
    filtered = filtered[: min(max(1, limit), 200)]
    return [MemoryOut.from_record(r) for r in filtered]


@router.put("/memory/{memory_id}/move")
async def move_memory(memory_id: str, payload: MemoryMoveIn,
                      db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Move a memory to a different room/drawer."""
    room, drawer = _validate_memory_write(
        "x", payload.room, payload.drawer, "", "")
    current = await require_visible_memory(db, user.id, memory_id)
    updated = await update_memory(memory_id, room=room, drawer=drawer)
    if not updated:
        raise HTTPException(status_code=500, detail="Could not move memory")
    from ..undo_journal import journal_add, memory_snapshot

    await journal_add(
        db, user.id, action="memory_move", surface="memory",
        label=f"Moved memory: {current.content[:80]}",
        inverse_kind="memory_restore",
        payload={"memory": memory_snapshot(current),
                 "expected_content": updated.content},
        actor="user")
    await db.commit()
    return MemoryOut.from_record(updated)


# --- P8-MEM-1 depth: summary / audit / check / review / sweep ---

async def _all_visible_records(db: AsyncSession, user_id: str) -> list[MemoryRecord]:
    scope = await visible_memory_filters(db, user_id)
    return await list_memories(limit=200, **scope)


@router.get("/memory/summary")
async def get_memory_summary(db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """Deterministic living summary: counts by scope/kind/status,
    per-project groups, recent items. No model-generated claims."""
    from sqlalchemy import select as _select

    from ..memory.depth import memory_summary
    from ..models import Project

    records = await _all_visible_records(db, user.id)
    names = dict((await db.execute(_select(Project.id, Project.name).where(
        Project.user_id == user.id))).all())
    return memory_summary(records, names)


@router.get("/memory/summary.md")
async def get_memory_summary_markdown(db: AsyncSession = Depends(get_db),
                                      user=Depends(get_current_user)):
    """The summary as a plain Markdown page (living wiki export)."""
    from fastapi.responses import PlainTextResponse
    from sqlalchemy import select as _select

    from ..memory.depth import memory_summary, summary_markdown
    from ..models import Project

    records = await _all_visible_records(db, user.id)
    names = dict((await db.execute(_select(Project.id, Project.name).where(
        Project.user_id == user.id))).all())
    return PlainTextResponse(
        summary_markdown(memory_summary(records, names)),
        media_type="text/markdown",
        headers={"Content-Disposition":
                 "attachment; filename=sangam-memory-summary.md",
                 "Cache-Control": "private, no-store"})


@router.get("/memory/audit")
async def get_memory_audit(db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Read-only organisation audit (stated formula, per-signal ratios)."""
    from ..memory.depth import memory_audit

    return memory_audit(await _all_visible_records(db, user.id))


class MemoryCheckIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=2000)


@router.post("/memory/check")
async def check_memory_candidate(payload: MemoryCheckIn,
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    """Would this memory conflict with what is already remembered?
    Deterministic negation/number check; abstains when unclear."""
    from ..memory.depth import contradiction_check

    if not payload.content.strip():
        # P51B22-B: a blank candidate got a "no-clear-conflict"
        # verdict, as if it had been checked. Name the blank.
        raise HTTPException(
            status_code=422,
            detail="Write the memory text first, then check it.")
    records = await _all_visible_records(db, user.id)
    return contradiction_check(payload.content, records)


class MemoryReviewIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]


@router.post("/memory/{memory_id}/review")
async def review_memory(memory_id: str, payload: MemoryReviewIn,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """Approve a quarantined (pending) memory into use, or reject it.
    Rejected memories are kept out of recall and listed as rejected —
    delete remains the way to erase."""
    await require_visible_memory(db, user.id, memory_id)
    updated = await update_memory(
        memory_id,
        status="active" if payload.decision == "approve" else "rejected")
    if not updated:
        raise HTTPException(status_code=500, detail="Could not review memory")
    return MemoryOut.from_record(updated)


class MemorySweepIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    dry_run: StrictBool = True  # FIX49-B
    limit: int = Field(default=200, ge=1, le=1000)
    scope: Literal["personal", "project"] = "personal"
    project_id: str = Field(default="", max_length=32)


@router.post("/memory/sweep")
async def sweep_past_chats(payload: MemorySweepIn,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Verbatim sweep over your own past chats (reference chat history).

    Scans your user messages in chats visible to you (project chats
    only when sweeping into that project, general chats otherwise),
    keeps sentences the extractor scores as durable, and stores the
    sentence itself with its source message id. Idempotent: a
    sentence already swept from the same message is skipped, so
    re-running resumes instead of duplicating. Dry-run by default.
    """
    from sqlalchemy import select as _select

    from ..memory.scoring import score_importance, split_sentences
    from ..models import Chat, Message, Project

    if payload.scope == "project":
        owned = await db.scalar(_select(Project.id).where(
            Project.id == payload.project_id, Project.user_id == user.id))
        if not owned:
            raise HTTPException(status_code=404, detail="Project not found")
    stmt = (_select(Message.id, Message.chat_id, Message.content)
            .join(Chat, Chat.id == Message.chat_id)
            .where(Chat.visible_to(user.id), Message.role == "user",
                   Chat.use_saved_memory.is_(True))
            .order_by(Message.created_at.desc())
            .limit(payload.limit))
    if payload.scope == "project":
        stmt = stmt.where(Chat.project_id == payload.project_id)
    else:
        stmt = stmt.where(Chat.project_id.is_(None))
    rows = (await db.execute(stmt)).all()
    existing = await _all_visible_records(db, user.id)
    seen = {(r.source_message_id, r.content.strip().lower())
            for r in existing if r.source_message_id}
    candidates: list[dict] = []
    for message_id, chat_id, content in rows:
        for sentence in split_sentences(content or ""):
            importance, kind = score_importance(sentence)
            if importance < 0.55:
                continue
            if (message_id, sentence.strip().lower()) in seen:
                continue
            seen.add((message_id, sentence.strip().lower()))
            candidates.append({
                "content": sentence, "kind": str(kind),
                "importance": importance, "chat_id": chat_id,
                "source_message_id": message_id,
            })
            if len(candidates) >= 100:
                break
        if len(candidates) >= 100:
            break
    if payload.dry_run:
        return {"dry_run": True, "scanned_messages": len(rows),
                "candidates": len(candidates),
                "preview": [c["content"] for c in candidates[:10]]}
    saved = 0
    for cand in candidates:
        record = await save_memory(
            cand["content"], kind=MemoryKind(cand["kind"]),
            chat_id=cand["chat_id"], user_id=user.id,
            importance=cand["importance"], scope=payload.scope,
            project_id=payload.project_id,
            source_quote=cand["content"],
            source_message_id=cand["source_message_id"],
            origin="sweep", confidence=cand["importance"],
            # Swept memories are auto-extracted: review first.
            status="pending",
            defense_scan=True)
        if record is not None:
            saved += 1
    return {"dry_run": False, "scanned_messages": len(rows),
            "candidates": len(candidates), "saved": saved}
