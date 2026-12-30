"""project_access.py — light project helpers (P35-PERF).

Eager ``chats_routes``/``chat_stream_routes`` need the project
ownership/lock/excerpt/memory helpers for chat context; the rest of
``api_routes/projects_routes`` (27 routes) registers lazily. These
helpers therefore live here (the Q3/P32/P33 light-helper precedent:
``backend.agent_access``, ``backend.artifact_staging``,
``backend.file_preview``); ``projects_routes`` re-exports them so
existing importers keep the identical objects.

P35-STRESS adds ``lock_project_row``: the editor path of
``PUT /projects/{id}`` checked ``expected_settings_revision`` and
wrote without taking the project row lock the owner path takes, so
a concurrent owner/editor pair could both pass the revision check
and silently overwrite each other.
"""
from __future__ import annotations

import json
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .artifact_staging import current_artifact_text
from .models import (
    Artifact,
    Chat,
    Notebook,
    NotebookNote,
    NotebookSource,
    Project,
    ProjectDocument,
    ProjectFile,
    ProjectMember,
    ProjectNote,
    ProjectWebpage,
    UploadedFile,
)
from .schemas import ProjectSourceIn

MAX_PROJECT_SNAPSHOT_BYTES = 32 * 1024 * 1024


async def _owned_project(db: AsyncSession, project_id: str, user_id: str) -> Project:
    project = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user_id))
    if project is None:
        raise HTTPException(status_code=404, detail="That project could not be found. It may have been deleted.")
    return project


async def _member_role(db: AsyncSession, project_id: str, user_id: str) -> str | None:
    """The caller's membership role on a project, or None (SG-0732)."""
    row = await db.scalar(select(ProjectMember.role).where(
        ProjectMember.project_id == project_id, ProjectMember.user_id == user_id))
    return row


async def _readable_project(db: AsyncSession, project_id: str, user_id: str) -> tuple[Project, str]:
    """Return (project, role) for the owner ("owner") or a member.

    Membership grants access, never ownership (D-WF2-10): the owner
    stays the single owner and revocation is checked per request.
    Anyone else gets the same 404 as a missing project.
    """
    project = await db.scalar(select(Project).where(Project.id == project_id))
    if project is None:
        raise HTTPException(status_code=404, detail="That project could not be found. It may have been deleted.")
    if project.user_id == user_id:
        return project, "owner"
    role = await _member_role(db, project_id, user_id)
    if role is None:
        raise HTTPException(status_code=404, detail="That project could not be found. It may have been deleted.")
    return project, role


async def lock_owned_project(db: AsyncSession, project_id: str, user_id: str) -> None:
    """Acquire a project write lock before inspecting or changing its scoped data."""
    owned = await db.execute(update(Project).where(
        Project.id == project_id, Project.user_id == user_id,
    ).values(name=Project.name))
    if owned.rowcount != 1:
        raise HTTPException(status_code=404, detail="That project could not be found. It may have been deleted.")


async def read_project_excerpt(db: AsyncSession, source: ProjectSourceIn, user_id: str) -> dict[str, str]:
    """Read one explicitly selected source from its owning project's current links."""
    project_id = source.project_id
    await _owned_project(db, project_id, user_id)
    if source.kind == "files":
        query = (select(UploadedFile.filename.label("title"), UploadedFile.extracted_text.label("text"))
                 .join(ProjectFile, ProjectFile.file_id == UploadedFile.id)
                 .where(ProjectFile.project_id == project_id, UploadedFile.id == source.id, UploadedFile.visible_to(user_id)))
    elif source.kind == "documents":
        query = (_project_documents(project_id, user_id).where(Artifact.id == source.id)
                 .add_columns(current_artifact_text().label("text")))
    elif source.kind == "notes":
        query = (_project_notes(project_id, user_id).where(NotebookNote.id == source.id)
                 .add_columns(NotebookNote.content.label("text")))
    else:
        query = (_project_webpages(project_id, user_id).where(NotebookSource.id == source.id)
                 .add_columns(NotebookSource.ref.label("title"), UploadedFile.extracted_text.label("text")))
    row = (await db.execute(query)).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail={
            "code": "project_source_unavailable", "message": "This source is no longer linked to the project. Select another source.",
        })
    excerpt = (row["text"] or "").strip()[:2_000]
    if not excerpt:
        raise HTTPException(status_code=422, detail={
            "code": "project_source_unavailable", "message": "This source has no saved text. Select another source.",
        })
    return {"title": row["title"], "excerpt": excerpt}


