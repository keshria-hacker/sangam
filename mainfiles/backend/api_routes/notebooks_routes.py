"""
api_routes/notebooks_routes.py — Batch 4: Research Notebooks
(notebook-style grouping, Sangam-native).

Tables live in backend/models.py (SG-0131; moved there by P4-B1 —
a route module must not define tables). This module imports them.

  POST   /notebooks
  GET    /notebooks
  GET    /notebooks/{id}
  PUT    /notebooks/{id}
  DELETE /notebooks/{id}
  POST   /notebooks/{id}/sources
  GET    /notebooks/{id}/sources
  PUT    /notebooks/{id}/sources/{source_id}/context
  GET    /notebooks/{id}/retrieve?q=
  POST   /notebooks/{id}/notes
  GET    /notebooks/{id}/notes
  GET    /notebooks/{id}/notes/{note_id}          (includes outgoing [[links]])
  POST   /notebooks/{id}/notes/from-chat
  GET    /notebooks/{id}/notes/{note_id}/backlinks
  POST   /notebooks/{id}/transforms               (stores transform AND a note)
  GET    /notebooks/{id}/transforms

Honest limits:
- Retrieve honours context modes: excluded sources are skipped, summary
  sources use stored summary_text or an extractive first-500-chars
  fallback (labelled as such), full sources use full stored text.
- File sources in retrieve use RAG chunks for the query when indexed,
  falling back to the file's stored extracted text; a source with no
  retrievable text is listed by ref with a note — never invented text.
- URL sources are ingested on add (SSRF-guarded, best-effort): the
  fetched text is stored as a document and joined to the source row
  via ``file_id``, so retrieve returns the page's own text. A failed
  fetch never blocks creating the source — the row records
  ``ingest_status="failed"`` and retrieve lists the note instead.
  Excluded sources skip the fetch entirely (nothing to retrieve).
  Re-adding the same normalized URL to a notebook returns the
  existing source row; re-ingesting across notebooks reuses the
  stored document instead of fetching again.
- Context assembly is token-budgeted (default 8000 tokens, ~chars/4
  estimate): texts truncate with an explicit notice, and sources past
  the budget are listed as omitted — never silently dropped.
- Transforms need a configured model (503 otherwise, never fake text).
"""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import case, delete as sa_delete, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..hybrid_retrieval import tokenize
from ..ingest_url import fetch_page_text, normalize_url
from ..memory import extract_llm
from ..models import (
    Chat,
    Message,
    Notebook,
    NotebookInsight,
    NotebookNote,
    NotebookSavedTransform,
    NotebookSource,
    NotebookTransform,
    ProjectNote,
    ProjectWebpage,
    UploadedFile,
)
from ..notebook_sources import notebook_chat_file_filter  # noqa: F401 — re-export (Q3-PERF)
from ..note_graph import (
    STRUCTURAL_MAX_TOKENS,
    NoteLinkIndex,
    check_touch_budget,
    count_content_blocks,
    count_title_links,
    expand_retrieval,
    extract_section,
    find_unrewritten_references,
    index_note_rows,
    lower_title_index,
    rename_note_propagate,
    structural_expand_labelled,
)
from ..rag_visibility import rag_visible_to
from backend.single_call_once import (
    CrossLoopLock,
    KeyedIn,
    PreEffectRefusal,
    model_is_local_or_free,
    run_create_once,
)
from .common import router, text_matches_any, visible_chat_scope

__all__ = [
    "create_notebook", "list_notebooks", "get_notebook", "update_notebook",
    "delete_notebook", "add_notebook_source", "list_notebook_sources",
    "set_source_context", "retrieve_notebook", "create_notebook_note",
    "list_notebook_notes", "get_notebook_note", "note_from_chat",
    "delete_notebook_note", "delete_notebook_source",
    "run_notebook_transform", "list_notebook_transforms", "get_note_backlinks",
    "create_saved_transform", "list_saved_transforms",
    "list_notebook_insights", "save_insight_as_note",
    "update_notebook_note", "extract_note_section", "expand_note_graph",
    # P3-28 (#31 open-notebook, ADAPT): chat source picker filter,
    # built-in transform library + one-click saved-transform run.
    "notebook_chat_file_filter", "BUILTIN_TRANSFORMS",
    "list_transform_library", "seed_transform_library",
    "run_saved_transform",
    # P7-11: attach-note picker + AI rewrite.
    "list_all_notes", "rewrite_notebook_note",
]


# P45-AUTO-AGENT: serialise the check-then-write notebook
# mutations different intents can still race (URL-source dedupe,
# transform-library seed by name, extract-section splitting the
# same section twice). In-process, like the P44 agent lock
# (single-process desktop shape); same-intent twins are claimed
# durably by run_create_once before produce. The note-index
# rebuild gets its own lock: concurrent note creates used to
# interleave delete+insert rebuilds and duplicate/lose index
# rows. Lock order is always mutation -> index, never reverse.
_NOTEBOOK_MUTATION_LOCK = CrossLoopLock()
_NOTE_INDEX_LOCK = CrossLoopLock()


async def _rebuild_note_index(db: AsyncSession, notebook_id: str) -> None:
    async with _NOTE_INDEX_LOCK:
        await _rebuild_note_index_locked(db, notebook_id)


async def _rebuild_note_index_locked(db: AsyncSession, notebook_id: str) -> None:
    """Rebuild the notebook's link index from current note contents.

    Whole-notebook rebuild (not per-note): a new note titled X also
    resolves previously-dangling [[X]] links in older notes, so the
    index must be recomputed for every note, not just the edited one.
    Best-effort: index failure never blocks the note write itself.
    """
    try:
        # FIX33-D: titles for every note (light), content only
        # for notes that can contain a link ([[wiki]] or
        # [text](target) — the parser's two shapes), and the
        # parse/resolve pass off the event loop with the
        # case-insensitive title index built once. The old shape
        # hauled every note whole and regex-parsed all of it on
        # the loop on every note write.
        title_rows = (await db.execute(
            select(NotebookNote.id, NotebookNote.title).where(
                NotebookNote.notebook_id == notebook_id)
        )).all()
        notes_by_title = {title: nid for nid, title in title_rows}
        content_rows = (await db.execute(
            select(NotebookNote.id, NotebookNote.content).where(
                NotebookNote.notebook_id == notebook_id,
                or_(NotebookNote.content.contains("[[", autoescape=True),
                    NotebookNote.content.contains("](", autoescape=True)))
        )).all()

        def _link_rows() -> list[dict]:
            lower_index = lower_title_index(notes_by_title)
            out: list[dict] = []
            for nid, content in content_rows:
                out.extend(index_note_rows(
                    {"id": nid, "notebook_id": notebook_id,
                     "content": content or ""},
                    notes_by_title, lower_index))
            return out

        link_rows = await asyncio.to_thread(_link_rows)
        await db.execute(
            NoteLinkIndex.__table__.delete().where(
                NoteLinkIndex.notebook_id == notebook_id))
        for start in range(0, len(link_rows), 500):
            await db.execute(
                NoteLinkIndex.__table__.insert(),
                link_rows[start:start + 500])
        await db.commit()
    except Exception:  # noqa: BLE001 — index is derived data, never fatal
        await db.rollback()

CONTEXT_MODES = ("excluded", "summary", "full")
SOURCE_KINDS = ("file", "url", "note", "chat")
WIKI_RE = re.compile(r"\[\[([^\]]+)\]\]")
DEFAULT_CONTEXT_BUDGET_TOKENS = 8000


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


# ------------------------------------------------------------------ models



# -------------------------------------------------------------- serializers

def _nb_out(row: Notebook) -> dict:
    return {"id": row.id, "name": row.name, "description": row.description,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None}


def _source_out(row: NotebookSource) -> dict:
    return {"id": row.id, "notebook_id": row.notebook_id, "kind": row.kind,
            "ref": row.ref, "context_mode": row.context_mode,
            "summary_text": row.summary_text,
            "file_id": row.file_id,
            "ingest_status": row.ingest_status or "pending",
            "ingest_error": row.ingest_error or "",
            "created_at": row.created_at.isoformat() if row.created_at else None}


def _saved_transform_out(row: NotebookSavedTransform) -> dict:
    return {"id": row.id, "notebook_id": row.notebook_id, "name": row.name,
            "prompt": row.prompt, "apply_default": bool(row.apply_default),
            "created_at": row.created_at.isoformat() if row.created_at else None}


def _insight_out(row: NotebookInsight) -> dict:
    return {"id": row.id, "notebook_id": row.notebook_id,
            "source_id": row.source_id, "transform_name": row.transform_name,
            "content": row.content,
            "created_at": row.created_at.isoformat() if row.created_at else None}


def parse_wiki_links(content: str) -> list[str]:
    """Titles referenced as [[Title]] in note content, order-preserved."""
    found: list[str] = []
    for match in WIKI_RE.finditer(content or ""):
        title = match.group(1).strip()
        if title and title not in found:
            found.append(title)
    return found


def _note_out(row: NotebookNote, with_links: bool = False) -> dict:
    out = {"id": row.id, "notebook_id": row.notebook_id, "title": row.title,
           "content": row.content, "source_chat_id": row.source_chat_id,
           "source_message_id": row.source_message_id,
           "created_at": row.created_at.isoformat() if row.created_at else None}
    if with_links:
        out["outgoing_links"] = parse_wiki_links(row.content)
    return out


def _transform_out(row: NotebookTransform) -> dict:
    try:
        source_ids = json.loads(row.source_ids or "[]")
    except ValueError:
        source_ids = []
    return {"id": row.id, "notebook_id": row.notebook_id, "name": row.name,
            "prompt": row.prompt, "output": row.output, "source_ids": source_ids,
            "created_at": row.created_at.isoformat() if row.created_at else None}


async def _get_notebook(db: AsyncSession, user_id: str, nb_id: str) -> Notebook:
    row = await db.get(Notebook, nb_id)
    if not row or row.user_id != user_id:
        raise HTTPException(status_code=404, detail="That notebook could not be found. It may have been deleted.")  # P51B114-F
    return row


async def _get_source(db: AsyncSession, user_id: str, nb_id: str, source_id: str) -> NotebookSource:
    row = await db.get(NotebookSource, source_id)
    if not row or row.user_id != user_id or row.notebook_id != nb_id:
        raise HTTPException(status_code=404, detail="That notebook source could not be found. It may have been deleted.")  # P51B114-F
    return row


async def _get_note(db: AsyncSession, user_id: str, nb_id: str, note_id: str) -> NotebookNote:
    row = await db.get(NotebookNote, note_id)
    if not row or row.user_id != user_id or row.notebook_id != nb_id:
        raise HTTPException(status_code=404, detail="That notebook note could not be found. It may have been deleted.")  # P51B114-F
    return row


# ------------------------------------------------------------ source texts

