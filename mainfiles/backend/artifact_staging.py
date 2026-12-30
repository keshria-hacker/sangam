"""artifact_staging.py — artifact creation/reply-staging helpers.

P32-PERF: these helpers lived in ``api_routes/artifacts_routes.py``,
which eager chats/projects route modules import at startup — that
single import kept all 20 artifact routes (and their pydantic
models) registered at cold start. The helpers now live here, in a
light module with no route registration, so ``artifacts_routes``
can register lazily like the other cold modules. Behaviour is
unchanged: ``artifacts_routes`` re-exports every name, so existing
``from .artifacts_routes import stage_artifact`` callers keep the
identical objects.
"""
import re
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, literal, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .api_routes.common import visible_chat_scope
from .artifact_reproduce import ReproduceManifest
from .models import (
    Artifact,
    ArtifactVersion,
    Chat,
    ChatReplyOrigin,
    Message,
    ProjectSavedReply,
    SavedChatArtifact,
)

_VERSION_ORDER = (
    ArtifactVersion.version.desc(), ArtifactVersion.created_at.desc(), ArtifactVersion.id.desc(),
)
REPLY_DOCUMENT_SLOT = -1


class ArtifactIn(BaseModel):
    title: str

    @field_validator("title", mode="after")
    @classmethod
    def _bound_title(cls, value: str) -> str:
        # FIX21-BACKEND: whitespace-only titles saved blank rows in
        # every artifact list; keep the work, name it plainly.
        value = value.strip() or "Untitled"
        # FIX9-E2E: title is a String(200) column persisted whole
        # (SQLite ignores the width) but was unbounded at the schema,
        # unlike type/language below — a 5,000-char title stored whole
        # and broke list/export surfaces. Truncate rather than reject:
        # agent/chart-generated titles can legitimately run long and
        # the customer must never lose the work over its title.
        return value[:200]

    # P32-PERF/STRESS: type/language are String(16)/String(32)
    # columns persisted whole (SQLite ignores the width); bound
    # them at the schema like ArtifactUpdate already bounds
    # language. Content stays body-cap-bounded (deck/sheet JSON
    # legitimately reaches the large tier).
    type: str = Field(default="doc", max_length=16)  # doc | diagram | code | html
    content: str = ""
    language: str | None = Field(default=None, max_length=32)
    # P3-48: reproduce manifest (prompt/model/seed/params/source
    # version), stored at generation time. Unknown fields stay unknown;
    # an artifact created without one simply has no manifest.
    reproduce: ReproduceManifest | None = None
    # P49-PERF: exactly-once create intent (artifact incl. diagram
    # type). Optional; unkeyed callers keep legacy behaviour. Only
    # POST /artifacts honours it — reply staging ignores the field.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _clean_idempotency_key(cls, value):
        from .run_guardrails import clean_client_idempotency_key  # noqa: PLC0415 — deferred: light startup module (P32-PERF)

        return clean_client_idempotency_key(value)


def _artifact_versions(artifact_id: str):
    return select(ArtifactVersion).where(ArtifactVersion.artifact_id == artifact_id).order_by(
        *_VERSION_ORDER,
    )


def current_artifact_text():
    return (select(ArtifactVersion.content).where(ArtifactVersion.artifact_id == Artifact.id)
            .order_by(*_VERSION_ORDER).limit(1).scalar_subquery())


