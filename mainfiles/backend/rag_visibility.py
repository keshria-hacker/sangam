"""RAG-only visibility for uploaded files (SG-0094 / SG-0147 residual split).

Legacy migration Phase 5 left one split open: retrieval still returned
legacy (ownerless) file chunks to any authenticated account, because
every RAG call site pre-filtered with ``UploadedFile.visible_to`` —
which admits an ownerless row to *every* account — and the worst leg,
the global sweep at ``GET /knowledge/retrieve`` (no ``file_ids``
given), needed no relationship to the file at all.

This module is the single place that decides which files' chunks are
retrievable by which account. The rule is RAG-only and deliberately
stricter than list/preview (``visible_to`` is untouched — a legacy
file stays listable and previewable, per the Phase 5
legacy-allowance):

* a file's chunks are retrievable by user U iff ``owner_id == U``, or
  ``owner_id`` is NULL *and* the file is linked to U via one of their
  projects (a ``project_files`` row joining a ``projects`` row with
  ``user_id == U``) or referenced in ``Message.file_ids`` of a chat
  visible to U (``Chat.visible_to(U)``);
* a legacy file with no link to U returns no chunks in RAG, even
  though it stays listable/previewable;
* a file owned by another account returns nothing; a file owned by
  U returns chunks, unchanged;
* ``deletion_pending`` rows are excluded, same as ``visible_to``.

``Message.file_ids`` is a comma-separated string with no FK, so the
chat leg matches with delimiters — ``instr(',' || file_ids || ',',
',' || file_id || ',') > 0`` — never a bare ``LIKE '%id%'``, which
would match a file whose id is a prefix/substring of another id.

No owner metadata is added to Chroma (that would need re-indexing,
a dual-write on claim/adopt, and still could not express
project/chat linkage); the filter lives in the SQL file-selection
step at the four call sites, so the chat-stream and notebook
extracted-text fallbacks — which operate on the same already-selected
file objects — are fixed by the same change, and ``rag.py``'s
``retrieve_*`` signatures are unchanged.

The stricter owner-only variant (no legacy file in RAG at all) was
considered and is NOT adopted — decided 2026-12-04 as part of the
single-owner-legacy decision (migration plan §5): it would cut RAG
for legacy files a user legitimately uses via their own project or
a chat they can see, and under that decision unclaimed rows stay
usable until claimed, so RAG must not require claiming first. The
project/chat link is a positive, auditable relationship the user
already has — the same inference chain adoption uses — not mere
visibility. This owner-or-linked rule is the final RAG rule.
"""
from __future__ import annotations

from typing import Any, Sequence

from sqlalchemy import and_, exists, false, func, literal, or_, select

from .models import Chat, Message, Project, ProjectFile, UploadedFile


def rag_visible_to(user_id: str | None):
    """SQLAlchemy clause: files whose chunks user ``user_id`` may retrieve.

    Owner-owned rows, plus ownerless rows linked to the user via one
    of their projects or via a message attachment in a chat visible
    to them. ``deletion_pending`` rows are never retrievable. A
    ``None`` user id retrieves nothing (no anonymous RAG).
    """
    if not user_id:
        return false()
    project_link = exists(
        select(1)
        .select_from(ProjectFile)
        .join(Project, Project.id == ProjectFile.project_id)
        .where(
            ProjectFile.file_id == UploadedFile.id,
            Project.user_id == user_id,
        )
    )
    chat_link = exists(
        select(1)
        .select_from(Message)
        .join(Chat, Chat.id == Message.chat_id)
        .where(
            Chat.visible_to(user_id),
            func.instr(
                literal(",") + Message.file_ids + literal(","),
                literal(",") + UploadedFile.id + literal(","),
            ) > 0,
        )
    )
    return and_(
        UploadedFile.deletion_pending.is_(False),
        or_(
            UploadedFile.owner_id == user_id,
            and_(UploadedFile.owner_id.is_(None), or_(project_link, chat_link)),
        ),
    )


async def rag_visible_file_ids(
    db: Any,
    user_id: str | None,
    candidate_ids: Sequence[str] | None = None,
    limit: int | None = None,
) -> list[str]:
    """Ids of the files whose chunks ``user_id`` may retrieve.

    ``candidate_ids`` restricts the result to those ids (the
    explicit-``file_ids`` legs); without it, every retrievable file
    is returned, so callers MUST pass ``limit`` for the global sweep
    — the filter is applied *before* the limit, so legacy rows can
    never crowd owned ones out of the sweep.
    """
    stmt = select(UploadedFile.id).where(rag_visible_to(user_id))
    if candidate_ids is not None:
        stmt = stmt.where(UploadedFile.id.in_(list(candidate_ids)))
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(await db.scalars(stmt))