async def _full_source_text(
    db: AsyncSession, source: NotebookSource, q: str,
    prefix_chars: int | None = None,
) -> tuple[str | None, str | None]:
    """(full text, note). Text None means 'no retrievable text' — the
    caller lists the ref with the note instead of inventing content.

    FIX28-B: ``prefix_chars`` returns the exact prefix of that text
    (availability semantics unchanged) without hauling the whole
    extracted text / chat transcript / note into Python when the
    caller's token budget or 500-char summary fallback can only use
    the head of it."""
    if source.kind == "file" or (source.kind == "url" and source.file_id):
        file_id = source.ref if source.kind == "file" else source.file_id
        unavailable = ("No retrievable text for this file source." if source.kind == "file"
                       else "URL source was ingested but its document is unavailable.")
        if prefix_chars is None:
            row = await db.scalar(select(UploadedFile).where(
                UploadedFile.id == file_id, rag_visible_to(source.user_id),
            ))
            if row is None:
                return None, unavailable
            row_id, extracted = row.id, row.extracted_text
        else:
            found = (await db.execute(select(
                UploadedFile.id,
                func.substr(UploadedFile.extracted_text, 1, prefix_chars),
                func.length(func.coalesce(UploadedFile.extracted_text, "")),
            ).where(
                UploadedFile.id == file_id, rag_visible_to(source.user_id),
            ))).first()
            if found is None:
                return None, unavailable
            row_id, extracted = found[0], (found[1] if found[2] else None)
        if q:
            try:
                from ..rag import retrieve_relevant_chunks
                # FIX26-B: embedding + Chroma inline froze the loop
                # per file source; same call in a worker thread.
                chunks = await asyncio.to_thread(
                    retrieve_relevant_chunks, q, [row_id], top_k=10)
                texts = [c.get("text", "") for c in chunks if c.get("text")]
                if texts:
                    joined = "\n\n".join(texts)
                    return (joined[:prefix_chars]
                            if prefix_chars is not None else joined), None
            except Exception:  # noqa: BLE001 — fall back to stored text
                pass
        if extracted:
            return extracted, None
        return None, unavailable
    if source.kind == "chat":
        chat_id = await db.scalar(select(Chat.id).where(
            Chat.id == source.ref, visible_chat_scope(source.user_id)))
        if chat_id is None:
            return None, "Chat not found; its messages are unavailable."
        if prefix_chars is None:
            rows = (await db.execute(
                select(Message.role, Message.content)
                .where(Message.chat_id == chat_id)
                .order_by(Message.created_at, Message.id)
            )).all()
            if not rows:
                return None, "Chat has no messages."
            return "\n".join(f"{role}: {content}" for role, content in rows), None
        parts: list[str] = []
        total = 0
        stream = await db.stream(
            select(Message.role,
                   func.substr(Message.content, 1, prefix_chars))
            .where(Message.chat_id == chat_id)
            .order_by(Message.created_at, Message.id)
            .execution_options(yield_per=50))
        try:
            async for role, content in stream:
                piece = f"{role}: {content}"
                parts.append(piece)
                total += len(piece) + 1
                if total > prefix_chars:
                    break
        finally:
            await stream.close()
        if not parts:
            return None, "Chat has no messages."
        return "\n".join(parts)[:prefix_chars], None
    if source.kind == "note":
        if prefix_chars is not None:
            # FIX4-SEC owner check in the WHERE (see below).
            found = (await db.execute(select(
                func.substr(NotebookNote.content, 1, prefix_chars),
            ).where(NotebookNote.id == source.ref,
                    NotebookNote.user_id == source.user_id))).first()
            if found is None:
                return None, "Note not found."
            return found[0] or "", None
        row = await db.get(NotebookNote, source.ref)
        # FIX4-SEC: owner check on dereference, like the file/chat
        # branches above — a source row pointing at another
        # account's note (legacy/imported data) must not read it.
        if row is None or row.user_id != source.user_id:
            return None, "Note not found."
        return row.content or "", None
    if source.ingest_status == "failed":
        return None, ("URL ingest failed"
                      + (f": {source.ingest_error}" if source.ingest_error else "")
                      + "; re-add the source to retry.")
    return None, ("URL source has no stored text yet; it was added "
                  "without ingestion (excluded sources skip ingest).")


