"""
api_routes/artifacts_routes.py — typed artifacts with version history (Phase 4).
"""
import re
import uuid
from datetime import datetime, UTC
from difflib import unified_diff

from fastapi import Depends, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, literal, or_, select, desc, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..config import settings
from ..contracts import (
    PaginationParams,
    paginate,
    sign_artifact_token,
    signing_secret,
    verify_artifact_token,
)
from ..database import get_db
from ..models import Artifact, ArtifactVersion, Chat, ChatReplyOrigin, Message, ProjectSavedReply, SavedChatArtifact
from .common import public_router, router, visible_chat_scope

# Phase 1: artifact type -> download file extension / media type.
_ARTIFACT_DOWNLOAD = {
    "doc": ("md", "text/markdown"),
    "code": ("txt", "text/plain"),
    "chart": ("json", "application/json"),
    "html": ("html", "text/html"),
    "design": ("html", "text/html"),
}
_SVG_ROOT = re.compile(r"(?:<\?xml[^?]*\?>\s*)?<svg(?=\s|/?>)", re.ASCII)
_VERSION_ORDER = (
    ArtifactVersion.version.desc(), ArtifactVersion.created_at.desc(), ArtifactVersion.id.desc(),
)
_DIFF_SOURCE_LIMIT = 128_000
_DIFF_LINE_LIMIT = 1_500
_DIFF_OUTPUT_LIMIT = 64_000
REPLY_DOCUMENT_SLOT = -1


class ArtifactIn(BaseModel):
    title: str
    type: str = "doc"  # doc | diagram | code | html
    content: str = ""
    language: str | None = None


class ArtifactUpdate(BaseModel):
    title: str | None = None
    content: str | None = None
    language: str | None = Field(default=None, max_length=32)
    expected_version: int | None = Field(default=None, ge=1)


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


@router.post("/artifacts", status_code=201)
async def create_artifact(payload: ArtifactIn, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    art, ver = stage_artifact(db, user.id, payload)
    await db.commit()
    return {"id": art.id, "version": ver.version}


@router.get("/artifacts")
async def list_artifacts(db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user),
                         type: str | None = None,
                         limit: int = 50, offset: int = 0,
                         q: str = Query(default="", max_length=150), search_content: bool = False):
    """Phase 1: pagination block alongside the unchanged artifacts list."""
    from sqlalchemy import func

    params = PaginationParams(limit=limit, offset=offset)
    base = select(Artifact).where(Artifact.user_id == user.id)
    if type:
        base = base.where(Artifact.type == type)
    if term := q.strip():
        title_matches = Artifact.title.icontains(term, autoescape=True)
        base = base.where(
            or_(title_matches, current_artifact_text().icontains(term, autoescape=True))
            if search_content else title_matches
        )
    total = (await db.execute(
        select(func.count()).select_from(base.subquery()))).scalar() or 0
    stmt = base.order_by(desc(Artifact.updated_at), Artifact.id).limit(params.limit).offset(params.offset)
    arts = (await db.execute(stmt)).scalars().all()
    items = [
        {"id": a.id, "title": a.title, "type": a.type, "language": a.language,
         "updated_at": a.updated_at.isoformat() if a.updated_at else None}
        for a in arts
    ]
    return {"artifacts": items, "pagination": paginate(items, total, params)["pagination"]}


@router.get("/artifacts/{artifact_id}")
async def get_artifact(artifact_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user),
                       version: int | None = None, revision_id: str | None = None):
    revision_filters = [ArtifactVersion.artifact_id == Artifact.id]
    if version:
        revision_filters.append(ArtifactVersion.version == version)
    if revision_id is not None:
        revision_filters.append(ArtifactVersion.id == revision_id)
    # Read metadata and the revision in one snapshot during concurrent saves.
    stmt = (
        select(Artifact, ArtifactVersion)
        .outerjoin(ArtifactVersion, and_(*revision_filters))
        .where(Artifact.id == artifact_id, Artifact.user_id == user.id)
        .order_by(*_VERSION_ORDER)
        .limit(1)
    )
    row = (await db.execute(stmt)).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    art, ver = row
    if not ver and (version or revision_id is not None):
        raise HTTPException(status_code=404, detail="Version not found")
    return {"id": art.id, "title": art.title, "type": art.type,
            "language": art.language, "content": ver.content if ver else "",
            "version": ver.version if ver else 1, "revision_id": ver.id if ver else None}