def stage_artifact(db: AsyncSession, user_id: str, payload: ArtifactIn) -> tuple[Artifact, ArtifactVersion]:
    art = Artifact(
        id=f"art-{uuid.uuid4().hex[:12]}",
        user_id=user_id,
        title=payload.title[:200],
        type=payload.type,
        language=payload.language,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    ver = ArtifactVersion(
        id=f"ver-{uuid.uuid4().hex[:12]}",
        version=1,
        content=payload.content,
        created_at=datetime.now(UTC),
    )
    art.versions.append(ver)
    db.add(art)
    return art, ver


async def locked_reply(db: AsyncSession, chat_id: str, message_id: str, user_id: str,
                       project_id: str | None = None) -> Message:
    scope = [Chat.id == chat_id, visible_chat_scope(user_id)]
    if project_id:
        scope.append(Chat.project_id == project_id)
    locked = await db.execute(update(Chat).where(*scope).values(updated_at=Chat.updated_at))
    if locked.rowcount != 1:
        raise HTTPException(status_code=404, detail="Chat not found")
    message = await db.scalar(select(Message).where(
        Message.chat_id == chat_id, Message.id == message_id, Message.role == "assistant",
    ))
    if message is None:
        raise HTTPException(status_code=404, detail="Reply not found in this conversation")
    return message


async def stage_reply_artifact(db: AsyncSession, message: Message, user_id: str, position: int,
                               payload: ArtifactIn) -> dict[str, str]:
    """Reuse the original revision of a source after the caller locks its chat."""
    linked = await db.get(SavedChatArtifact, (user_id, message.id, position))
    if linked:
        revision = await db.get(ArtifactVersion, linked.revision_id)
        return {"id": revision.artifact_id, "revision_id": revision.id}

    family = visible_reply_family(message.id, user_id)
    revision = await saved_family_version(
        db, family, SavedChatArtifact, user_id, SavedChatArtifact.position == position,
    )
    if revision is None and position == REPLY_DOCUMENT_SLOT:
        # Adopt a previously saved project reply without changing its edits or version history.
        revision = await db.scalar(select(ArtifactVersion)
            .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
            .join(ProjectSavedReply, ProjectSavedReply.artifact_id == Artifact.id)
            .where(ProjectSavedReply.message_id == message.id, Artifact.user_id == user_id)
            .order_by(Artifact.created_at, Artifact.id, ArtifactVersion.version,
                      ArtifactVersion.created_at, ArtifactVersion.id).limit(1))
    if revision is None:
        artifact, revision = stage_artifact(db, user_id, payload)
        artifact_id = artifact.id
    else:
        artifact_id = revision.artifact_id
    await db.flush()
    await db.execute(insert(SavedChatArtifact).from_select(
        ["user_id", "message_id", "position", "revision_id"],
        family.with_only_columns(literal(user_id), Message.id, literal(position), literal(revision.id)),
    ).on_conflict_do_nothing())
    return {"id": artifact_id, "revision_id": revision.id}


def visible_reply_family(message_id: str, user_id: str):
    source = select(ChatReplyOrigin.origin_message_id).where(
        ChatReplyOrigin.message_id == message_id,
    ).correlate(None).scalar_subquery()
    origin = func.coalesce(source, message_id)
    copies = select(ChatReplyOrigin.message_id).where(ChatReplyOrigin.origin_message_id == origin)
    return select(Message.id).join(Chat, Chat.id == Message.chat_id).where(
        Message.role == "assistant", visible_chat_scope(user_id),
        or_(Message.id == origin, Message.id.in_(copies)),
    )


async def saved_family_version(db: AsyncSession, family, association, user_id: str, identity):
    return await db.scalar(select(ArtifactVersion)
        .join(association, association.revision_id == ArtifactVersion.id)
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .where(association.message_id.in_(family), association.user_id == user_id, Artifact.user_id == user_id, identity)
        .order_by(Artifact.created_at, Artifact.id).limit(1))


async def stage_reply_document(db: AsyncSession, message: Message, user_id: str) -> dict[str, str]:
    if not message.content.strip():
        raise HTTPException(status_code=422, detail="This reply has no text to save.")
    first_line = re.sub(r"^#+\s+", "", message.content.split("\n", 1)[0]).strip()
    payload = ArtifactIn(title=first_line[:80] or "Chat reply", content=message.content)
    return await stage_reply_artifact(db, message, user_id, REPLY_DOCUMENT_SLOT, payload)