async def read_project_memory(db: AsyncSession, project: Project, chat_id: str) -> dict:
    context = {"saved": project.memory} if project.memory else {}
    if project.use_conversation_memory:
        summaries = list(await db.scalars(select(func.substr(Chat.summary, 1, 500)).where(
            Chat.project_id == project.id, Chat.id != chat_id, Chat.archived_at.is_(None),
            Chat.use_saved_memory.is_(True),
            Chat.summary.is_not(None), func.length(func.trim(Chat.summary)) > 0,
        ).order_by(Chat.updated_at.desc(), Chat.id).limit(2)))
        if summaries:
            context["conversation_summaries"] = summaries
    return context


def project_context_revision(project: Project | None) -> str | None:
    if project is None:
        return None
    context = (project.id, project.instructions, project.memory, project.use_conversation_memory, project.allow_model_tools)
    return sha256(json.dumps(context, ensure_ascii=False).encode("utf-8")).hexdigest()


def _project_documents(project_id: str, user_id: str):
    return (select(Artifact.id, Artifact.title)
            .join(ProjectDocument, ProjectDocument.artifact_id == Artifact.id)
            .where(ProjectDocument.project_id == project_id, Artifact.user_id == user_id, Artifact.type == "doc")
            .order_by(Artifact.updated_at.desc(), Artifact.id))


def _owned_note_summaries(user_id: str):
    return (select(NotebookNote.id, NotebookNote.title, NotebookNote.notebook_id, Notebook.name.label("notebook"))
            .join(Notebook, NotebookNote.notebook_id == Notebook.id)
            .where(NotebookNote.user_id == user_id, Notebook.user_id == user_id)
            .order_by(NotebookNote.created_at.desc(), NotebookNote.id))


def _project_notes(project_id: str, user_id: str):
    return (_owned_note_summaries(user_id).join(ProjectNote, ProjectNote.note_id == NotebookNote.id)
            .where(ProjectNote.project_id == project_id))


def _owned_webpages(user_id: str):
    return (select(NotebookSource.id, NotebookSource.ref.label("url"), Notebook.name.label("notebook"),
                   UploadedFile.id.label("file_id"), UploadedFile.filename)
            .join(Notebook, NotebookSource.notebook_id == Notebook.id)
            .join(UploadedFile, NotebookSource.file_id == UploadedFile.id)
            .where(NotebookSource.kind == "url", NotebookSource.user_id == user_id, Notebook.user_id == user_id,
                   UploadedFile.visible_to(user_id))
            .order_by(NotebookSource.created_at.desc(), NotebookSource.id))


def _project_webpages(project_id: str, user_id: str):
    return (_owned_webpages(user_id).join(ProjectWebpage, ProjectWebpage.source_id == NotebookSource.id)
            .where(ProjectWebpage.project_id == project_id))

async def lock_project_row(db: AsyncSession, project_id: str) -> None:
    """Acquire the project write lock without an ownership check.

    P35-STRESS: same no-op UPDATE as ``lock_owned_project`` (the
    SQLite write lock serialises writers until commit), for the
    editor-member path of ``PUT /projects/{id}`` — the caller has
    already proven readable access and a non-viewer role, but is
    not the owner, so the owned lock would 404. Callers must
    re-read the project after locking before checking revisions.
    """
    locked = await db.execute(update(Project).where(
        Project.id == project_id,
    ).values(name=Project.name))
    if locked.rowcount != 1:
        raise HTTPException(status_code=404, detail="That project could not be found. It may have been deleted.")