def _estimate_tokens(text: str) -> int:
    """~chars/4 token estimate (same approximation rag chunking
    uses). Deliberately dependency-free: the notebook path must not
    require a model-specific tiktoken encoding to stay budgeted."""
    return max(1, len(text) // 4)


async def _ingest_url_for_source(
    db: AsyncSession, user_id: str, url: str,
) -> tuple[str | None, str, str]:
    """Ingest-on-add for a notebook URL source. Returns
    (file_id, status, error). Dedupe first: a document already
    ingested for this normalized URL (any notebook of this user) is
    reused without refetching. Fetch failures return status
    "failed" with the error — they never raise into add-source."""
    from ..ingest_url import slug_from_url
    from ..rag import index_document

    target = normalize_url(url)
    # FIX15-SPEED: light columns only — dedupe needs ref+file_id,
    # not every source row whole.
    rows = (await db.execute(
        select(NotebookSource.ref, NotebookSource.file_id).where(
            NotebookSource.user_id == user_id,
            NotebookSource.kind == "url",
            NotebookSource.file_id.is_not(None))
    )).all()
    for ref, file_id in rows:
        if normalize_url(ref) == target and file_id:
            return file_id, "ingested", ""
    try:
        text, _content_type = await fetch_page_text(url)
    except Exception as exc:  # noqa: BLE001 — best-effort ingest
        return None, "failed", str(exc)[:300]
    record = UploadedFile(
        filename=slug_from_url(url),
        owner_id=user_id,
        stored_path="",
        extension="txt",
        size_bytes=len(text.encode("utf-8")),
        extracted_text=text,
    )
    db.add(record)
    await db.flush()
    try:
        # FIX15-SPEED: embedding/indexing off the event loop.
        await asyncio.to_thread(
            index_document, record.id, text, record.filename)
    except Exception:  # noqa: BLE001 — stored text still retrievable
        pass
    return record.id, "ingested", ""


async def _run_default_transforms(
    db: AsyncSession, notebook: Notebook, source: NotebookSource,
) -> list[dict]:
    """Run apply_default saved transforms over a new source.
    Best-effort: no model configured -> skipped (no error, no fake
    output). Successful outputs become insight rows on the source.

    P45-AUTO-AGENT: this was a model spend with no budget gate —
    a hard-stopped (or corrupt-cap) account still spent on every
    source add. The worst case for all defaults is reserved
    before the first call; a refusal skips the transforms only
    (the source row is a non-AI create and still lands, like the
    no-model skip). A local/free model is never cap-refused.
    With no model resolved there is no real spend to gate
    (complete_text returns None), so the seam still runs."""
    defaults = (await db.execute(
        select(NotebookSavedTransform).where(
            NotebookSavedTransform.notebook_id == notebook.id,
            NotebookSavedTransform.apply_default.is_(True))
    )).scalars().all()
    if not defaults:
        return []
    # FIX28-B: only the first 12,000 chars are ever used below.
    full_text, _note = await _full_source_text(
        db, source, q="", prefix_chars=12000)
    if not full_text:
        return []
    from backend.llm import default_model_id  # noqa: PLC0415

    model_id = await default_model_id(db, user_id=notebook.user_id)
    reservation_ids: tuple = ()
    if model_id is not None and not model_is_local_or_free(model_id):
        from backend.run_guardrails import (  # noqa: PLC0415 — deferred
            reserve_budget,
            worst_case_estimate,
        )

        estimate = worst_case_estimate(
            "\n".join(t.prompt for t in defaults) + full_text[:12000],
            steps=len(defaults), model_id=model_id,
            output_tokens_per_step=2000)
        verdict = await reserve_budget(
            notebook.user_id, "global", None,
            estimated_tokens=estimate["estimated_tokens"],
            estimated_cost_usd=estimate["estimated_cost_usd"])
        if not verdict.allowed:
            return []
        reservation_ids = tuple(verdict.reservation_ids)
    made = []
    try:
        for transform in defaults:
            try:
                output = await extract_llm.complete_text(
                    db,
                    [{"role": "user",
                      "content": f"{transform.prompt}\n\n--- SOURCE ---\n{full_text[:12000]}"}],
                    max_tokens=2000,
                    user_id=notebook.user_id,
                )
            except Exception:  # noqa: BLE001 — one bad transform skips
                continue
            if output and output.strip():
                row = NotebookInsight(
                    id=_new_id("nbi"), notebook_id=notebook.id,
                    user_id=notebook.user_id, source_id=source.id,
                    transform_name=transform.name, content=output)
                db.add(row)
                made.append(_insight_out(row))
    finally:
        if reservation_ids:
            from backend.run_guardrails import (  # noqa: PLC0415 — deferred
                settle_budget_reservations,
            )

            await settle_budget_reservations(reservation_ids, 0, 0.0)
    return made


async def _context_entries(
    db: AsyncSession, user_id: str, notebook: Notebook, q: str,
    source_ids: list[str] | None = None,
    budget_tokens: int = DEFAULT_CONTEXT_BUDGET_TOKENS,
) -> list[dict]:
    """Build retrieve/transform context honouring context modes AND
    a token budget (context-builder contract, via
    the chars/4 estimate).

    Excluded sources are absent. Summary sources use stored
    summary_text, or the first 500 chars as an extractive fallback
    (labelled). Full sources use full text where available. Texts
    are truncated to the remaining budget with an explicit
    truncation notice that counts against the budget; sources past
    the budget are listed as omitted, never silently dropped. Notes
    in the notebook are always included as full-text entries — they
    are user-authored notebook content, not external sources.
    """
    budget = max(0, int(budget_tokens))
    used = 0

    def _fit(text: str, mode: str) -> tuple[str | None, str | None]:
        return _fit_known(text, len(text))

    def _fit_known(text: str, total_len: int) -> tuple[str | None, str | None]:
        """Truncate to the remaining budget. ``text`` may be a prefix
        of a ``total_len``-char original (FIX28-B): a fitting text is
        always fetched whole (its length is < 4x the remaining
        budget + 4), and a truncated one only needs its head, so the
        result is identical to fitting the whole text."""
        nonlocal used
        if budget <= 0:
            return None, "omitted: token budget exhausted"
        est = max(1, total_len // 4)
        if used + est <= budget:
            used += est
            return text, None
        remaining = budget - used
        if remaining <= 0:
            return None, "omitted: token budget exhausted"
        notice = f"[truncated to token budget: {budget} tokens]"
        notice_tokens = _estimate_tokens(notice)
        chars = max(0, (remaining - notice_tokens) * 4)
        fitted = text[:chars] + "\n" + notice
        used = budget
        return fitted, notice

    # FIX46-D: light columns — every source entity hauled its
    # summary_text + ingest_error whole (200 sources x 20 KB
    # summaries in the bench: ~5.3 MB peak), including excluded
    # and unwanted rows the loop then skipped. Excluded/wanted
    # filtering is in SQL now; a summary row carries only its
    # total length, and its head is fetched on demand below
    # only while budget remains to keep any of it (the notes
    # precedent), so _fit_known answers identically;
    # ingest_error rides only for a failed ingest, the one
    # branch that shows it.
    sources_query = select(
        NotebookSource.id, NotebookSource.user_id,
        NotebookSource.kind, NotebookSource.ref,
        NotebookSource.context_mode, NotebookSource.file_id,
        NotebookSource.ingest_status,
        case((NotebookSource.ingest_status == "failed",
              NotebookSource.ingest_error), else_="")
        .label("ingest_error"),
        case((NotebookSource.context_mode == "summary",
              func.length(func.coalesce(
                  NotebookSource.summary_text, ""))), else_=0)
        .label("summary_len"),
    ).where(
        NotebookSource.user_id == user_id,
        NotebookSource.notebook_id == notebook.id,
        or_(NotebookSource.context_mode.is_(None),
            NotebookSource.context_mode != "excluded"))
    if source_ids is not None:
        sources_query = sources_query.where(
            NotebookSource.id.in_(source_ids))
    sources = (await db.execute(
        sources_query.order_by(
            NotebookSource.created_at, NotebookSource.id))).all()
    entries: list[dict] = []
    summary_heads: dict[str, str] = {}
    for index, source in enumerate(sources):
        # FIX28-B: fetch only what the entry can use. A summary
        # source with stored summary_text never needs its full text
        # (the old path hauled it — and ran RAG chunk retrieval for
        # file sources — then threw it away); the extractive
        # fallback needs 500 chars; a full source needs at most the
        # remaining budget's worth of chars (+4 so a fitting text is
        # provably whole). Availability notes are unchanged.
        full_total = 0
        if source.context_mode == "summary" and source.summary_len:
            full_text, unavailable = None, None
        elif source.context_mode == "summary":
            full_text, unavailable = await _full_source_text(
                db, source, q, prefix_chars=500)
        else:
            remaining = budget - used
            cap = remaining * 4 + 4 if remaining > 0 else 4
            full_text, unavailable = await _full_source_text(
                db, source, q, prefix_chars=cap)
            if full_text is not None:
                # len == cap means the total is at least cap, so it
                # cannot fit the remaining budget; _fit_known
                # truncates from the head exactly as fitting the
                # whole text did. len < cap means it is whole.
                full_total = len(full_text)
        if source.context_mode == "summary":
            if source.summary_len:
                head = ""
                if budget > used:
                    if source.id not in summary_heads:
                        # FIX50-D: batch a run of consecutive
                        # summary heads into one query (exact
                        # per-source caps from simulating _fit_known
                        # over the run; FIX46's per-source fetch was
                        # 1+N queries — 22 measured for 20 summaries).
                        # Peak stays budget-bounded: fitting heads
                        # sum to the budget, and a truncating head
                        # is the last one fetched.
                        caps: dict[str, int] = {}
                        simulated = used
                        for ahead in sources[index:]:
                            if ahead.context_mode != "summary" \
                                    or not ahead.summary_len:
                                break
                            if budget <= simulated:
                                break
                            caps[ahead.id] = \
                                (budget - simulated) * 4 + 4
                            est = max(1, ahead.summary_len // 4)
                            if simulated + est <= budget:
                                simulated += est
                            else:
                                simulated = budget
                                break
                        head_case = case(*[
                            (NotebookSource.id == sid,
                             func.substr(
                                 NotebookSource.summary_text, 1, cap))
                            for sid, cap in caps.items()], else_="")
                        summary_heads.update(dict((await db.execute(
                            select(NotebookSource.id, head_case).where(
                                NotebookSource.id.in_(list(caps)))
                        )).all()))
                    head = summary_heads.pop(source.id, "") or ""
                fitted, note = _fit_known(head, source.summary_len)
                entry = {"source_id": source.id, "kind": source.kind,
                         "ref": source.ref, "mode": "summary",
                         "origin": "direct"}
                if fitted is not None:
                    entry["text"] = fitted
                if note:
                    entry["note"] = note
                entries.append(entry)
            elif full_text:
                fitted, note = _fit(full_text[:500], "summary")
                entry = {"source_id": source.id, "kind": source.kind,
                         "ref": source.ref, "mode": "summary",
                         "origin": "direct"}
                if fitted is not None:
                    entry["text"] = fitted
                    entry["note"] = "extractive fallback: first 500 characters"
                    if note:
                        entry["note"] += f"; {note}"
                elif note:
                    entry["note"] = note
                entries.append(entry)
            else:
                entries.append({"source_id": source.id, "kind": source.kind,
                                "ref": source.ref, "mode": "summary",
                                "origin": "direct", "note": unavailable})
        else:  # full
            if full_text is not None:
                fitted, note = _fit_known(full_text, full_total)
                entry = {"source_id": source.id, "kind": source.kind,
                         "ref": source.ref, "mode": "full",
                         "origin": "direct"}
                if fitted is not None:
                    entry["text"] = fitted
                if note:
                    entry["note"] = note
                entries.append(entry)
            else:
                entries.append({"source_id": source.id, "kind": source.kind,
                                "ref": source.ref, "mode": "full",
                                "origin": "direct", "note": unavailable})
    # FIX28-B: lengths first, content only for notes that can still
    # contribute text. The old path hauled every note whole (50
    # notes x 100 KB in the bench) although the default 8,000-token
    # budget keeps ~32 KB total and later notes are listed omitted.
    # The simulation mirrors _fit_known's used/budget evolution, so
    # the needed set and every entry are identical.
    notes = (await db.execute(
        select(NotebookNote.id, NotebookNote.title,
               func.length(func.coalesce(NotebookNote.content, "")))
        .where(NotebookNote.user_id == user_id,
               NotebookNote.notebook_id == notebook.id)
        .order_by(NotebookNote.created_at, NotebookNote.id)
    )).all()
    cap = (budget - used) * 4 + 4 if budget > used else 4
    needed: list[str] = []
    simulated = used
    for note_id, _title, length in notes:
        if budget <= 0 or simulated >= budget:
            break
        needed.append(note_id)
        est = max(1, length // 4)
        simulated = simulated + est if simulated + est <= budget else budget
    contents: dict[str, str] = {}
    for start in range(0, len(needed), 500):
        contents.update((await db.execute(
            select(NotebookNote.id,
                   func.substr(NotebookNote.content, 1, cap))
            .where(NotebookNote.id.in_(needed[start:start + 500])))).all())
    for note_id, title, length in notes:
        if note_id in contents:
            fitted, note_text = _fit_known(contents[note_id] or "", length)
        else:
            fitted, note_text = None, "omitted: token budget exhausted"
        entry = {"note_id": note_id, "kind": "note", "ref": title,
                 "mode": "full", "origin": "direct"}
        if fitted is not None:
            entry["text"] = fitted
        if note_text:
            entry["note"] = note_text
        entries.append(entry)
    return entries


# ---------------------------------------------------------------- notebooks

# FIX39-D: description was unbounded on write and rode every
# notebooks-list row whole (100 x 20 KB = 2.01 MB bench) for a
# list showing name + description as a hint line. Capped at
# 2,000 on write (the project instructions/memory bound) and
# substr-capped in SQL on the list for legacy rows; the detail
# route stays whole.
MAX_NOTEBOOK_DESCRIPTION = 2_000


class NotebookIn(KeyedIn):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="",
                             max_length=MAX_NOTEBOOK_DESCRIPTION)


class NotebookUpdateIn(BaseModel):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(
        default=None, max_length=MAX_NOTEBOOK_DESCRIPTION)
    # P50-AUTO CAS: when given, the save only lands if the row
    # still carries this updated_at; a concurrent save wins and
    # this one answers a plain 409 instead of overwriting it.
    expected_updated_at: str | None = None


@router.post("/notebooks", status_code=201)
async def create_notebook(
    payload: NotebookIn, db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P45-AUTO-AGENT: one claimed intent per create — a
    double-click or lost response used to duplicate the notebook.
    Exact name/description ride shown_once; the stored replay is
    secret-scrubbed. No model spend, so no budget reservation."""
    # FIX16: whitespace-only name saved as a blank notebook row.
    if not payload.name.strip():
        raise HTTPException(status_code=422,
                            detail="Enter a notebook name.")
    shown_once: dict = {}

    async def _produce():
        row = Notebook(id=_new_id("nb"), user_id=user.id,
                       name=payload.name.strip(),
                       description=payload.description or "")
        db.add(row)
        await db.commit()
        await db.refresh(row)
        out = _nb_out(row)
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope="notebook-create", label="notebook",
        kind="notebook", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once)


@router.get("/notebooks")
async def list_notebooks(
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    # FIX39-D: light columns — description substr-capped at the
    # write bound in SQL (legacy rows), user_id never shipped.
    rows = (await db.execute(
        select(Notebook.id, Notebook.name,
               func.substr(Notebook.description, 1,
                           MAX_NOTEBOOK_DESCRIPTION)
               .label("description"),
               Notebook.created_at, Notebook.updated_at)
        .where(Notebook.user_id == user.id)
        .order_by(desc(Notebook.created_at), desc(Notebook.id))
    )).all()
    return {"notebooks": [_nb_out(r) for r in rows]}


@router.get("/notebooks/{nb_id}")
async def get_notebook(
    nb_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    return _nb_out(await _get_notebook(db, user.id, nb_id))


@router.put("/notebooks/{nb_id}")
async def update_notebook(
    nb_id: str, payload: NotebookUpdateIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    row = await _get_notebook(db, user.id, nb_id)
    values = {"updated_at": _now()}
    if payload.name is not None:
        if not payload.name.strip():
            raise HTTPException(status_code=422,
                                detail="Enter a notebook name.")
        values["name"] = payload.name.strip()
    if payload.description is not None:
        values["description"] = payload.description
    stmt = update(Notebook).where(
        Notebook.id == nb_id, Notebook.user_id == user.id)
    if payload.expected_updated_at is not None:
        try:
            expected = datetime.fromisoformat(
                payload.expected_updated_at.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="That save time was not understood. "
                       "Reload the notebook and save again."
                ) from None  # P51B114-F
        if row.updated_at is not None \
                and row.updated_at.tzinfo is None \
                and expected.tzinfo is not None:
            expected = expected.astimezone(UTC).replace(tzinfo=None)
        stmt = stmt.where(Notebook.updated_at == expected)
    result = await db.execute(
        stmt.values(**values)
        .execution_options(synchronize_session=False))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This notebook changed while you were saving "
                   "— reload it and save again.")
    await db.commit()
    await db.refresh(row)
    return _nb_out(row)


async def _project_link_rows(db: AsyncSession, model, field: str,
                             target_ids: list[str]) -> list[dict]:
    if not target_ids:
        return []
    rows = (await db.execute(
        select(model).where(getattr(model, field).in_(target_ids))
    )).scalars().all()
    return [{"project_id": link.project_id, field: getattr(link, field),
             "source_priority": link.source_priority,
             "source_trusted": bool(link.source_trusted)}
            for link in rows]


@router.delete("/notebooks/{nb_id}")
async def delete_notebook(
    nb_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    row = await _get_notebook(db, user.id, nb_id)
    # H3: journal the children too — Undo used to bring back an
    # empty shell while notes/sources/transforms stayed deleted.
    # The rows are loaded for the snapshot; the deletes below stay
    # bulk. Over the journal cap nothing is journaled and the
    # caller offers no Undo (honest, never a broken one).
    from ..undo_journal import journal_add, notebook_snapshot
    children: dict[str, list] = {}
    for kind, table in (("notes", NotebookNote),
                        ("sources", NotebookSource),
                        ("transforms", NotebookTransform),
                        ("saved_transforms", NotebookSavedTransform),
                        ("insights", NotebookInsight)):
        children[kind] = (await db.execute(
            select(table).where(table.notebook_id == row.id)
            .order_by(table.created_at, table.id))).scalars().all()
    children["project_note_links"] = await _project_link_rows(
        db, ProjectNote, "note_id",
        [note.id for note in children["notes"]])
    children["project_webpage_links"] = await _project_link_rows(
        db, ProjectWebpage, "source_id",
        [source.id for source in children["sources"]])
    entry = await journal_add(
        db, user.id, action="delete_notebook",
        surface="work.notebooks",
        label=f"Deleted notebook '{row.name}'",
        inverse_kind="notebook_restore",
        payload={"mode": "recreate",
                 "notebook": notebook_snapshot(row, children)},
        actor="user")
    for table in (NotebookSource, NotebookNote, NotebookTransform,
                  NotebookSavedTransform, NotebookInsight):
        await db.execute(sa_delete(table).where(
            table.notebook_id == row.id))
    await db.execute(sa_delete(NoteLinkIndex).where(
        NoteLinkIndex.notebook_id == row.id))
    await db.delete(row)
    await db.commit()
    out = {"deleted": nb_id}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


# ------------------------------------------------------------------ sources

class SourceIn(KeyedIn):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    # P51B114-F: plain-word choices checked in the route so a
    # refusal names the choices in words, with no echo.
    kind: str = ""
    ref: str = Field(default="", max_length=512)
    context_mode: str = "full"
    summary_text: str = ""


@router.post("/notebooks/{nb_id}/sources", status_code=201)
async def add_notebook_source(
    nb_id: str, payload: SourceIn, request: Request,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """P45-AUTO-AGENT: one claimed intent per add — a retry used
    to duplicate the source row and re-spend the apply_default
    transforms. Refusals (missing file/chat/note, bad URL) are
    pre-effect and burn no intent. The URL dedupe check-then-
    insert runs inside the mutation lock, so concurrent adds of
    the same URL from different intents still land one row; the
    default-transform spend itself is budget-reserved in
    _run_default_transforms (a refusal skips the spend, never
    the source)."""
    # P51B114-F: accept plain words, refuse plainly, no echo.
    _kind_words = {"file": "file", "document": "file",
                   "url": "url", "web page": "url", "webpage": "url",
                   "link": "url", "note": "note", "chat": "chat"}
    payload.kind = _kind_words.get(
        " ".join(str(payload.kind or "").strip().lower().split()), "")
    if not payload.kind:
        raise HTTPException(
            status_code=422,
            detail="Choose what to add: a file, a web page, "
                   "a note or a chat.")
    _mode_words = {"excluded": "excluded", "left out": "excluded",
                   "summary": "summary", "summarised": "summary",
                   "summarized": "summary", "full": "full",
                   "everything": "full"}
    payload.context_mode = _mode_words.get(
        " ".join(str(payload.context_mode or "").strip().lower()
                 .split()), "")
    if not payload.context_mode:
        raise HTTPException(
            status_code=422,
            detail="Choose how much of it Sangam should use: "
                   "leave it out, use a summary, or use "
                   "everything.")
    if not payload.ref.strip():
        raise HTTPException(
            status_code=422,
            detail="Choose which one to add first.")
    # FIX33-D: a URL source fetches the page into the owner's
    # store on add (the knowledge ingest-url precedent) — a PAT
    # may add file/chat/note sources, not aim Sangam's fetcher.
    if payload.kind == "url" and payload.context_mode != "excluded":
        from ..account_security import request_is_pat

        if request_is_pat(request):
            raise HTTPException(
                status_code=403,
                detail="An API token cannot add a URL source — "
                       "the owner adds web pages in a signed-in "
                       "session.")
    notebook = await _get_notebook(db, user.id, nb_id)
    # kind=file: ref must be an existing knowledge file_id.
    if payload.kind == "file" and await db.scalar(select(UploadedFile.id).where(
        UploadedFile.id == payload.ref, UploadedFile.visible_to(user.id),
    )) is None:
        raise HTTPException(status_code=404, detail="That file could not be found. It may have been deleted.")  # P51B114-F
    # kind=chat: ref must be an existing chat_id.
    if payload.kind == "chat" and await db.scalar(select(Chat.id).where(
        Chat.id == payload.ref, visible_chat_scope(user.id),
    )) is None:
        raise HTTPException(status_code=404, detail="That chat could not be found. It may have been deleted.")  # P51B114-F
    # kind=note: ref must be a note in this notebook.
    if payload.kind == "note":
        note = await db.get(NotebookNote, payload.ref)
        if note is None or note.notebook_id != notebook.id \
                or note.user_id != user.id:
            raise HTTPException(status_code=404, detail="That note is not in this notebook. Choose a note from this notebook.")  # P51B114-F
    if payload.kind == "url" and not (
            payload.ref.startswith("http://")
            or payload.ref.startswith("https://")):
        raise HTTPException(status_code=422, detail="That web address was not understood. Paste a full web address starting with http:// or https://.")  # P51B114-F
    # Captured as a plain string: the produce rollback
    # expires ORM objects, and touching user.id after it
    # would lazy-load outside the greenlet.
    user_id = user.id
    shown_once: dict = {}

    async def _produce():
        async with _NOTEBOOK_MUTATION_LOCK:
            # Fresh snapshot: this session read the notebook
            # before the claim, and a stale read transaction
            # would hide a concurrent winner's commit from the
            # dedupe check below.
            await db.rollback()
            notebook_row = await db.get(Notebook, nb_id)
            if notebook_row is None or notebook_row.user_id != user_id:
                raise PreEffectRefusal(404, "That notebook could not be found. It may have been deleted.")  # P51B114-F
            # kind=url: dedupe within the notebook — the same
            # normalized URL returns its existing row.
            if payload.kind == "url":
                target = normalize_url(payload.ref)
                existing_rows = (await db.execute(
                    select(NotebookSource).where(
                        NotebookSource.notebook_id == notebook_row.id,
                        NotebookSource.kind == "url")
                )).scalars().all()
                for existing in existing_rows:
                    if normalize_url(existing.ref) == target:
                        out = _source_out(existing)
                        shown_once.update(out)
                        return out
            row = NotebookSource(
                id=_new_id("nbs"), notebook_id=notebook_row.id,
                user_id=user_id, kind=payload.kind, ref=payload.ref,
                context_mode=payload.context_mode,
                summary_text=payload.summary_text or "")
            db.add(row)
            await db.flush()
            # URL ingest-on-add (skipped for excluded sources:
            # nothing to retrieve, and no network call on a row
            # the user hid). A failed fetch records failed
            # status — it never blocks the 201.
            if payload.kind == "url" and payload.context_mode != "excluded":
                file_id, status, error = await _ingest_url_for_source(
                    db, user_id, payload.ref)
                row.file_id = file_id
                row.ingest_status = status
                row.ingest_error = error
            else:
                row.ingest_status = "skipped" if payload.kind == "url" else "n/a"
            await db.commit()
            await db.refresh(row)
            # apply_default saved transforms run over the new
            # source (best-effort; budget-reserved, skipped with
            # no model configured or on a budget refusal).
            if payload.context_mode != "excluded":
                insights = await _run_default_transforms(
                    db, notebook_row, row)
                if insights:
                    await db.commit()
            out = _source_out(row)
            shown_once.update(out)
            return out

    return await run_create_once(
        user_id, scope=f"notebook-source-{nb_id}", label="source",
        kind="notebook", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once)


@router.get("/notebooks/{nb_id}/sources")
async def list_notebook_sources(
    nb_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    notebook = await _get_notebook(db, user.id, nb_id)
    # FIX34-D: light list — the notebook screen shows kind/ref/
    # context mode and never reads summary_text; hauling every
    # source's summary whole (200 x 5 KB = 1.0 MB payload in the
    # bench) was pure waste. summary_text is omitted, not
    # emptied; create/context responses still return it.
    rows = (await db.execute(
        select(NotebookSource.id, NotebookSource.notebook_id,
               NotebookSource.kind, NotebookSource.ref,
               NotebookSource.context_mode, NotebookSource.file_id,
               NotebookSource.ingest_status,
               func.substr(NotebookSource.ingest_error, 1, 1000)
               .label("ingest_error"),
               NotebookSource.created_at)
        .where(NotebookSource.notebook_id == notebook.id)
        .order_by(NotebookSource.created_at, NotebookSource.id)
    )).all()
    # RM-C: a note/file/chat source's ref is an internal id — the
    # screen showed that raw id and adding one meant typing it.
    # Resolve a human label in three batched, owner-scoped lookups
    # (url sources label themselves; a deleted target labels plainly).
    labels: dict[tuple[str, str], str] = {}
    for kind, model, column, scope in (
            ("note", NotebookNote, NotebookNote.title,
             NotebookNote.user_id == user.id),
            ("file", UploadedFile, UploadedFile.filename,
             UploadedFile.visible_to(user.id)),
            ("chat", Chat, Chat.title, visible_chat_scope(user.id))):
        refs = [r.ref for r in rows if r.kind == kind]
        if refs:
            found = (await db.execute(
                select(model.id, column)
                .where(model.id.in_(refs), scope))).all()
            labels.update({(kind, row_id): title or ""
                           for row_id, title in found})
    return {"sources": [{
        "id": r.id, "notebook_id": r.notebook_id, "kind": r.kind,
        "ref": r.ref,
        "label": (r.ref if r.kind == "url" else
                  labels.get((r.kind, r.ref))
                  or f"That {r.kind} is no longer there"),
        "context_mode": r.context_mode,
        "file_id": r.file_id,
        "ingest_status": r.ingest_status or "pending",
        "ingest_error": r.ingest_error or "",
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


class SourceContextIn(BaseModel):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    # P51B114-F: plain words checked in the route.
    context_mode: str = ""
    # P50-AUTO CAS: only land if the mode is still this value.
    expected_context_mode: str | None = None


@router.put("/notebooks/{nb_id}/sources/{source_id}/context")
async def set_source_context(
    nb_id: str, source_id: str, payload: SourceContextIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    _mode_words = {"excluded": "excluded", "left out": "excluded",
                   "summary": "summary", "summarised": "summary",
                   "summarized": "summary", "full": "full",
                   "everything": "full"}
    payload.context_mode = _mode_words.get(
        " ".join(str(payload.context_mode or "").strip().lower()
                 .split()), "")
    if not payload.context_mode:  # P51B114-F plain, no echo
        raise HTTPException(
            status_code=422,
            detail="Choose how much of it Sangam should use: "
                   "leave it out, use a summary, or use "
                   "everything.")
    if payload.expected_context_mode is not None:
        payload.expected_context_mode = _mode_words.get(
            " ".join(str(payload.expected_context_mode).strip()
                     .lower().split()), "")
        if not payload.expected_context_mode:
            raise HTTPException(
                status_code=422,
                detail="That source changed while you were "
                       "saving — reload it and save again.")
    await _get_notebook(db, user.id, nb_id)
    row = await _get_source(db, user.id, nb_id, source_id)
    stmt = update(NotebookSource).where(
        NotebookSource.id == source_id,
        NotebookSource.user_id == user.id,
        NotebookSource.notebook_id == nb_id)
    if payload.expected_context_mode is not None:
        stmt = stmt.where(
            NotebookSource.context_mode
            == payload.expected_context_mode)
    result = await db.execute(
        stmt.values(context_mode=payload.context_mode)
        .execution_options(synchronize_session=False))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This source changed while you were saving "
                   "— reload it and save again.")
    await db.commit()
    await db.refresh(row)
    return _source_out(row)


@router.delete("/notebooks/{nb_id}/sources/{source_id}")
async def delete_notebook_source(
    nb_id: str, source_id: str,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """H3: remove one source (there was no way at all — a wrong
    link stayed in retrieve forever). The ingested file itself
    stays in Files; only the notebook's pointer goes. Journaled
    with its project links so Undo brings both back."""
    await _get_notebook(db, user.id, nb_id)
    row = await _get_source(db, user.id, nb_id, source_id)
    from ..undo_journal import journal_add, notebook_source_snapshot
    links = await _project_link_rows(db, ProjectWebpage, "source_id",
                                     [row.id])
    entry = await journal_add(
        db, user.id, action="delete_notebook_source",
        surface="work.notebooks",
        label=f"Removed source '{row.ref}'",
        inverse_kind="notebook_source_restore",
        payload={"mode": "recreate",
                 "source": notebook_source_snapshot(row, links)},
        actor="user")
    await db.delete(row)
    await db.commit()
    out = {"deleted": source_id}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.get("/notebooks/{nb_id}/retrieve")
async def retrieve_notebook(  # noqa: PLR0913 — FastAPI route: path + query + deps
    nb_id: str, q: str = Query(min_length=1),
    budget_tokens: int = Query(default=DEFAULT_CONTEXT_BUDGET_TOKENS, ge=0),
    *, structural: bool = Query(default=False),
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Retrieve notebook context. With ``structural=true`` (P3-18,
    D-P318-1/2/3) the context is augmented with graph neighbours of
    the query-matched seed notes — parents/children/backlinks, bounded
    (depth 2, 8 notes, 2000 tokens) and labelled ``origin:
    "structural"`` with ``relation``/``depth``/``seed_note_id``, so the
    caller can tell structural additions from direct context. Off by
    default: direct entries carry ``origin: "direct"`` either way."""
    notebook = await _get_notebook(db, user.id, nb_id)
    entries = await _context_entries(db, user.id, notebook, q,
                                     budget_tokens=budget_tokens)
    structural_summary: dict = {"enabled": False, "seeds": [],
                                "added": 0, "trimmed": False}
    if structural:
        extra, structural_summary = await _structural_entries(
            db, user.id, notebook, q)
        entries.extend(extra)
    return {"notebook_id": notebook.id, "query": q,
            "budget_tokens": budget_tokens, "context": entries,
            "structural": structural_summary}


async def _structural_entries(
    db: AsyncSession, user_id: str, notebook: Notebook, q: str,
) -> tuple[list[dict], dict]:
    """Graph-added context for a retrieve query (P3-18).

    Seeds are notes whose title/content contains a query content
    term; neighbours come from :func:`structural_expand_labelled`.
    Seeds themselves are NOT re-added (they are already direct
    entries) — only graph-added notes, each labelled structural.
    Structural text shares its own 2000-token budget, fitted with the
    same truncation notice as direct context.
    """
    summary: dict = {"enabled": True, "seeds": [], "added": 0,
                     "trimmed": False}
    # P25-EXTRACT-RAG: maximal terms only. Spaceless expansion emits
    # trigrams/bigrams/unigrams of the same run; seeding on a lone
    # unigram syllable would seed nearly every note. A term that is
    # a substring of another query term adds no seed the longer
    # term does not already imply more precisely.
    all_terms = list(dict.fromkeys(tokenize(q)))
    terms = [t for t in all_terms
             if not any(t != other and t in other for other in all_terms)]
    if not terms:
        return [], summary
    # FIX50-D: light columns + a streamed seed scan. Every note
    # entity was hauled whole (200 x 20 KB in the bench: ~4.4 MB
    # peak) and lower-cased on the loop to find seeds, although
    # expansion needs only id/title/content-length (token trim)
    # and at most STRUCTURAL_MAX_NOTES neighbours' text. The scan
    # streams in small batches (exact Python lower() semantics,
    # each batch dropped before the next); content is fetched
    # afterwards only for surviving structural documents, capped
    # at what the 2,000-token fitting below can ever ship.
    notes = (await db.execute(
        select(NotebookNote.id, NotebookNote.title,
               func.length(func.coalesce(NotebookNote.content, ""))
               .label("content_len"))
        .where(NotebookNote.user_id == user_id,
               NotebookNote.notebook_id == notebook.id)
        .order_by(NotebookNote.created_at, NotebookNote.id)
    )).all()
    seed_ids = {r.id for r in notes
                if any(term in (r.title or "").lower() for term in terms)}
    result = await db.stream(
        select(NotebookNote.id, NotebookNote.content)
        .where(NotebookNote.user_id == user_id,
               NotebookNote.notebook_id == notebook.id)
        .order_by(NotebookNote.created_at, NotebookNote.id)
        .execution_options(yield_per=5))
    try:
        async for row in result:
            if row.id in seed_ids:
                continue
            lowered = (row.content or "").lower()
            if any(term in lowered for term in terms):
                seed_ids.add(row.id)
    finally:
        await result.close()
    seeds = [r.id for r in notes if r.id in seed_ids]
    if not seeds:
        return [], summary
    idx = (await db.execute(
        select(NoteLinkIndex.source_note_id,
               NoteLinkIndex.target_note_id)
        .where(NoteLinkIndex.notebook_id == notebook.id)
    )).all()
    expanded = structural_expand_labelled(
        {r.id: {"id": r.id, "title": r.title,
                "content_len": int(r.content_len or 0)}
         for r in notes},
        [{"source_note_id": r.source_note_id,
          "target_note_id": r.target_note_id} for r in idx],
        seeds=seeds)
    titles = {r.id: r.title for r in notes}
    summary["seeds"] = [titles[s] for s in expanded["seeds"]]
    wanted = [doc["note_id"] for doc in expanded["documents"]
              if doc["relation"] != "seed"]
    heads: dict[str, str] = {}
    if wanted:
        # A fitting text is < 8,004 chars (2,000 tokens); a
        # truncated one ships at most its first 8,000. The exact
        # length already rode the light query (doc tokens), so
        # the fitting decision below is unchanged.
        heads = dict((await db.execute(
            select(NotebookNote.id,
                   func.substr(NotebookNote.content, 1, 8004))
            .where(NotebookNote.id.in_(wanted),
                   NotebookNote.user_id == user_id,
                   NotebookNote.notebook_id == notebook.id))).all())
    for doc in expanded["documents"]:
        if doc["relation"] != "seed":
            doc["content"] = heads.get(doc["note_id"]) or ""
    summary["trimmed"] = expanded["trimmed"]
    remaining = STRUCTURAL_MAX_TOKENS
    entries: list[dict] = []
    for doc in expanded["documents"]:
        if doc["relation"] == "seed":
            continue
        entry = {"note_id": doc["note_id"], "kind": "note",
                 "ref": doc["title"], "mode": "full",
                 "origin": "structural", "relation": doc["relation"],
                 "depth": doc["depth"], "seed_note_id": doc["seed_note_id"]}
        est = doc["tokens"]  # == _estimate_tokens(whole content)
        if est <= remaining:
            entry["text"] = doc["content"]
            remaining -= est
        elif remaining > 0:
            notice = f"[truncated to structural token budget: {STRUCTURAL_MAX_TOKENS} tokens]"
            chars = max(0, (remaining - _estimate_tokens(notice)) * 4)
            entry["text"] = doc["content"][:chars] + "\n" + notice
            entry["note"] = notice
            remaining = 0
        else:
            entry["note"] = "omitted: structural token budget exhausted"
        entries.append(entry)
    summary["added"] = len(entries)
    return entries, summary


# ------------------------------------------------- saved transforms + insights

class SavedTransformIn(KeyedIn):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    # FIX37-D: the prompt was unbounded on write (the saved-prompt
    # body cap is 100,000; a transform prompt is the same kind of
    # text and rides into a model call on every source add when
    # apply_default is on).
    prompt: str = Field(min_length=1, max_length=100_000)
    # FIX47-B: auto-apply on every source add is a plain
    # boolean choice, never coerced from "yes"/1.
    apply_default: StrictBool = False


@router.post("/notebooks/{nb_id}/saved-transforms", status_code=201)
async def create_saved_transform(
    nb_id: str, payload: SavedTransformIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Save a reusable prompt transformation for this notebook.
    ``apply_default`` transforms run over each new source on add.

    P45-AUTO-AGENT: one claimed intent per create (a duplicated
    apply_default row would spend twice on every source add);
    the exact prompt rides shown_once, replay scrubbed."""
    notebook = await _get_notebook(db, user.id, nb_id)
    # P51B21-B: spaces-only name/prompt saved a transform the
    # person could not identify or run (brand/dataset precedent).
    if not payload.name.strip():
        raise HTTPException(status_code=422,
                            detail="Enter a transform name.")
    if not payload.prompt.strip():
        raise HTTPException(status_code=422,
                            detail="Write the transform prompt first.")
    shown_once: dict = {}

    async def _produce():
        row = NotebookSavedTransform(
            id=_new_id("nbt"), notebook_id=notebook.id, user_id=user.id,
            name=payload.name.strip(), prompt=payload.prompt,
            apply_default=payload.apply_default)
        db.add(row)
        await db.commit()
        await db.refresh(row)
        out = _saved_transform_out(row)
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"notebook-saved-transform-{nb_id}",
        label="saved transform", kind="notebook",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once)


@router.get("/notebooks/{nb_id}/saved-transforms")
async def list_saved_transforms(
    nb_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    notebook = await _get_notebook(db, user.id, nb_id)
    # FIX37-D: light list. The notebook screen maps name -> id to
    # offer Run; it never reads the prompt from the list, but
    # every row hauled and shipped it whole (100 transforms x
    # 20 KB = 2.0 MB in the bench). ``prompt`` is omitted, not
    # emptied; create still returns it and run loads it server-side.
    rows = (await db.execute(
        select(NotebookSavedTransform.id,
               NotebookSavedTransform.notebook_id,
               NotebookSavedTransform.name,
               NotebookSavedTransform.apply_default,
               NotebookSavedTransform.created_at)
        .where(NotebookSavedTransform.notebook_id == notebook.id)
        .order_by(NotebookSavedTransform.created_at, NotebookSavedTransform.id)
    )).all()
    return {"saved_transforms": [{
        "id": r.id, "notebook_id": r.notebook_id, "name": r.name,
        "apply_default": bool(r.apply_default),
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


@router.get("/notebooks/{nb_id}/insights")
async def list_notebook_insights(
    nb_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    notebook = await _get_notebook(db, user.id, nb_id)
    # FIX34-D: light list — content preview capped in SQL (the
    # full insight text was hauled for every row; 200 x 5 KB =
    # 1.0 MB payload in the bench). content_truncated says when
    # the preview is not the whole insight.
    rows = (await db.execute(
        select(NotebookInsight.id, NotebookInsight.notebook_id,
               NotebookInsight.source_id,
               NotebookInsight.transform_name,
               func.substr(NotebookInsight.content, 1, 500)
               .label("content"),
               (func.length(func.coalesce(NotebookInsight.content, ""))
                > 500).label("content_truncated"),
               NotebookInsight.created_at)
        .where(NotebookInsight.notebook_id == notebook.id)
        .order_by(desc(NotebookInsight.created_at), desc(NotebookInsight.id))
    )).all()
    return {"insights": [{
        "id": r.id, "notebook_id": r.notebook_id,
        "source_id": r.source_id,
        "transform_name": r.transform_name,
        "content": r.content or "",
        "content_truncated": bool(r.content_truncated),
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


@router.post("/notebooks/{nb_id}/insights/{insight_id}/save-as-note", status_code=201)
async def save_insight_as_note(
    nb_id: str, insight_id: str, payload: KeyedIn | None = None,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Promote an insight row into a note (insight-to-note
    save-as-note). The note keeps its provenance: the insight's
    transform name is recorded in the title prefix.

    P45-AUTO-AGENT: one claimed intent per promotion (body
    optional, legacy no-body callers unchanged); a missing
    insight refuses pre-effect and burns no intent."""
    notebook = await _get_notebook(db, user.id, nb_id)
    insight = await db.get(NotebookInsight, insight_id)
    if insight is None or insight.notebook_id != notebook.id:
        raise HTTPException(status_code=404, detail="That insight could not be found. It may have been deleted.")  # P51B114-F
    shown_once: dict = {}

    async def _produce():
        title = (f"[{insight.transform_name}] Insight"
                 if insight.transform_name else "Insight")
        row = NotebookNote(id=_new_id("nbn"), notebook_id=notebook.id,
                           user_id=user.id, title=title,
                           content=insight.content or "")
        db.add(row)
        await db.commit()
        await db.refresh(row)
        await _rebuild_note_index(db, notebook.id)
        out = _note_out(row, with_links=True)
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"notebook-save-as-note-{insight_id}",
        label="note", kind="notebook",
        key=payload.idempotency_key if payload else None,
        produce=_produce, shown_once=shown_once)


# -------------------------------------------------------------------- notes

class NoteIn(KeyedIn):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    content: str = ""


@router.post("/notebooks/{nb_id}/notes", status_code=201)
async def create_notebook_note(
    nb_id: str, payload: NoteIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """P45-AUTO-AGENT: one claimed intent per note create; the
    exact title/content ride shown_once, replay scrubbed."""
    notebook = await _get_notebook(db, user.id, nb_id)
    # FIX21-BACKEND: whitespace-only title saved a blank note row
    # (notebook create already refuses blank names, FIX16).
    if not payload.title.strip():
        raise HTTPException(status_code=422,
                            detail="Enter a note title.")
    shown_once: dict = {}

    async def _produce():
        row = NotebookNote(id=_new_id("nbn"), notebook_id=notebook.id,
                           user_id=user.id, title=payload.title.strip(),
                           content=payload.content or "")
        db.add(row)
        await db.commit()
        await db.refresh(row)
        await _rebuild_note_index(db, notebook.id)
        out = _note_out(row, with_links=True)
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"notebook-note-{nb_id}", label="note",
        kind="notebook", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once)


@router.get("/notebooks/{nb_id}/notes")
async def list_notebook_notes(
    nb_id: str, q: str = "",
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    notebook = await _get_notebook(db, user.id, nb_id)
    # H3: search this notebook's notes by title or full text —
    # the screen could only scroll, and a client filter over the
    # 120-char previews would miss matches deeper in a note.
    needle = q.strip()
    if len(needle) > 200:
        raise HTTPException(
            status_code=422,
            detail="That search is too long. Use a shorter search.")
    # FIX34-D: light list — the notebook screen shows title +
    # content[:120] and loads the full note (with outgoing
    # links) from the detail route on View. Hauling every note
    # whole and regex-parsing its links per list load (200 x
    # 5 KB = 1.0 MB payload in the bench) was pure waste.
    # content is the 120-char preview, content_truncated says
    # when it is not the whole note; outgoing_links stays on
    # the detail response.
    rows = (await db.execute(
        select(NotebookNote.id, NotebookNote.notebook_id,
               NotebookNote.title,
               func.substr(NotebookNote.content, 1, 120)
               .label("content"),
               (func.length(func.coalesce(NotebookNote.content, ""))
                > 120).label("content_truncated"),
               NotebookNote.source_chat_id,
               NotebookNote.source_message_id,
               NotebookNote.created_at)
        .where(NotebookNote.notebook_id == notebook.id,
               # RK-A: variant-OR (café must find CAFÉ).
               *([text_matches_any(
                        needle, (NotebookNote.title,
                                 NotebookNote.content))]
                 if needle else []))
        .order_by(NotebookNote.created_at, NotebookNote.id)
    )).all()
    return {"notes": [{
        "id": r.id, "notebook_id": r.notebook_id, "title": r.title,
        "content": r.content or "",
        "content_truncated": bool(r.content_truncated),
        "source_chat_id": r.source_chat_id,
        "source_message_id": r.source_message_id,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


@router.get("/notebooks/{nb_id}/notes/{note_id}")
async def get_notebook_note(
    nb_id: str, note_id: str,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    await _get_notebook(db, user.id, nb_id)
    row = await _get_note(db, user.id, nb_id, note_id)
    return _note_out(row, with_links=True)


@router.delete("/notebooks/{nb_id}/notes/{note_id}")
async def delete_notebook_note(
    nb_id: str, note_id: str,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """H3: delete one note (there was no way at all). Journaled
    with its project links; the link index is rebuilt in the
    same transaction so backlinks never point at a gone note."""
    await _get_notebook(db, user.id, nb_id)
    row = await _get_note(db, user.id, nb_id, note_id)
    from ..undo_journal import journal_add, notebook_note_snapshot
    links = await _project_link_rows(db, ProjectNote, "note_id",
                                     [row.id])
    entry = await journal_add(
        db, user.id, action="delete_notebook_note",
        surface="work.notebooks",
        label=f"Deleted note '{row.title}'",
        inverse_kind="notebook_note_restore",
        payload={"mode": "recreate",
                 "note": notebook_note_snapshot(row, links)},
        actor="user")
    await db.delete(row)
    await db.flush()
    from ..undo_journal import _rebuild_note_index_in_txn
    await _rebuild_note_index_in_txn(db, nb_id)
    await db.commit()
    out = {"deleted": note_id}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.get("/notes")
async def list_all_notes(
    q: str | None = Query(default=None),
    limit: int = Query(default=100),
    offset: int = Query(default=0),
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """The caller's notes across every notebook (P7-11 attach picker).

    Owner-scoped; ``q`` matches title/content. Content is truncated
    to a preview — attaching sends the note id, and the chat route
    loads the full text server-side.
    P15-CAPABILITY: ``q`` wildcards are literal (``%`` used to match
    every note) and ``offset`` + ``total``/``has_more`` page past
    the first page instead of older notes being unreachable.
    """
    # P51B114-F: plain refusals, no field-name sentences.
    if offset < 0:
        raise HTTPException(
            status_code=422,
            detail="That page of the list does not exist. "
                   "Start from the beginning of the list.")
    if not 1 <= limit <= 200:
        raise HTTPException(
            status_code=422,
            detail="Show between 1 and 200 notes at a time.")
    if q is not None and len(q.strip()) > 200:
        raise HTTPException(
            status_code=422,
            detail="That search is too long. "
                   "Use at most 200 characters.")
    offset = min(offset, 100_000_000)  # FIX30-BACKEND: SQLite overflow
    # FIX32-C: preview capped in SQL — the full note content was
    # hauled for every listed note just to slice [:240] in Python
    # (and the count subquery selected it again for every match).
    # substr on TEXT counts characters, identical to the slice.
    stmt = (select(NotebookNote.id, NotebookNote.notebook_id,
                   Notebook.name.label("notebook_name"),
                   NotebookNote.title,
                   func.substr(NotebookNote.content, 1, 240)
                   .label("preview"),
                   NotebookNote.created_at)
            .join(Notebook, Notebook.id == NotebookNote.notebook_id)
            .where(NotebookNote.user_id == user.id))
    if q and q.strip():
        from sqlalchemy import or_
        needle = q.strip()
        stmt = stmt.where(text_matches_any(
            needle, (NotebookNote.title, NotebookNote.content)))
    total = (await db.execute(
        stmt.with_only_columns(func.count()))).scalar() or 0
    rows = (await db.execute(stmt.order_by(
        desc(NotebookNote.created_at), desc(NotebookNote.id))
        .limit(limit).offset(offset))).all()
    return {"notes": [
        {"id": note.id, "notebook_id": note.notebook_id,
         "notebook_name": note.notebook_name, "title": note.title,
         "preview": note.preview or "",
         "created_at": note.created_at.isoformat() if note.created_at else None}
        for note in rows],
        "total": total, "has_more": offset + len(rows) < total}


NOTE_REWRITE_STYLES = {
    "clearer": "Rewrite for clarity: same meaning, plainer words, tighter sentences.",
    "shorter": "Rewrite more concisely: keep every fact, cut filler.",
    "formal": "Rewrite in a formal, professional tone.",
    "friendly": "Rewrite in a warm, friendly tone.",
    "fix": "Fix grammar, spelling and punctuation only; change nothing else.",
}


class NoteRewriteIn(KeyedIn):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    style: str = Field(default="clearer", max_length=32)
    instruction: str = Field(default="", max_length=500)
    # Exact substring of the note to rewrite; empty = whole note.
    selection: str = Field(default="", max_length=50_000)
    apply: StrictBool = False
    # The exact previewed rewrite to apply (no second model call, so
    # what the user previewed is what lands). Editing one's own note
    # is already allowed, so accepting the text is not a new power.
    rewritten: str = Field(default="", max_length=100_000)


@router.post("/notebooks/{nb_id}/notes/{note_id}/rewrite")
async def rewrite_notebook_note(  # noqa: PLR0915 — claim + apply + preview in one handler
    nb_id: str, note_id: str, payload: NoteRewriteIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """AI-rewrite a note (or an exact selection of it) — P7-11.

    Preview by default: returns the rewritten text and writes
    nothing. ``apply=true`` splices the rewrite back (selection
    replaced in place, first occurrence) only after a non-empty
    model result; no configured model is an honest 503, never
    fabricated text. A selection that is not in the note is a 422.

    P41-AUTO-AGENT: the model preview/apply spent per retry with
    no key/budget, and applying the previewed text could splice
    twice. Both claim one intent (apply-previewed is local, no
    reservation); the splice itself is conditional on the exact
    note content read, so a racing edit answers 409 instead of
    being overwritten. Exact text rides shown-once to the winner;
    the stored replay is secret-scrubbed.
    """
    await _get_notebook(db, user.id, nb_id)
    row = await _get_note(db, user.id, nb_id, note_id)
    if payload.style not in NOTE_REWRITE_STYLES:
        raise HTTPException(
            status_code=422,
            detail="That rewrite style is not supported. Choose how the note should change.")  # P51B67-B
    snapshot = row.content or ""
    original = payload.selection or snapshot
    # Selection presence is checked inside produce (P41): after a
    # successful apply the selection is gone by design, and a
    # same-intent replay must answer from the record, not 422.
    if not original.strip():
        raise HTTPException(status_code=422, detail="The note is empty; nothing to rewrite.")
    if len(original) > 50_000:
        raise HTTPException(
            status_code=422,
            detail="That text is over 50,000 characters; select a smaller part to rewrite.")
    shown_once: dict = {}

    async def _apply(rewritten: str, *, spent: bool) -> dict:
        from sqlalchemy import update as _update  # noqa: PLC0415

        new_content = (snapshot.replace(payload.selection, rewritten, 1)
                       if payload.selection else rewritten)
        result = await db.execute(
            _update(NotebookNote)
            .where(NotebookNote.id == row.id,
                   NotebookNote.content == snapshot)
            .values(content=new_content))
        if result.rowcount != 1:
            await db.rollback()
            detail = ("This note changed while rewriting it; reload "
                      "and try again so the edit is not overwritten.")
            if spent:
                raise HTTPException(status_code=409, detail=detail)
            raise PreEffectRefusal(409, detail)
        await db.commit()
        await db.refresh(row)
        await _rebuild_note_index(db, nb_id)
        return _note_out(row, with_links=True)

    if payload.apply and payload.rewritten.strip():
        async def _produce_apply():
            if payload.selection and payload.selection not in snapshot:
                raise PreEffectRefusal(
                    422, "The selected text is no longer in this note; "
                         "reload the note and select again.")
            rewritten = payload.rewritten.strip()
            note = await _apply(rewritten, spent=False)
            shown_once.update({"original": original,
                               "rewritten": rewritten, "note": note})
            return {"note_id": row.id, "style": payload.style,
                    "original": original, "rewritten": rewritten,
                    "applied": True, "note": note}

        return await run_create_once(
            user.id, scope=f"notebook-note-rewrite-apply-{note_id}",
            label="note rewrite", kind="notebook",
            key=payload.idempotency_key, produce=_produce_apply,
            shown_once=shown_once, status_code=200)

    instruction = NOTE_REWRITE_STYLES[payload.style]
    if payload.instruction.strip():
        instruction += f" Extra instruction from the user: {payload.instruction.strip()}"

    async def _produce():
        if payload.selection and payload.selection not in snapshot:
            raise PreEffectRefusal(
                422, "The selected text is no longer in this note; "
                     "reload the note and select again.")
        rewritten = await extract_llm.complete_text(
            db,
            [{"role": "system",
              "content": "You rewrite the user's note text. Return only the "
                         "rewritten text, with no preamble or explanation. "
                         "Preserve facts, names, numbers and [[wiki links]]."},
             {"role": "user", "content": f"{instruction}\n\n--- TEXT ---\n{original}"}],
            max_tokens=4000, user_id=user.id)
        if rewritten is None:
            raise PreEffectRefusal(
                503, "No model is configured. Link a provider model "
                     "first, then try the rewrite again.")
        rewritten = rewritten.strip()
        if not rewritten:
            raise HTTPException(
                status_code=422, detail="The rewrite came back empty; the note was not changed.")
        applied = False
        note = _note_out(row, with_links=True)
        if payload.apply:
            note = await _apply(rewritten, spent=True)
            applied = True
        shown_once.update({"original": original,
                           "rewritten": rewritten, "note": note})
        return {"note_id": row.id, "style": payload.style,
                "original": original, "rewritten": rewritten,
                "applied": applied, "note": note}

    from backend.llm import default_model_id  # noqa: PLC0415

    return await run_create_once(
        user.id, scope=f"notebook-note-rewrite-{note_id}",
        label="note rewrite", kind="notebook",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200, text=original,
        model_id=await default_model_id(db, user_id=user.id),
        output_tokens=4000)


class FromChatIn(KeyedIn):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    chat_id: str = Field(min_length=1, max_length=64)
    message_id: str | None = None


@router.post("/notebooks/{nb_id}/notes/from-chat", status_code=201)
async def note_from_chat(
    nb_id: str, payload: FromChatIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Save a chat message as a note. message_id picks one message;
    without it, the chat's latest message is used. 404 when the chat
    or the message is not found.

    P45-AUTO-AGENT: one claimed intent per save; the 404s are
    pre-effect and burn no intent, and the exact message text
    rides shown_once so the stored replay stays scrubbed."""
    notebook = await _get_notebook(db, user.id, nb_id)
    chat = await db.scalar(select(Chat).where(Chat.id == payload.chat_id, visible_chat_scope(user.id)))
    if chat is None:
        raise HTTPException(status_code=404, detail="That chat could not be found. It may have been deleted.")  # P51B114-F
    if payload.message_id:
        message = await db.get(Message, payload.message_id)
        if message is None or message.chat_id != chat.id:
            raise HTTPException(status_code=404, detail="That message is not in this chat. Choose a message from this chat.")  # P51B114-F
    else:
        rows = (await db.execute(
            select(Message).where(Message.chat_id == chat.id)
            .order_by(desc(Message.created_at), desc(Message.id)).limit(1)
        )).scalars().all()
        if not rows:
            raise HTTPException(status_code=404, detail="That chat has no messages yet. Send a message first, then save it as a note.")  # P51B114-F
        message = rows[0]
    shown_once: dict = {}

    async def _produce():
        row = NotebookNote(
            id=_new_id("nbn"), notebook_id=notebook.id, user_id=user.id,
            title=chat.title or "Chat note",
            content=message.content or "",
            source_chat_id=chat.id, source_message_id=message.id)
        db.add(row)
        await db.commit()
        await db.refresh(row)
        await _rebuild_note_index(db, notebook.id)
        out = _note_out(row, with_links=True)
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"notebook-note-from-chat-{nb_id}",
        label="note", kind="notebook",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once)


@router.get("/notebooks/{nb_id}/notes/{note_id}/backlinks")
async def get_note_backlinks(
    nb_id: str, note_id: str,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Notes linking to this note — an index lookup, not a scan.

    Falls back to the content scan only when the index has no rows
    for the notebook (notes written before indexing existed)."""
    notebook = await _get_notebook(db, user.id, nb_id)
    target = await _get_note(db, user.id, nb_id, note_id)
    idx_rows = (await db.execute(
        select(NoteLinkIndex).where(
            NoteLinkIndex.notebook_id == notebook.id,
            NoteLinkIndex.target_note_id == target.id)
    )).scalars().all()
    if idx_rows:
        ids = {r.source_note_id for r in idx_rows}
        # FIX21-SEC: scope to this notebook and owner — fetching by
        # id alone would surface another notebook's note if an index
        # row ever pointed outside it.
        rows = (await db.execute(
            select(NotebookNote).where(
                NotebookNote.id.in_(ids),
                NotebookNote.notebook_id == notebook.id,
                NotebookNote.user_id == user.id)
            .order_by(NotebookNote.created_at, NotebookNote.id)
        )).scalars().all()
        return {"note_id": target.id, "title": target.title,
                "backlinks": [_note_out(r, with_links=True) for r in rows],
                "via": "index"}
    rows = (await db.execute(
        select(NotebookNote).where(NotebookNote.notebook_id == notebook.id,
                                   NotebookNote.id != target.id)
        .order_by(NotebookNote.created_at, NotebookNote.id)
    )).scalars().all()
    linking = [r for r in rows if target.title in parse_wiki_links(r.content)]
    return {"note_id": target.id, "title": target.title,
            "backlinks": [_note_out(r, with_links=True) for r in linking],
            "via": "scan"}


def _rename_preview_payload(rename_result: dict | None,
                            rows: list, old_title: str,
                            dangling: list[dict]) -> dict:
    """The rename plan for ``?preview=true`` (P3-18): updates with
    per-note occurrence counts + dangling references. Pure — no writes."""
    updates = []
    if rename_result:
        by_title = {r.id: r.title for r in rows}
        for upd in rename_result["updates"]:
            updates.append({
                "note_id": upd["note_id"],
                "title": by_title.get(upd["note_id"], ""),
                "occurrences": count_title_links(upd["old_content"], old_title)})
    return {"preview": True,
            "renamed": rename_result["renamed"] if rename_result else None,
            "updates": updates, "updates_count": len(updates),
            "dangling": dangling,
            "total_references": len(updates) + len(dangling)}


def _enforce_guarded_write(payload: NoteUpdateIn, target_id: str,
                           rename_result: dict | None) -> None:
    """Guarded-write budget check (P3-18, D-P318-7). Raises 409 with
    the mismatch detail when the actual touch set / block count does
    not fit the declared budget; returns silently when it fits (or
    when no guarded-write fields were sent at all)."""
    guarded = [payload.declared_touch_note_ids, payload.max_documents,
               payload.max_blocks]
    if all(v is None for v in guarded):
        return
    if any(v is None for v in guarded):
        raise HTTPException(
            status_code=422,
            detail="That careful save was not complete, so "
                   "nothing was saved. Reload the note and "
                   "save again.")  # P51B114-F
    actual_ids = {target_id}
    if rename_result:
        actual_ids |= {u["note_id"] for u in rename_result["updates"]}
    actual_blocks = (count_content_blocks(payload.content)
                     if payload.content is not None else 0)
    if rename_result:
        actual_blocks += len(rename_result["updates"])
    check = check_touch_budget(payload.declared_touch_note_ids,
                               actual_ids, payload.max_documents,
                               actual_blocks, payload.max_blocks)
    if not check["ok"]:
        raise HTTPException(status_code=409, detail={
            "error": "That careful save did not match what was "
                      "planned, so nothing was saved. Reload "
                      "the note and save again.",  # P51B114-F
            "reason": check["reason"],
            "declared": sorted(payload.declared_touch_note_ids),
            "actual": sorted(actual_ids),
            "missing": check["missing"],
            "unexpected": check["unexpected"],
            "actual_blocks": actual_blocks,
            "max_documents": payload.max_documents,
            "max_blocks": payload.max_blocks})


class NoteUpdateIn(BaseModel):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = None
    # P3-18 guarded write (D-P318-7): all three required together.
    # The actual touch set must EQUAL declared_touch_note_ids, and
    # |actual| <= max_documents, blocks <= max_blocks, else 409 and
    # nothing is written. Blocks = content paragraphs + 1 per
    # rewritten backlink note.
    # P50-AUTO CAS: when given, the save only lands if the
    # note still carries this title/content; a concurrent save
    # wins and this one answers a plain 409 (no silent
    # last-writer-wins overwrite of newer work).
    expected_title: str | None = None
    expected_content: str | None = None
    declared_touch_note_ids: list[str] | None = None
    max_documents: int | None = Field(default=None, ge=1)
    max_blocks: int | None = Field(default=None, ge=0)


@router.put("/notebooks/{nb_id}/notes/{note_id}")
async def update_notebook_note(  # noqa: PLR0913 — FastAPI route: path + body + deps
    nb_id: str, note_id: str, payload: NoteUpdateIn,
    *, preview: bool = Query(default=False),
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Update a note. A title change renames through
    rename_note_propagate: every linking doc's [[Old Title]] is
    rewritten to [[New Title]] (piped display text preserved), so
    renames never silently orphan links.

    P3-18: ``?preview=true`` returns the rename plan (updates with
    per-note occurrence counts + ``dangling`` references the rewriter
    would miss) and writes nothing. Guarded-write fields abort with
    409 and nothing written when the actual touch set / block count
    does not fit the declared budget (exact-match touch set, see
    ``check_touch_budget``). All writes commit once, so a failure
    before commit leaves zero notes changed (D-P318-6)."""
    # P50-AUTO: serialise under the mutation lock with a fresh
    # snapshot, so the expected-title/content check and the
    # write (incl. rename propagation) are one critical section
    # — 4 concurrent same-expected saves land exactly one.
    # FIX21-BACKEND: a blank rename also rewrote every [[link]]
    # to the blank title. Refuse before touching anything.
    if payload.title is not None and not payload.title.strip():
        raise HTTPException(status_code=422,
                            detail="Enter a note title.")
    user_id = user.id
    async with _NOTEBOOK_MUTATION_LOCK:
        await db.rollback()
        notebook = await _get_notebook(db, user_id, nb_id)
        target = await _get_note(db, user_id, nb_id, note_id)
        if (payload.expected_title is not None
                and payload.expected_title != target.title) or (
                payload.expected_content is not None
                and payload.expected_content != (target.content or "")):
            raise HTTPException(
                status_code=409,
                detail="This note changed while you were saving — "
                       "reload it and save again.")
        rows = (await db.execute(
            select(NotebookNote).where(NotebookNote.notebook_id == notebook.id)
            .order_by(NotebookNote.created_at, NotebookNote.id)
        )).scalars().all()
        by_id = {r.id: r for r in rows}
        note_dicts = [{"id": r.id, "title": r.title, "content": r.content or ""}
                      for r in rows]
        rename_result = None
        dangling_before: list[dict] = []
        if payload.title is not None and payload.title != target.title:
            rename_result = rename_note_propagate(note_dicts, target.id,
                                                 payload.title)
            if "error" in rename_result:
                raise HTTPException(status_code=404, detail=rename_result["error"])
            dangling_before = find_unrewritten_references(note_dicts, target.title)
        if preview:
            return _rename_preview_payload(rename_result, rows, target.title,
                                           dangling_before)
        _enforce_guarded_write(payload, target.id, rename_result)
        updates_applied = 0
        if rename_result:
            for upd in rename_result["updates"]:
                by_id[upd["note_id"]].content = upd["new_content"]
                updates_applied += 1
            target.title = payload.title
        if payload.content is not None:
            target.content = payload.content
        await db.commit()
        await db.refresh(target)
        await _rebuild_note_index(db, notebook.id)
        dangling_after: list[dict] = []
        if rename_result:
            updated_dicts = [
                {"id": r.id, "title": (payload.title if r.id == target.id else r.title),
                 "content": (by_id[r.id].content or "")} for r in rows]
            dangling_after = find_unrewritten_references(
                updated_dicts, rename_result["renamed"]["old_title"])
        return {"note": _note_out(target, with_links=True),
                "links_rewritten_in": updates_applied,
                "dangling_after_rename": dangling_after}


def _already_extracted(result: dict, new_title: str) -> bool:
    """P45-AUTO-AGENT: a successful extract leaves the header
    with a [[NewTitle]] stub, so re-extracting the same section
    would otherwise split the stub into another note forever.
    The conditional transition refuses that state plainly."""
    body = result["new_note_content"]
    prefix = f"# {new_title}\n\n"
    if body.startswith(prefix):
        body = body[len(prefix):]
    return body.strip() == f"[[{new_title}]]"


class ExtractSectionIn(KeyedIn):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    header_title: str = Field(min_length=1)
    new_title: str = Field(min_length=1, max_length=200)
    # P3-18 (D-P318-5): preview returns the computed result without
    # writing anything.
    preview: StrictBool = False


@router.post("/notebooks/{nb_id}/notes/{note_id}/extract-section",
             status_code=201)
async def extract_note_section(
    nb_id: str, note_id: str, payload: ExtractSectionIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Extract a section into a new note (iwe's extract op): the new
    note gets the section subtree; the source keeps the header with a
    [[NewTitle]] link in place of the body. Missing or ambiguous
    header -> 422, never a partial rewrite.

    P45-AUTO-AGENT: one claimed intent per extract, and the
    split is conditional — produce re-reads the source inside
    the mutation lock, so concurrent extracts of the same
    section from different intents split it exactly once and
    the losers get the plain 422 (their intents are released,
    not burned). Preview writes nothing and burns no intent.
    The header check deliberately runs inside produce, not
    before the claim: a successful extract removes the section,
    so a pre-claim check would 422 the replay of the very
    intent that succeeded."""
    await _get_notebook(db, user.id, nb_id)
    target = await _get_note(db, user.id, nb_id, note_id)
    if payload.preview:
        result = extract_section(target.content or "",
                                 payload.header_title,
                                 payload.new_title)
        if "error" in result:
            raise HTTPException(status_code=422, detail=result["error"])
        if _already_extracted(result, payload.new_title):
            raise HTTPException(
                status_code=422,
                detail="That section was already moved into its "
                       "own note.")  # P51B114-F
        return JSONResponse(status_code=200, content={
            "preview": True,
            "new_note_title": result["new_note_title"],
            "new_note_content": result["new_note_content"],
            "updated_source_content": result["updated_source_content"],
            "blocks_moved": count_content_blocks(
                result["new_note_content"])})
    # Captured as a plain string: the produce rollback
    # expires ORM objects, and touching user.id after it
    # would lazy-load outside the greenlet.
    user_id = user.id
    shown_once: dict = {}

    async def _produce():
        async with _NOTEBOOK_MUTATION_LOCK:
            # Fresh snapshot + re-read: refresh() inside the
            # pre-claim read transaction cannot see a concurrent
            # winner's commit, so every twin used to split the
            # section again.
            await db.rollback()
            fresh = await db.get(NotebookNote, note_id)
            if fresh is None or fresh.user_id != user_id \
                    or fresh.notebook_id != nb_id:
                raise PreEffectRefusal(404, "That notebook note could not be found. It may have been deleted.")  # P51B114-F
            result = extract_section(fresh.content or "",
                                     payload.header_title,
                                     payload.new_title)
            if "error" in result:
                raise PreEffectRefusal(422, result["error"])
            if _already_extracted(result, payload.new_title):
                raise PreEffectRefusal(
                    422, "That section was already moved into its "
                         "own note.")  # P51B114-F
            fresh.content = result["updated_source_content"]
            row = NotebookNote(id=_new_id("nbn"),
                               notebook_id=nb_id,
                               user_id=user_id,
                               title=payload.new_title,
                               content=result["new_note_content"])
            db.add(row)
            await db.commit()
            await db.refresh(row)
            await db.refresh(fresh)
            await _rebuild_note_index(db, nb_id)
            out = {"source": _note_out(fresh, with_links=True),
                   "note": _note_out(row, with_links=True)}
            shown_once.update(out)
            return out

    return await run_create_once(
        user_id, scope=f"notebook-extract-{note_id}",
        label="extract", kind="notebook",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once)


@router.get("/notebooks/{nb_id}/notes/{note_id}/expand")
async def expand_note_graph(
    nb_id: str, note_id: str, depth: int = Query(default=2, ge=1, le=4),
    max_tokens: int = Query(default=4000, ge=100, le=20000),
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Token-budgeted graph-expansion retrieval from a seed note:
    seeds expand along links + backlinks to ``depth`` levels;
    periphery is trimmed first, seeds are never trimmed."""
    notebook = await _get_notebook(db, user.id, nb_id)
    await _get_note(db, user.id, nb_id, note_id)
    # FIX50-D: light columns first (id/title/content-length);
    # every note in the notebook was hauled whole (200 x 20 KB
    # in the bench: ~4.5 MB peak) although graph order + token
    # trimming need only lengths, and trimmed-away periphery is
    # never shipped. Content is fetched in one query only for
    # the surviving documents. Payload identical.
    rows = (await db.execute(
        select(NotebookNote.id, NotebookNote.title,
               func.length(func.coalesce(NotebookNote.content, ""))
               .label("content_len"))
        .where(NotebookNote.notebook_id == notebook.id))).all()
    idx = (await db.execute(
        select(NoteLinkIndex.source_note_id,
               NoteLinkIndex.target_note_id)
        .where(NoteLinkIndex.notebook_id == notebook.id))).all()
    expanded = expand_retrieval(
        {r.id: {"id": r.id, "title": r.title,
                "content_len": int(r.content_len or 0)}
         for r in rows},
        [{"source_note_id": r.source_note_id,
          "target_note_id": r.target_note_id} for r in idx],
        seeds=[note_id], depth=depth, max_tokens=max_tokens)
    wanted = [doc["note_id"] for doc in expanded["documents"]]
    if wanted:
        contents = dict((await db.execute(
            select(NotebookNote.id, NotebookNote.content)
            .where(NotebookNote.id.in_(wanted),
                   NotebookNote.notebook_id == notebook.id))).all())
        for doc in expanded["documents"]:
            doc["content"] = contents.get(doc["note_id"]) or ""
    return expanded


# --------------------------------------------------------------- transforms

class TransformIn(KeyedIn):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1)
    source_ids: list[str] | None = None


async def _execute_transform(  # noqa: PLR0913 — shared transform runner: db + identity + name/prompt + sources
    db: AsyncSession, user_id: str, notebook: Notebook,
    name: str, prompt: str, *, source_ids: list[str] | None,
) -> tuple[NotebookTransform, NotebookNote]:
    """P3-28 (#31 open-notebook, ADAPT): shared transform execution
    for the ad-hoc ``POST /transforms`` and the one-click
    saved-transform run. Renders prompt + selected source texts
    through the default model and stores the output as a transform
    AND as a note (never ephemeral), plus one insight row per source.
    No model -> 503, never fake output. Callers commit."""
    entries = await _context_entries(db, user_id, notebook, q="",
                                     source_ids=source_ids)
    blocks = []
    for entry in entries:
        if entry.get("text"):
            label = entry.get("ref", entry.get("kind", "source"))
            blocks.append(f"[{entry['kind']}: {label}]\n{entry['text']}")
    context = "\n\n".join(blocks) if blocks else "(no source texts available)"
    try:
        output = await extract_llm.complete_text(
            db,
            [{"role": "user",
              "content": f"{prompt}\n\n--- SOURCES ---\n{context}"}],
            max_tokens=4000,
            user_id=user_id,
        )
    except Exception as exc:  # noqa: BLE001 — provider failure is a 503
        from backend.contracts import redact_error_message  # noqa: PLC0415
        from backend.run_history import scrub_replay_value  # noqa: PLC0415

        raise HTTPException(
            status_code=503,
            detail="No transform available: model call failed ("
                   + scrub_replay_value(redact_error_message(str(exc)))
                   + ")") from exc
    if output is None:
        # Pre-effect (P41): no spend, intent released.
        raise PreEffectRefusal(
            503, "No model is configured, so transforms are unavailable.")
    if not output.strip():
        raise HTTPException(
            status_code=503,
            detail="The transform came back empty; nothing was saved.")
    transform = NotebookTransform(
        id=_new_id("nbt"), notebook_id=notebook.id, user_id=user_id,
        name=name, prompt=prompt, output=output,
        source_ids=json.dumps(source_ids or []))
    db.add(transform)
    note = NotebookNote(
        id=_new_id("nbn"), notebook_id=notebook.id, user_id=user_id,
        title=name, content=output)
    db.add(note)
    # Insight rows: the transform output is also recorded per
    # source, so it can be promoted to a note independently of the
    # transform's own note (insight != note).
    insight_source_ids = source_ids or [e.get("source_id") for e in entries if e.get("source_id")]
    if insight_source_ids:
        for sid in insight_source_ids:
            db.add(NotebookInsight(
                id=_new_id("nbi"), notebook_id=notebook.id, user_id=user_id,
                source_id=sid, transform_name=name, content=output))
    else:
        db.add(NotebookInsight(
            id=_new_id("nbi"), notebook_id=notebook.id, user_id=user_id,
            source_id=None, transform_name=name, content=output))
    await db.flush()
    return transform, note


@router.post("/notebooks/{nb_id}/transforms", status_code=201)
async def run_notebook_transform(
    nb_id: str, payload: TransformIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Render prompt + selected source texts through the default model.
    Stores the output as a transform AND as a note (never ephemeral).
    No model -> 503, never fake output.

    P41-AUTO-AGENT: one spend + one transform/note/insight set per
    intent, budget-reserved before the claim (corrupt caps fail
    closed); exact output rides shown-once to the winner."""
    notebook = await _get_notebook(db, user.id, nb_id)
    shown_once: dict = {}

    async def _produce():
        transform, note = await _execute_transform(
            db, user.id, notebook, payload.name, payload.prompt,
            source_ids=payload.source_ids)
        await db.commit()
        await db.refresh(transform)
        await db.refresh(note)
        await _rebuild_note_index(db, notebook.id)
        out = {"transform": _transform_out(transform),
               "note": _note_out(note, with_links=True)}
        shown_once.update(out)
        return out

    from backend.llm import default_model_id  # noqa: PLC0415

    return await run_create_once(
        user.id, scope=f"notebook-transform-{nb_id}",
        label="transform", kind="notebook",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, text=payload.prompt,
        model_id=await default_model_id(db, user_id=user.id),
        output_tokens=4000)


@router.get("/notebooks/{nb_id}/transforms")
async def list_notebook_transforms(
    nb_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    notebook = await _get_notebook(db, user.id, nb_id)
    # FIX34-D: light list — the notebook screen shows name +
    # output[:200] and never reads prompt/source_ids; hauling
    # every transform whole (200 rows = 1.4 MB payload in the
    # bench) was pure waste. prompt/source_ids are omitted, not
    # emptied; output is the 200-char preview with
    # output_truncated saying when it is not the whole output.
    rows = (await db.execute(
        select(NotebookTransform.id, NotebookTransform.notebook_id,
               NotebookTransform.name,
               func.substr(NotebookTransform.output, 1, 200)
               .label("output"),
               (func.length(func.coalesce(NotebookTransform.output, ""))
                > 200).label("output_truncated"),
               NotebookTransform.created_at)
        .where(NotebookTransform.notebook_id == notebook.id)
        .order_by(desc(NotebookTransform.created_at), desc(NotebookTransform.id))
    )).all()
    return {"transforms": [{
        "id": r.id, "notebook_id": r.notebook_id, "name": r.name,
        "output": r.output or "",
        "output_truncated": bool(r.output_truncated),
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


# ------------------------------------------------- built-in transform library
# P3-28 (#31 open-notebook, ADAPT): named, reusable content
# transformations (summarise, timeline, FAQ, key claims, plus the
# P8-DESIGN-1 studio outputs: study guide, flashcards, quiz, briefing,
# mind-map outline, data table) as
# prompt templates. Seeded into the notebook's own saved transforms
# on demand — the library itself stores no rows, so a notebook that
# never seeds it gains nothing, and seeding twice is a no-op.
BUILTIN_TRANSFORMS: tuple[dict[str, str], ...] = (
    {"key": "summarise",
     "name": "Summarise",
     "prompt": "Summarise the sources below. Lead with the main point in "
               "one paragraph, then list the supporting points as bullets. "
               "Do not add facts that are not in the sources."},
    {"key": "timeline",
     "name": "Extract timeline",
     "prompt": "Extract a timeline from the sources below. List events in "
               "chronological order with their dates (or 'undated' when no "
               "date is given), one event per line. Do not invent dates."},
    {"key": "faq",
     "name": "FAQ",
     "prompt": "Write a short FAQ from the sources below: the questions a "
               "reader would ask, each with a concise answer grounded in "
               "the sources. Do not add facts that are not in the sources."},
    {"key": "key-claims",
     "name": "Key claims",
     "prompt": "List the key claims made in the sources below, one per "
               "line, each followed by the evidence the source gives for "
               "it. Flag any claim the sources do not support."},
    {"key": "study-guide",
     "name": "Study guide",
     "prompt": "Write a study guide from the sources below: the main "
               "topics in order, the key points under each, and the terms "
               "a learner must know with a one-line meaning each. Use "
               "only facts from the sources."},
    {"key": "flashcards",
     "name": "Flashcards",
     "prompt": "Make flashcards from the sources below. One card per "
               "block, formatted exactly as 'Q: <question>' then "
               "'A: <short answer>'. Cover the important facts only; "
               "do not invent facts."},
    {"key": "quiz",
     "name": "Quiz",
     "prompt": "Write a short quiz from the sources below: numbered "
               "questions first, then an 'Answers' section at the end. "
               "Every answer must be supported by the sources."},
    {"key": "briefing",
     "name": "Briefing",
     "prompt": "Write a briefing document from the sources below: "
               "purpose in one sentence, what matters most, risks or "
               "open questions, and suggested next steps. Ground every "
               "claim in the sources and flag anything unsupported."},
    {"key": "mind-map",
     "name": "Mind map outline",
     "prompt": "Turn the sources below into a mind-map outline: one "
               "central topic line, then indented branches and "
               "sub-branches as a markdown list. Keep labels short and "
               "use only concepts from the sources."},
    {"key": "data-table",
     "name": "Data table",
     "prompt": "Extract the structured facts from the sources below "
               "into a markdown table with clear column headings. Leave "
               "a cell empty rather than guessing a value."},
)


@router.get("/notebooks/{nb_id}/transform-library")
async def list_transform_library(
    nb_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """List the built-in transforms with whether each is already saved
    in this notebook (matched by name)."""
    notebook = await _get_notebook(db, user.id, nb_id)
    saved = (await db.execute(
        select(NotebookSavedTransform.name).where(
            NotebookSavedTransform.notebook_id == notebook.id)
    )).scalars().all()
    saved_names = set(saved)
    return {"transforms": [
        {"key": item["key"], "name": item["name"],
         "prompt": item["prompt"], "saved": item["name"] in saved_names}
        for item in BUILTIN_TRANSFORMS
    ]}


@router.post("/notebooks/{nb_id}/transform-library/seed", status_code=201)
async def seed_transform_library(
    nb_id: str, payload: KeyedIn | None = None,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Seed the missing built-in transforms as saved transforms for
    this notebook. Idempotent by name: re-seeding creates nothing and
    returns the same rows with ``created: []``.

    P45-AUTO-AGENT: the by-name check-then-insert runs inside
    the mutation lock (concurrent seeds from different intents
    used to duplicate every built-in), and one claimed intent
    replays its original created list. Body optional."""
    await _get_notebook(db, user.id, nb_id)
    # Captured as a plain string: the produce rollback
    # expires ORM objects, and touching user.id after it
    # would lazy-load outside the greenlet.
    user_id = user.id
    shown_once: dict = {}

    async def _produce():
        async with _NOTEBOOK_MUTATION_LOCK:
            await db.rollback()  # fresh snapshot, see source add
            notebook_row = await db.get(Notebook, nb_id)
            if notebook_row is None or notebook_row.user_id != user_id:
                raise PreEffectRefusal(404, "That notebook could not be found. It may have been deleted.")  # P51B114-F
            existing = (await db.execute(
                select(NotebookSavedTransform).where(
                    NotebookSavedTransform.notebook_id == nb_id)
            )).scalars().all()
            by_name = {row.name: row for row in existing}
            created: list[NotebookSavedTransform] = []
            for item in BUILTIN_TRANSFORMS:
                if item["name"] in by_name:
                    continue
                row = NotebookSavedTransform(
                    id=_new_id("nbt"), notebook_id=nb_id,
                    user_id=user_id, name=item["name"],
                    prompt=item["prompt"], apply_default=False)
                db.add(row)
                created.append(row)
            if created:
                await db.commit()
                for row in created:
                    await db.refresh(row)
            rows = (await db.execute(
                select(NotebookSavedTransform).where(
                    NotebookSavedTransform.notebook_id == nb_id,
                    NotebookSavedTransform.name.in_(
                        [i["name"] for i in BUILTIN_TRANSFORMS]))
                .order_by(NotebookSavedTransform.created_at,
                          NotebookSavedTransform.id)
            )).scalars().all()
            out = {"saved_transforms":
                   [_saved_transform_out(r) for r in rows],
                   "created": [_saved_transform_out(r) for r in created]}
            shown_once.update(out)
            return out

    return await run_create_once(
        user_id, scope=f"notebook-seed-{nb_id}",
        label="transform library seed", kind="notebook",
        key=payload.idempotency_key if payload else None,
        produce=_produce, shown_once=shown_once)


class RunSavedTransformIn(KeyedIn):
    # RAI-E: unknown/misspelt details refuse plainly.
    model_config = ConfigDict(extra="forbid")

    source_ids: list[str] | None = None


@router.post("/notebooks/{nb_id}/saved-transforms/{transform_id}/run", status_code=201)
async def run_saved_transform(
    nb_id: str, transform_id: str, payload: RunSavedTransformIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """One-click run of a saved transform over ``source_ids`` (or all
    non-excluded sources when omitted). Same storage and 503 contract
    as the ad-hoc transform run: transform + note + insight rows.
    P41-AUTO-AGENT: exactly-once + budget, scope carries the
    transform id; missing transform refuses pre-claim."""
    notebook = await _get_notebook(db, user.id, nb_id)
    saved = await db.get(NotebookSavedTransform, transform_id)
    if saved is None or saved.notebook_id != notebook.id:
        raise HTTPException(status_code=404, detail="That saved transform could not be found. It may have been deleted.")  # P51B114-F
    shown_once: dict = {}

    async def _produce():
        transform, note = await _execute_transform(
            db, user.id, notebook, saved.name, saved.prompt,
            source_ids=payload.source_ids)
        await db.commit()
        await db.refresh(transform)
        await db.refresh(note)
        await _rebuild_note_index(db, notebook.id)
        out = {"transform": _transform_out(transform),
               "note": _note_out(note, with_links=True)}
        shown_once.update(out)
        return out

    from backend.llm import default_model_id  # noqa: PLC0415

    return await run_create_once(
        user.id, scope=f"notebook-saved-transform-{transform_id}",
        label="transform", kind="notebook",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, text=saved.prompt,
        model_id=await default_model_id(db, user_id=user.id),
        output_tokens=4000)
