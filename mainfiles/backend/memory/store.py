"""
memory/store.py — ChromaDB-backed memory persistence.

Same collection as the legacy module ("conversation_memories") so existing
memories keep working; new metadata fields default gracefully on read.
Interactive reads log failures and fall back to empty results. Export can
request an explicit failure rather than download an empty backup.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

from ..rag import _get_client  # reuse the persistent client singleton
from .models import MemoryKind, MemoryRecord, clean_scope, clean_status

logger = logging.getLogger(__name__)

COLLECTION_NAME = "conversation_memories"
EXPORT_BATCH_SIZE = 200

# D-STAB4-4: minimum interval between access-stat writes for one
# record. Recall is a read path, but `access_count` / `last_accessed`
# are ranking inputs (scoring.access_boost / recency_factor), not just
# telemetry, so touches are throttled, not removed: the first recall
# of a record always touches (preserving the `should_prune`
# "never recalled" guard), later touches happen at most once an hour.
# `access_count` / `last_accessed` are therefore hour-granular, not
# per-turn exact. Judged from the record's own fetched metadata, so
# the throttle costs no extra Chroma read.
TOUCH_MIN_INTERVAL_SECONDS = 3600

# OPT-4 (D-OPT4-4): deferred batched touches. Recall is a read path
# and no longer awaits a Chroma write per recalled record; due
# touches are staged here (id -> metadata to write) and flushed in
# ONE batched `collection.update` TOUCH_FLUSH_DELAY_SECONDS after
# the turn, off the `memory_recall_ms` stage and past TTFT. The
# access signal itself is preserved (see `queue_touch`): removing
# touches was rejected — `access_count` / `last_accessed` feed
# `scoring.access_boost` and the `should_prune` "never recalled"
# guard, so deleting them would silently make old low-importance
# memories prunable. A flush is best-effort: a process exit inside
# the delay loses that hour's touches (hour-granular signal, lossy
# by design already).
TOUCH_FLUSH_DELAY_SECONDS = 5.0
_PENDING_TOUCHES_MAX = 4096
_pending_touches: dict[str, dict[str, Any]] = {}
_flush_task: asyncio.Task | None = None

_collection: Any = None
# WB-STARTUP: background warm-up vs first chat race guard.
_collection_lock = threading.Lock()

# P4-G3 (D-P4-G3-2): monotonic mutation counter for the recall
# keyword-pool record cache (retrieval.py). Every write path in this
# module bumps it after the Chroma write lands; the cache clears
# whenever the version it was filled under no longer matches, so a
# saved/deleted/claimed/updated/touched memory is never served stale.
# All collection writes live in this module (grep-verified); readers
# elsewhere go through these functions.
_mutation_version = 0


def mutation_version() -> int:
    """Current memory-store mutation version (cache invalidation)."""
    return _mutation_version


def _bump_mutation_version() -> None:
    global _mutation_version  # noqa: PLW0603 — module singleton (cf. _collection)
    _mutation_version += 1


def _get_collection() -> Any:
    global _collection
    if _collection is not None:
        return _collection
    with _collection_lock:
        if _collection is not None:
            return _collection
        return _create_collection()


def _create_collection() -> Any:
    global _collection
    if _collection is None:
        # OPT-3 (D-OPT3-1): lazy import — chromadb costs ~0.4–0.5 s of
        # startup and is only needed on first memory use (the client
        # itself is created lazily by rag._get_client).
        # Deliberately function-level (same tolerance as OPT-1/OPT-2
        # lazy imports).
        import chromadb  # noqa: PLC0415

        client = _get_client()
        try:
            _collection = client.get_collection(COLLECTION_NAME)
        except (ValueError, chromadb.errors.NotFoundError):
            _collection = client.create_collection(COLLECTION_NAME)
    return _collection


def reset_memory_for_testing() -> None:
    """Drop the cached collection handle (tests point CHROMA_DB_PATH at tmp)."""
    global _collection, _flush_task  # noqa: PLW0603 — module singleton (cf. _collection)
    _collection = None
    # A pending deferred flush belongs to the old collection: drop
    # its staged touches and cancel the task so it cannot write
    # into whatever collection the next test builds.
    _pending_touches.clear()
    _bump_mutation_version()
    if _flush_task is not None and not _flush_task.done():
        # The task's loop may already be closed: then the task can
        # never run, so there is nothing to cancel.
        with contextlib.suppress(RuntimeError):
            _flush_task.cancel()
    _flush_task = None


async def save_memory(
    content: str,
    kind: MemoryKind | str = MemoryKind.EPISODIC,
    chat_id: str = "",
    user_id: str = "",
    importance: float | None = None,
    room: str = "default",
    drawer: str = "general",
    linked_memory_ids: list[str] | None = None,
    defense_scan: bool = False,
    created_at: datetime | None = None,
    last_accessed: datetime | None = None,
    access_count: int | None = None,
    scope: str = "personal",
    project_id: str = "",
    status: str = "active",
    source_quote: str = "",
    source_message_id: str = "",
    origin: str = "manual",
    confidence: float = 0.0,
    valid_from: str = "",
    valid_until: str = "",
    record_id: str | None = None,
) -> MemoryRecord | None:
    """Persist one memory record. Returns the record, or None on failure.

    ``defense_scan`` (P3-2, opt-in so existing callers are
    untouched): run the Memory Defense scan first — a ``block``
    finding refuses the write (None), a ``redact`` finding stores
    the redacted text. The canonical retain path
    (``log.append_memory``) always scans; this flag is for callers
    that want the same guard on the raw primitive.

    ``created_at`` / ``last_accessed`` / ``access_count`` (P4-E2,
    D-P4-E2-3): explicit history for bench/test seeding only — a
    recall fixture's memories carry distinct timestamps, and the
    live bench must seed them faithfully or the temporal / recency
    / access signals the shipped scorer relies on flatten to
    nothing. Production callers leave them unset (now / now / 0).

    ``record_id`` (P15-AUTO-AGENT): a caller with a stable intent
    key (an automation step retrying/resuming) passes the same id on
    every attempt; an existing record with that id is returned
    instead of saving a duplicate. Another owner's record under that
    id is never returned or overwritten.
    """
    try:
        content = (content or "").strip()
        if not content:
            return None
        if defense_scan:
            from .defense import scan_text

            scan = scan_text(content)
            if scan["action"] == "block":
                logger.warning("save_memory refused by defense scan")
                return None
            content = scan["redacted_text"]
        if isinstance(kind, str):
            kind = MemoryKind(kind)
        if record_id:
            existing = await get_memory(record_id)
            if existing is not None:
                return existing if existing.user_id == user_id else None
        record = MemoryRecord(
            id=record_id or uuid.uuid4().hex[:12],
            content=content[:2000],
            kind=kind,
            chat_id=chat_id,
            user_id=user_id,
            importance=importance if importance is not None else 0.4,
            created_at=created_at if created_at is not None else datetime.now(UTC),
            last_accessed=(
                last_accessed if last_accessed is not None else datetime.now(UTC)
            ),
            access_count=access_count if access_count is not None else 0,
            room=room,
            drawer=drawer,
            linked_memory_ids=list(linked_memory_ids or []),
            scope=clean_scope(scope),
            project_id=project_id if clean_scope(scope) == "project" else "",
            status=clean_status(status),
            source_quote=(source_quote or "")[:500],
            source_message_id=source_message_id,
            origin=origin,
            confidence=confidence,
            valid_from=valid_from,
            valid_until=valid_until,
        )
        col = _get_collection()
        # OPT-4 (D-OPT4-1): precomputed embedding — the collection's
        # default EF would rebuild the ONNX session per add. Falls
        # back to a plain add (collection's own EF embeds) when the
        # tuned embedding fails.
        from backend.embeddings import add_embedded  # noqa: PLC0415 — lazy (OPT-3): embeddings imports chromadb

        add_embedded(
            col,
            ids=[record.id],
            documents=[record.content],
            metadatas=[record.to_metadata()],
        )
        _bump_mutation_version()
        return record
    except Exception as exc:  # noqa: BLE001 — memory must never break chat
        # A same-intent race: the winning attempt's record is the
        # result, not a failure.
        if record_id:
            existing = await get_memory(record_id)
            if existing is not None and existing.user_id == user_id:
                return existing
        logger.warning("save_memory failed: %s", exc)
        return None


async def get_memory(memory_id: str) -> MemoryRecord | None:
    try:
        col = _get_collection()
        result = col.get(ids=[memory_id], include=["documents", "metadatas"])
        ids = result.get("ids") or []
        if not ids:
            return None
        docs = result.get("documents") or [""]
        metas = result.get("metadatas") or [{}]
        return MemoryRecord.from_chroma(ids[0], docs[0], metas[0])
    except Exception as exc:  # noqa: BLE001
        logger.warning("get_memory failed: %s", exc)
        return None


async def delete_memory(memory_id: str) -> bool:
    try:
        _get_collection().delete(ids=[memory_id])
        _bump_mutation_version()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("delete_memory failed: %s", exc)
        return False


def memory_scope_filters(
    user_id: str, *, include_installation: bool = False, exclude_chat_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    filters = []
    if user_id:
        owners = {"$in": [user_id, ""]} if include_installation else user_id
        filters.append({"user_id": owners})
    if exclude_chat_ids:
        filters.append({"chat_id": {"$nin": sorted(exclude_chat_ids)}})
    return filters


def _memory_where(kind: MemoryKind | str | None, user_id: str, include_installation: bool,
                  exclude_chat_ids: set[str] | None) -> dict | None:
    filters = memory_scope_filters(user_id, include_installation=include_installation, exclude_chat_ids=exclude_chat_ids)
    if kind is not None:
        filters.append({"kind": MemoryKind(kind).value})
    return {"$and": filters} if len(filters) > 1 else filters[0] if filters else None


def _memory_records(result: dict) -> list[MemoryRecord]:
    ids = result["ids"]
    docs = result.get("documents") or []
    metas = result.get("metadatas") or []
    return [MemoryRecord.from_chroma(i, d, m) for i, d, m in zip(ids, docs, metas, strict=True)]


def memory_export_pages(
    kind: MemoryKind | None, *, user_id: str,
    include_installation: bool = False, exclude_chat_ids: set[str] | None = None,
) -> Iterator[list[MemoryRecord]]:
    """Capture visible IDs and read their contents in batches as the download advances."""
    if not user_id:
        raise ValueError("An account is required")
    collection = _get_collection()
    where = _memory_where(kind, user_id, include_installation, exclude_chat_ids)
    ids = collection.get(where=where, include=[])["ids"]
    owners = {user_id, ""} if include_installation else {user_id}
    excluded = exclude_chat_ids or set()

    def pages():
        for start in range(0, len(ids), EXPORT_BATCH_SIZE):
            records = _memory_records(collection.get(
                ids=ids[start:start + EXPORT_BATCH_SIZE],
                include=["documents", "metadatas"],
            ))
            # Read by ID to avoid rescanning the metadata index for every page.
            # Recheck the fetched metadata in case an entry changed after selection.
            yield [
                record for record in records
                if record.user_id in owners and record.chat_id not in excluded
                and (kind is None or record.kind == kind)
            ]

    return pages()


async def list_memories(
    kind: MemoryKind | str | None = None,
    user_id: str = "",
    limit: int = 50,
    *,
    text_query: str = "",
    include_installation: bool = False,
    exclude_chat_ids: set[str] | None = None,
    strict: bool = False,
    scope: str | None = None,
    project_id: str | None = None,
    status: str | None = None,
) -> list[MemoryRecord]:
    """List scoped records, surfacing store errors when strict reads are requested."""
    try:
        col = _get_collection()
        where = _memory_where(kind, user_id, include_installation, exclude_chat_ids)
        # RJ-F: the shared search rule (split_search) — every word
        # must match, a quoted search is one phrase. The whole typed
        # string used to be one regex substring, so memories disagreed
        # with chats/documents on the same knowledge-search query.
        # Chroma's regex has no lookahead, so narrow on the longest
        # word in the store and require the rest in Python; a wider
        # pool keeps the post-filter from starving the page.
        from ..search_depth import split_search

        terms = split_search(text_query) if text_query else []
        document = ({"where_document": {"$regex": "(?i)" + re.escape(
            max(terms, key=len))}} if terms else {})
        # RK-A: the pool was silently capped at 200 whatever the
        # caller asked for (knowledge search asks 500 when a
        # graph link filter follows), and the post-filters below
        # (extra search words, scope/project/status) shrank that
        # capped pool further — matches past the first 200 simply
        # never appeared. Page through the store in batches until
        # the asked-for count is really filled or the pool runs
        # out, with a generous scan bound so a starving filter
        # cannot walk a huge store forever.
        want = min(max(1, limit), 1000)
        batch_size = 200
        scan_cap = 5000
        records: list[MemoryRecord] = []
        offset = 0
        scanned = 0
        lowered = [t.casefold() for t in terms]
        while len(records) < want and scanned < scan_cap:
            kwargs: dict = {
                "where": where,
                "limit": batch_size,
                "include": ["documents", "metadatas"],
                **document,
            }
            if offset:
                kwargs["offset"] = offset
            result = col.get(**kwargs)
            ids = result.get("ids") or []
            if not ids:
                break
            scanned += len(ids)
            offset += len(ids)
            batch = _memory_records(result)
            if len(terms) > 1:
                batch = [r for r in batch
                         if all(t in r.content.casefold()
                                for t in lowered)]
            # P8-MEM-1: scope/status are post-filters — legacy rows
            # have no such metadata, so a Chroma `where` would
            # drop them.
            if scope is not None:
                batch = [r for r in batch
                         if r.scope == clean_scope(scope)]
            if project_id is not None:
                batch = [r for r in batch
                         if r.project_id == project_id]
            if status is not None:
                batch = [r for r in batch
                         if r.status == clean_status(status)]
            records.extend(batch)
            if len(ids) < batch_size:
                break
        records.sort(key=lambda r: r.last_accessed, reverse=True)
        return records[:want]
    except Exception as exc:  # noqa: BLE001
        logger.warning("list_memories failed: %s", exc)
        if strict:
            raise
        return []


async def list_memories_page(
    kind: MemoryKind | str | None = None,
    user_id: str = "",
    *,
    limit: int = 30,
    offset: int = 0,
    include_installation: bool = False,
    exclude_chat_ids: set[str] | None = None,
    scope: str | None = None,
    project_id: str | None = None,
    status: str | None = None,
) -> tuple[list[MemoryRecord], int]:
    """One honest page of memories plus the exact total (P16-LEFTOVERS).

    ``list_memories`` fetches the first ``limit`` rows Chroma returns
    and only then post-filters scope/status and sorts — fine for a
    recent-30 glance, wrong for paging (page 2 was unreachable and a
    filtered page could shrink). This scans matching metadata in
    batches (documents stay in the store until the page is known),
    post-filters, sorts newest-accessed first with an id tiebreak so
    pages never repeat or skip, then fetches only the page's
    documents. Returns ``([], 0)`` on store failure, like the list.
    """
    try:
        col = _get_collection()
        where = _memory_where(kind, user_id, include_installation,
                              exclude_chat_ids)
        metas: list[tuple[str, dict]] = []
        batch = 500
        start = 0
        while True:
            result = col.get(where=where, limit=batch, offset=start,
                             include=["metadatas"])
            ids = result.get("ids") or []
            if not ids:
                break
            metas.extend(zip(ids, result.get("metadatas") or [],
                             strict=True))
            if len(ids) < batch:
                break
            start += batch
        # Metadata-only records carry every post-filter/sort field;
        # content is filled in for the page below.
        records = [MemoryRecord.from_chroma(mid, "", meta)
                   for mid, meta in metas]
        if scope is not None:
            records = [r for r in records if r.scope == clean_scope(scope)]
        if project_id is not None:
            records = [r for r in records if r.project_id == project_id]
        if status is not None:
            records = [r for r in records
                       if r.status == clean_status(status)]
        records.sort(key=lambda r: (r.last_accessed, r.id), reverse=True)
        total = len(records)
        page = records[offset:offset + limit]
        if page:
            docs = col.get(ids=[r.id for r in page],
                           include=["documents", "metadatas"])
            by_id = {r.id: r for r in _memory_records(docs)}
            # A record deleted mid-scan simply drops from the page.
            page = [by_id[r.id] for r in page if r.id in by_id]
        return page, total
    except Exception as exc:  # noqa: BLE001
        logger.warning("list_memories_page failed: %s", exc)
        return [], 0


async def claim_memory(memory_id: str, user_id: str) -> MemoryRecord | None:
    """Claim a legacy (``user_id == ""``) memory for ``user_id``.

    Exports-owner-fields batch (SG-0094/SG-0147): the missing memory
    claim endpoint, following the file-claim precedent. Returns the
    updated record, or None when the memory does not exist, is already
    owned by someone else (callers map that to 403), or the update
    fails. Only the ``user_id`` metadata changes; content, kind,
    room/drawer, chat link and access stats are untouched. A memory
    already owned by ``user_id`` is returned unchanged (no-op).
    """
    try:
        record = await get_memory(memory_id)
        if record is None or (record.user_id not in ("", user_id)):
            return None
        if record.user_id == user_id:
            return record
        record.user_id = user_id
        _get_collection().update(ids=[record.id], metadatas=[record.to_metadata()])
        _bump_mutation_version()
        return record
    except Exception as exc:  # noqa: BLE001
        logger.warning("claim_memory failed: %s", exc)
        return None


def _touch_due(record: MemoryRecord) -> bool:
    """Pure throttle check, factored out of `touch_memory` (D-STAB4-4
    rule, unchanged): a record is due on its first recall
    (``access_count == 0``) or when its ``last_accessed`` is older
    than ``TOUCH_MIN_INTERVAL_SECONDS``. A missing, naive, or
    unparsable ``last_accessed`` is treated as stale (due) — never a
    reason to skip the write."""
    last = record.last_accessed
    if record.access_count > 0 and last is not None:
        try:
            if last.tzinfo is None:
                last = last.replace(tzinfo=UTC)
            return (datetime.now(UTC) - last).total_seconds() >= TOUCH_MIN_INTERVAL_SECONDS
        except Exception:  # noqa: BLE001 — treat as stale, touch below
            return True
    return True


async def touch_memory(record: MemoryRecord) -> None:
    """Bump access stats after a successful recall (best-effort).

    D-STAB4-4: throttled, not per-turn. A recall used to issue one
    Chroma ``update`` per recalled record per turn; now a record is
    touched only on its first recall (``access_count == 0``) or when
    its ``last_accessed`` is older than ``TOUCH_MIN_INTERVAL_SECONDS``.
    The steady-state per-turn cost is zero writes, while the recency /
    access feedback loop that ranking depends on keeps working at
    hour granularity. A missing ``last_accessed`` is treated as stale
    (touch), and a naive one is read as UTC — neither ever silently
    skips the write.

    OPT-4 (D-OPT4-4): this is still the IMMEDIATE-write API for
    direct callers. The recall read path no longer calls it — see
    `queue_touch`, which stages the same write for a deferred
    batched flush instead.
    """
    try:
        if not _touch_due(record):
            return
        record.access_count += 1
        record.last_accessed = datetime.now(UTC)
        _get_collection().update(ids=[record.id], metadatas=[record.to_metadata()])
        _bump_mutation_version()
    except Exception as exc:  # noqa: BLE001
        logger.debug("touch_memory failed: %s", exc)


def queue_touch(record: MemoryRecord) -> None:
    """Stage a due touch for the deferred batched flush (D-OPT4-4).

    The recall read path calls this instead of awaiting
    `touch_memory`: the record's in-memory stats are bumped now
    (same observable state as the old synchronous touch) and the
    write is staged; one batched `collection.update` flushes all
    staged touches 5 s later (see `_delayed_flush`). Records not due
    under the batch-4 throttle are ignored. Never raises.
    """
    try:
        if not _touch_due(record):
            return
        record.access_count += 1
        record.last_accessed = datetime.now(UTC)
        _pending_touches.pop(record.id, None)
        _pending_touches[record.id] = record.to_metadata()
        # FIX17-SPEED: bounded — touches staged with no running
        # loop (or a recall burst inside the flush window) grew
        # without limit. Eviction drops only the deferred stat
        # write for the oldest record; the next recall re-queues
        # it (the flush-failure recovery shape).
        while len(_pending_touches) > _PENDING_TOUCHES_MAX:
            _pending_touches.pop(next(iter(_pending_touches)))
        _ensure_flush_scheduled()
    except Exception as exc:  # noqa: BLE001
        logger.debug("queue_touch failed: %s", exc)


def _ensure_flush_scheduled() -> None:
    """Schedule the deferred flush task once (no-op if one is pending)."""
    global _flush_task  # noqa: PLW0603 — module singleton (cf. _collection)
    if _flush_task is not None and not _flush_task.done():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # No running loop (non-async caller): the staged touches
        # wait for the next flush — `flush_pending_touches` drains
        # them explicitly, and the next queued touch (with a loop)
        # schedules the task.
        return
    _flush_task = loop.create_task(_delayed_flush())


async def _delayed_flush() -> None:
    """Sleep past the turn, then flush the staged touches in one write."""
    try:
        await asyncio.sleep(TOUCH_FLUSH_DELAY_SECONDS)
        await flush_pending_touches()
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 — best-effort signal
        logger.debug("deferred touch flush failed: %s", exc)


async def flush_pending_touches() -> int:
    """Write all staged touches in ONE Chroma `update`.

    Returns how many records were written (0 when nothing was
    staged or the write failed). A failed write drops the staged
    entries without re-staging — the stored records are untouched,
    so the next recall re-queues them (same recovery as the old
    immediate touch's swallowed failure). Awaitable for tests and
    probes that need the write to have landed.
    """
    if not _pending_touches:
        return 0
    pending = dict(_pending_touches)
    _pending_touches.clear()
    try:
        _get_collection().update(
            ids=list(pending), metadatas=list(pending.values()))
        _bump_mutation_version()
        return len(pending)
    except Exception as exc:  # noqa: BLE001 — best-effort signal
        logger.debug("flush_pending_touches failed: %s", exc)
        return 0


async def update_memory(
    memory_id: str,
    content: str | None = None,
    importance: float | None = None,
    room: str | None = None,
    drawer: str | None = None,
    scope: str | None = None,
    project_id: str | None = None,
    kind: str | None = None,
    chat_id: str | None = None,
    status: str | None = None,
    valid_from: str | None = None,
    valid_until: str | None = None,
    origin: str | None = None,
    source_quote: str | None = None,
    source_message_id: str | None = None,
    confidence: float | None = None,
) -> MemoryRecord | None:
    """Batch 4: PATCH-style update of a Chroma record.

    Absent fields keep their old values. Returns the updated record,
    or None when the memory does not exist or the update fails.
    (ChromaDB update replaces the document + metadata wholesale, so
    the old record's untouched metadata is carried over explicitly.)

    SAFE-0 Batch 2 provenance refresh: a content edit must not keep
    the old source quote/message as if the new text came from there.
    When content changes and the caller supplies no fresh provenance,
    the stale quote/message link is cleared; callers that know the
    new provenance (owner edit, confirmed correction, undo restore)
    pass it explicitly.
    """
    try:
        record = await get_memory(memory_id)
        if record is None:
            return None
        original = record.content
        if content is not None:
            record.content = content.strip() or record.content
        if importance is not None:
            record.importance = max(0.0, min(1.0, importance))
        if room is not None:
            record.room = room
        if drawer is not None:
            record.drawer = drawer
        if scope is not None:
            record.scope = clean_scope(scope)
            if record.scope != "project":
                record.project_id = ""
        if project_id is not None and record.scope == "project":
            record.project_id = project_id
        if kind is not None:
            # P14-CAPABILITY: kind is editable. Unknown kinds keep the
            # old kind here; the route 422s them before this is called.
            try:
                record.kind = MemoryKind(kind)
            except ValueError:
                pass
        if chat_id is not None:
            record.chat_id = chat_id
        if status is not None:
            record.status = clean_status(status)
        if valid_from is not None:
            record.valid_from = valid_from
        if valid_until is not None:
            record.valid_until = valid_until
        if origin is not None:
            record.origin = origin
        if source_quote is not None:
            record.source_quote = source_quote[:500]
        elif record.content != original:
            record.source_quote = ""
        if source_message_id is not None:
            record.source_message_id = source_message_id
        elif record.content != original:
            record.source_message_id = ""
        if confidence is not None:
            record.confidence = max(0.0, min(1.0, confidence))
        content_update = {"documents": [record.content]} if record.content != original else {}
        _get_collection().update(
            ids=[record.id],
            metadatas=[record.to_metadata()],
            **content_update,
        )
        _bump_mutation_version()
        return record
    except Exception as exc:  # noqa: BLE001
        logger.warning("update_memory failed: %s", exc)
        return None


async def update_importance(memory_id: str, importance: float) -> bool:
    try:
        record = await get_memory(memory_id)
        if record is None:
            return False
        record.importance = max(0.0, min(1.0, importance))
        _get_collection().update(ids=[record.id], metadatas=[record.to_metadata()])
        _bump_mutation_version()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("update_importance failed: %s", exc)
        return False


async def memory_stats(
    user_id: str = "", *, include_installation: bool = False, exclude_chat_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Counts by kind + totals for the settings UI."""
    try:
        col = _get_collection()
        filters = memory_scope_filters(user_id, include_installation=include_installation, exclude_chat_ids=exclude_chat_ids)
        by_kind: dict[str, int] = {}
        for kind in MemoryKind:
            # Collection.count() takes no `where` — count via get().
            by_kind_filter = {"kind": kind.value}
            where = {"$and": [*filters, by_kind_filter]} if filters else by_kind_filter
            got = col.get(where=where, include=[])
            by_kind[kind.value] = len(got.get("ids") or [])
        total = sum(by_kind.values()) if filters else col.count()
        by_scope: dict[str, int] = {}
        by_status: dict[str, int] = {}
        try:
            where_all = {"$and": filters} if len(filters) > 1 else filters[0] if filters else None
            metas = col.get(where=where_all, include=["metadatas"]).get("metadatas") or []
            for meta in metas:
                meta = meta or {}
                sc = clean_scope(meta.get("scope", "personal"))
                st = clean_status(meta.get("status", "active"))
                by_scope[sc] = by_scope.get(sc, 0) + 1
                by_status[st] = by_status.get(st, 0) + 1
        except Exception:  # noqa: BLE001 — stats extras are best-effort
            pass
        return {"total": total, "by_kind": by_kind,
                "by_scope": by_scope, "by_status": by_status}
    except Exception as exc:  # noqa: BLE001
        logger.warning("memory_stats failed: %s", exc)
        return {"total": 0, "by_kind": {k.value: 0 for k in MemoryKind}}


# --- Legacy compatibility (summarizer.py) ------------------------------------

async def store_memory(chat_id: str, summary: str, key_topics: list[str], user_id: str = "") -> bool:
    """Refresh an account's summary memory for a chat."""
    try:
        summary = (summary or "").strip()
        if not summary:
            return False
        memory_id = sha256(f"sangam:summary:{user_id}:{chat_id}".encode()).hexdigest()[:12] if user_id else chat_id
        record = MemoryRecord(
            id=memory_id,
            content=summary[:2000],
            kind=MemoryKind.EPISODIC,
            chat_id=chat_id,
            user_id=user_id,
            importance=0.5,
        )
        meta = record.to_metadata()
        meta["topics"] = ",".join(key_topics)[:500]
        col = _get_collection()
        col.upsert(documents=[record.content], ids=[record.id], metadatas=[meta])
        _bump_mutation_version()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("store_memory failed: %s", exc)
        return False
