"""backend/notebook_sources.py — light notebook-source helpers.

Q3-PERF: ``notebook_chat_file_filter`` lived in
``api_routes/notebooks_routes.py``, which the eager chat-stream
routes imported at startup — pinning the whole notebooks route
module (and its registration cost) into cold start. The helper
only needs the NotebookSource model, so it lives here;
``notebooks_routes`` re-exports it and registers lazily.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import NotebookSource


async def notebook_chat_file_filter(
    db: AsyncSession, user_id: str, notebook_id: str,
    excluded_source_ids: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """P3-28 (#31 open-notebook, ADAPT): per-source picker for chat RAG.

    Splits a notebook's RAG-addressable sources into
    ``(included_file_ids, excluded_file_ids)``. File-kind sources
    contribute their ``ref`` (the knowledge file id); url-kind sources
    contribute their ingested ``file_id``. A source lands in the
    excluded set when its ``context_mode`` is ``"excluded"`` or its id
    is in ``excluded_source_ids`` (the chat picker's explicit
    un-checks). Note/chat-kind sources have no Chroma chunks, so they
    contribute nothing here — their exclusion is still honoured by
    notebook retrieve (``_context_entries``). Unknown source ids are
    ignored, never an error; a missing notebook yields ([], []).
    """
    extra = set(excluded_source_ids or [])
    rows = (await db.execute(
        select(NotebookSource).where(
            NotebookSource.user_id == user_id,
            NotebookSource.notebook_id == notebook_id)
        .order_by(NotebookSource.created_at, NotebookSource.id)
    )).scalars().all()
    included: list[str] = []
    excluded: list[str] = []
    for source in rows:
        if source.kind == "file":
            file_id = source.ref
        elif source.kind == "url":
            file_id = source.file_id
        else:
            continue
        if not file_id:
            continue
        if source.context_mode == "excluded" or source.id in extra:
            excluded.append(file_id)
        else:
            included.append(file_id)
    return included, excluded