@router.put("/artifacts/{artifact_id}")
async def update_artifact(artifact_id: str, payload: ArtifactUpdate,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    now = datetime.now(UTC)
    changes: dict[str, datetime | str] = {"updated_at": now}
    if payload.title:
        changes["title"] = payload.title[:200]
    if payload.language is not None:
        changes["language"] = payload.language
    # Acquire the database write lock before reading the latest version.
    result = await db.execute(
        update(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user.id).values(**changes)
    )
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(status_code=404, detail="Artifact not found")
    latest = (await db.execute(_artifact_versions(artifact_id).limit(1))).scalar_one_or_none()
    current_version = latest.version if latest else 1
    if payload.expected_version is not None and payload.expected_version != current_version:
        await db.rollback()
        raise HTTPException(status_code=409, detail="The saved artifact version has changed.")

    new_version = current_version + 1
    revision_id = f"ver-{uuid.uuid4().hex[:12]}"
    db.add(ArtifactVersion(
        id=revision_id,
        artifact_id=artifact_id,
        version=new_version,
        content=payload.content if payload.content is not None else (latest.content if latest else ""),
        created_at=now,
    ))
    await db.commit()
    return {"id": artifact_id, "version": new_version, "revision_id": revision_id}


@router.get("/artifacts/{artifact_id}/versions")
async def list_versions(artifact_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    vers = (await db.execute(_artifact_versions(artifact_id))).scalars().all()
    return {"versions": [
        {"version": v.version, "revision_id": v.id,
         "created_at": v.created_at.isoformat() if v.created_at else None,
         "size": len(v.content or "")}
        for v in vers
    ]}


@router.get("/artifacts/{artifact_id}/diff")
async def compare_artifact_revisions(
    artifact_id: str,
    from_revision_id: str = Query(min_length=1, max_length=64),
    to_revision_id: str = Query(min_length=1, max_length=64),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    rows = await db.execute(
        select(ArtifactVersion.id, ArtifactVersion.version, ArtifactVersion.content)
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .where(Artifact.id == artifact_id, Artifact.user_id == user.id,
               ArtifactVersion.id.in_((from_revision_id, to_revision_id)))
    )
    revisions = {row.id: row for row in rows}
    original, target = revisions.get(from_revision_id), revisions.get(to_revision_id)
    if original is None or target is None:
        raise HTTPException(status_code=404, detail="Artifact or revision not found")
    old_source, new_source = original.content or "", target.content or ""
    over_limit = "This comparison exceeds 128,000 characters or 1,500 lines per revision."
    if max(len(old_source), len(new_source)) > _DIFF_SOURCE_LIMIT:
        raise HTTPException(status_code=422, detail=over_limit)
    old_lines = old_source.splitlines(keepends=True)
    new_lines = new_source.splitlines(keepends=True)
    if max(len(old_lines), len(new_lines)) > _DIFF_LINE_LIMIT:
        raise HTTPException(status_code=422, detail=over_limit)

    source_name, target_name = f"Version {original.version}", f"Version {target.version}"
    if original.version == target.version and original.id != target.id:
        source_name += f" ({original.id})"
        target_name += f" ({target.id})"
    changes = unified_diff(old_lines, new_lines, fromfile=source_name, tofile=target_name)
    remaining = _DIFF_OUTPUT_LIMIT
    output = []
    truncated = False
    for line in changes:
        if not line.endswith(("\n", "\r")):
            line += "\n\\ No newline at end of file\n"
        output.append(line[:remaining])
        if len(line) > remaining:
            truncated = True
            break
        remaining -= len(line)
    return JSONResponse({
        "from_revision_id": original.id, "from_version": original.version,
        "to_revision_id": target.id, "to_version": target.version,
        "diff": "".join(output), "truncated": truncated,
    }, headers={"Cache-Control": "no-store"})


@router.delete("/artifacts/{artifact_id}")
async def delete_artifact(artifact_id: str, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    await db.delete(art)
    await db.commit()
    return {"ok": True}


# ------------------------------------------------- Phase 1 lifecycle

@router.post("/artifacts/{artifact_id}/signed-url")
async def create_signed_url(artifact_id: str, pin_revision: bool = False, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Phase 1: signed, short-lived download URL for an artifact.

    The token binds artifact + owner + expiry and is HMAC-signed;
    the download endpoint itself needs no session, so the URL can be
    opened directly (e.g. from the Runs centre's Download button).
    """
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    revision = await db.scalar(_artifact_versions(artifact_id).limit(1)) if pin_revision else None
    if pin_revision and revision is None:
        raise HTTPException(status_code=422, detail="Save an artifact revision before creating a share link.")
    token = sign_artifact_token(
        artifact_id, user.id, signing_secret(settings.MASTER_KEY), expires_in_seconds=900,
        revision_id=revision.id if revision else None,
    )
    return {
        "url": f"{settings.API_PREFIX}/artifacts/download?token={token}", "expires_in": 900,
        **({"version": revision.version} if revision else {}),
    }


@public_router.get("/artifacts/download")
async def download_artifact(token: str, db: AsyncSession = Depends(get_db)):
    """Download the authorized artifact version via a signed token.

    No session auth: the token IS the auth. Expired, tampered, or
    owner-mismatched tokens are rejected with 403, never 404 detail
    that would leak which artifacts exist.
    """
    payload = verify_artifact_token(token, signing_secret(settings.MASTER_KEY))
    if payload is None:
        raise HTTPException(status_code=403, detail="Invalid or expired download link")
    art = await db.get(Artifact, payload["artifact_id"])
    if not art or art.user_id != payload["owner_id"]:
        raise HTTPException(status_code=403, detail="Invalid or expired download link")
    versions = _artifact_versions(art.id)
    revision_id = payload.get("revision_id")
    if revision_id:
        versions = versions.where(ArtifactVersion.id == revision_id)
    revision = await db.scalar(versions.limit(1))
    if revision_id and revision is None:
        raise HTTPException(status_code=403, detail="Invalid or expired download link")
    content = revision.content if revision else ""
    ext, media_type = _ARTIFACT_DOWNLOAD.get(art.type, ("txt", "text/plain"))
    if art.type == "diagram" and _SVG_ROOT.match(content.lstrip("\ufeff \t\r\n")):
        ext, media_type = "svg", "image/svg+xml"
    safe_title = "".join(c if (c.isascii() and c.isalnum()) or c in ("-", "_") else "_" for c in art.title[:80]) or "artifact"
    return PlainTextResponse(
        content, media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{safe_title}.{ext}"',
                 "Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
                 "X-Content-Type-Options": "nosniff"},
    )


class RetentionPruneIn(BaseModel):
    days: int = 90  # delete artifacts not updated in this many days


@router.post("/artifacts/retention/prune")
async def prune_artifacts(payload: RetentionPruneIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Phase 1 retention: explicitly delete the caller's artifacts not
    updated in ``days`` days. Explicit only — nothing auto-deletes.
    Returns how many were removed."""
    from datetime import timedelta

    if payload.days < 1:
        raise HTTPException(status_code=422, detail="days must be >= 1")
    cutoff = datetime.now(UTC) - timedelta(days=payload.days)
    stmt = select(Artifact).where(
        Artifact.user_id == user.id, Artifact.updated_at < cutoff)
    arts = (await db.execute(stmt)).scalars().all()
    for art in arts:
        await db.delete(art)
    await db.commit()
    return {"deleted": len(arts), "days": payload.days}
