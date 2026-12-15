"""
api_routes/artifacts_routes.py — typed artifacts with version history (Phase 4).
"""
import re
import urllib.parse
import uuid
from datetime import datetime, UTC
from pathlib import Path

from fastapi import Depends, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, literal, or_, select, desc, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.artifact_reproduce import (
    ReproduceManifest,
    build_manifest,
    delete_manifest,
    load_manifest,
    reproduce_artifact,
    save_manifest,
)
from ..artifact_capability import chart_from_rows, regenerate_content, validate_react_source
from backend.artifact_render_check import (
    delete_render_check,
    load_render_check,
    run_artifact_render_check,
    save_render_check,
)
from backend.render_browser import BrowserUnavailableError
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
from ..document import extract_text, truncate_preview
from ..document_capability import DocumentCapabilityError
# P29-PERF: line_diff, not difflib — at the 1,500-line cap an
# alternating-edit diff measured 0.22 s CPU with difflib vs
# 0.015 s patience-bounded; small inputs delegate to difflib
# exactly, so ordinary version diffs are byte-identical.
from backend.line_diff import unified_diff
from ..models import Artifact, ArtifactVersion, Chat, ChatReplyOrigin, Message, ProjectSavedReply, SavedChatArtifact, UploadedFile
from ..rag import index_document
from .common import public_router, router, visible_chat_scope

# Phase 1: artifact type -> download file extension / media type.
_ARTIFACT_DOWNLOAD = {
    "doc": ("md", "text/markdown"),
    "code": ("txt", "text/plain"),
    "chart": ("json", "application/json"),
    "html": ("html", "text/html"),
    "design": ("html", "text/html"),
    "react": ("jsx", "text/plain"),
    "spec": ("md", "text/markdown"),
    "figure": ("json", "application/json"),
    "sheet": ("csv", "text/csv"),
    "slides": ("md", "text/markdown"),
    "poster": ("json", "application/json"),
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
    # P3-48: reproduce manifest (prompt/model/seed/params/source
    # version), stored at generation time. Unknown fields stay unknown;
    # an artifact created without one simply has no manifest.
    reproduce: ReproduceManifest | None = None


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
async def create_artifact(payload: ArtifactIn, db: AsyncSession = Depends(get_db),  # noqa: PLR0912 — one branch per artifact type's validator
                          user=Depends(get_current_user)):
    from ..artifact_capability import ARTIFACT_TYPES

    if payload.type not in ARTIFACT_TYPES:
        raise HTTPException(status_code=422, detail=f"Unknown artifact type: {payload.type!r}.")
    if payload.type == "react":
        try:
            validate_react_source(payload.content)
        except DocumentCapabilityError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    # P10-SLIDES: a drag-editor deck is validated before it is stored;
    # old markdown slides content is untouched by this check. Only
    # slides artifacts: a doc quoting deck JSON is just text
    # (P10-STRESS).
    if payload.type == "slides":
        from ..slide_deck import SlideDeckError, validate_deck_content

        try:
            validate_deck_content(payload.content)
        except SlideDeckError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.type == "figure":
        # P3-23 (#89 anatomy, SVG-only): a figure artifact is its model,
        # so creation re-runs the geometric self-audit — an intersecting
        # figure, a readout that disagrees with the model, or a
        # WebGL/shader payload cannot be saved.
        from ..isometric_figures import validate_figure_content

        try:
            validate_figure_content(payload.content)
        except DocumentCapabilityError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.type == "sheet" and payload.content.strip():
        from ..spreadsheet import SpreadsheetError, is_workbook_content, parse_workbook
        if is_workbook_content(payload.content):
            try:
                parse_workbook(payload.content)
            except SpreadsheetError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.type == "poster":
        # P10-DESIGN: a poster artifact is its design JSON — validate
        # and store the canonical form, so a broken design cannot be
        # saved and later fail at export time.
        from ..poster_design import PosterDesignError, canonical_poster_content

        try:
            payload.content = canonical_poster_content(payload.content)
        except PosterDesignError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    art, ver = stage_artifact(db, user.id, payload)
    await db.commit()
    # P3-48: persist the reproduce manifest only after the row commits.
    if payload.reproduce is not None:
        save_manifest(art.id, payload.reproduce)
    return {"id": art.id, "version": ver.version}


class ArtifactDuplicateIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)


@router.post("/artifacts/{artifact_id}/duplicate", status_code=201)
async def duplicate_artifact(artifact_id: str,
                             payload: ArtifactDuplicateIn | None = None,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """P14-CAPABILITY save-as-new. DECIDED (recorded in
    docs/planning/phase14/P14-CAPABILITY.md): no separate persisted
    diagram entity — a saved diagram already is a versioned artifact
    (type=diagram), so save-as-new is artifact duplication, which
    documents/sheets/slides/posters get for free too. The copy
    carries the LATEST version's content as its own version 1, keeps
    type/language, and is titled "<title> copy" unless a name is
    given (blank name 422). Version history, reproduce manifest,
    render-check verdict and share links do NOT carry over — the
    copy is a new document, not a second handle on the old one.
    Another account's artifact is the same 404 as a missing one."""
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    title = (payload.title if payload else None)
    if title is not None:
        title = title.strip()
        if not title:
            raise HTTPException(
                status_code=422, detail="Give the copy a name, or leave "
                                       "the name out for '<title> copy'.")
    else:
        title = f"{art.title} copy"[:200]
    latest = (await db.execute(
        _artifact_versions(artifact_id).limit(1))).scalar_one_or_none()
    copy, ver = stage_artifact(db, user.id, ArtifactIn(
        title=title, type=art.type,
        content=latest.content if latest else "",
        language=art.language))
    await db.commit()
    return {"id": copy.id, "title": copy.title, "type": copy.type,
            "version": ver.version}


class ChartRowIn(BaseModel):
    label: str = Field(min_length=1, max_length=160)
    value: float


class ArtifactFromDataIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: str = "bar"
    rows: list[ChartRowIn] = Field(min_length=1, max_length=20)


@router.post("/artifacts/from-data", status_code=201)
async def create_chart_artifact_from_data(payload: ArtifactFromDataIn,
                                          db: AsyncSession = Depends(get_db),
                                          user=Depends(get_current_user)):
    """Structured visualization pipeline (SG-0338, D-DOC-6): rows in, chart artifact out.

    The chart payload is the same shape the frontend `renderDataChart`
    consumes (bar/line only — the renderer cannot render scatter, so no
    other kind is ever produced here).
    """
    import json as _json

    try:
        chart = chart_from_rows(payload.title, [row.model_dump() for row in payload.rows], payload.kind)
    except DocumentCapabilityError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    art, ver = stage_artifact(
        db, user.id, ArtifactIn(title=payload.title, type="chart",
                                content=_json.dumps(chart, ensure_ascii=False)))
    await db.commit()
    # P3-48: a chart from rows is deterministic, so its reproduce
    # manifest is populated at generation time — the rows are the
    # recipe, and Reproduce rebuilds the identical chart.
    save_manifest(art.id, build_manifest(
        kind="chart", params={"kind": payload.kind, "title": payload.title},
        source_text=_json.dumps(chart, ensure_ascii=False),
        rows=[row.model_dump() for row in payload.rows]))
    return {"id": art.id, "version": ver.version, "type": "chart"}


class RegenerateIn(BaseModel):
    # Alias keeps the API field ``schema``; the attribute name must
    # not shadow ``BaseModel.schema`` (startup UserWarning).
    model_config = ConfigDict(populate_by_name=True)

    expected_version: int | None = Field(default=None, ge=1)
    source_text: str | None = Field(default=None, max_length=500_000)
    rows: list[ChartRowIn] | None = None
    json_schema: dict | None = Field(default=None, alias="schema")


@router.post("/artifacts/{artifact_id}/regenerate", status_code=201)
async def regenerate_artifact(artifact_id: str, payload: RegenerateIn,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    """Deterministic regeneration across all artifact types (SG-0345, D-DOC-7).

    With caller-supplied source the content is re-derived from that source;
    without it the current content is re-validated and canonically
    re-serialized. Always creates a new version; a stale expected_version
    is rejected with 409. Model-driven regeneration stays out of scope.
    """
    from datetime import datetime as _dt

    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    latest = (await db.execute(_artifact_versions(artifact_id).limit(1))).scalar_one_or_none()
    current_version = latest.version if latest else 1
    if payload.expected_version is not None and payload.expected_version != current_version:
        raise HTTPException(status_code=409, detail="The saved artifact version has changed.")
    try:
        content = regenerate_content(
            art.type, latest.content if latest else "",
            source_text=payload.source_text,
            rows=[row.model_dump() for row in payload.rows] if payload.rows is not None else None,
            schema=payload.json_schema)
    except DocumentCapabilityError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    now = _dt.now(UTC)
    new_version = current_version + 1
    revision_id = f"ver-{uuid.uuid4().hex[:12]}"
    db.add(ArtifactVersion(id=revision_id, artifact_id=artifact_id, version=new_version,
                           content=content, created_at=now))
    art.updated_at = now
    await db.commit()
    return {"id": artifact_id, "version": new_version, "revision_id": revision_id}


# --- External binary artifacts (SG-0376, D-DOC-8) ---------------------------

_EXTERNAL_TYPES = {
    "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif",
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/mpeg": "mp3", "application/pdf": "pdf",
}
_EXTERNAL_MAX_BYTES = 5 * 1024 * 1024


def _fetch_external(url: str) -> tuple[str, str, bytes]:
    """Fetch one external binary with an SSRF guard (D-DOC-8).

    P15-STRESS: pinned to the validated public addresses via
    ``ingest_url.pinned_get_sync`` — previously urllib resolved the
    name a second time (rebinding window) AND followed redirects to
    unvalidated hosts, so a public URL could bounce the fetch onto
    a LAN address. Redirects are now refused honestly; use the
    final URL. At most 5 MB; content type must be in the allowlist.
    Returns (content_type, suggested_filename, body).
    Monkeypatchable in tests.
    """
    from backend.ingest_url import (  # noqa: PLC0415 — lazy: avoids import cycle
        BodyTooLarge,
        IngestUrlError,
        pinned_get_sync,
    )

    parsed = urllib.parse.urlparse(url)
    try:
        status, headers, body = pinned_get_sync(
            url, headers={"User-Agent": "Sangam/1.0 (artifact import)"},
            timeout=10, max_bytes=_EXTERNAL_MAX_BYTES)
    except IngestUrlError as exc:
        raise ValueError(str(exc)) from exc
    except BodyTooLarge:
        raise ValueError("External file exceeds the 5 MB import limit.") from None
    except Exception as exc:  # noqa: BLE001 — transport failure, safe message
        raise ValueError(f"Could not fetch that address ({exc}).") from exc
    if status in (301, 302, 303, 307, 308):
        raise ValueError(
            "That address redirects; redirects are not followed for "
            "import — use the final address.")
    if status != 200:
        raise ValueError(f"That address returned HTTP {status}.")
    content_type = (headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type not in _EXTERNAL_TYPES:
        raise ValueError(f"Unsupported content type for import: {content_type or 'unknown'}.")
    name = urllib.parse.unquote(Path(parsed.path).name) or f"external.{_EXTERNAL_TYPES[content_type]}"
    name = re.sub(r"[^a-zA-Z0-9._-]", "_", name) or f"external.{_EXTERNAL_TYPES[content_type]}"
    return content_type, name, body

class ImportExternalIn(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


@router.post("/artifacts/import-external", status_code=201)
async def import_external_artifact(payload: ImportExternalIn,
                                   db: AsyncSession = Depends(get_db),
                                   user=Depends(get_current_user)):
    """Import an external binary artifact (SG-0376, D-DOC-8).

    The bytes are stored as an owner-scoped upload (owned by the importing
    account) and opened in Documents via the existing file preview; they
    are never inlined into an artifact's text content and the URL is
    never executed as code.
    """
    try:
        content_type, filename, body = await run_in_threadpool(_fetch_external, payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    extension = _EXTERNAL_TYPES[content_type]
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    file_id = uuid.uuid4().hex[:12]
    stored_path = settings.UPLOAD_DIR / f"{file_id}_{filename}"
    await run_in_threadpool(stored_path.write_bytes, body)
    extracted = await run_in_threadpool(extract_text, stored_path, extension)
    if extracted:
        await run_in_threadpool(index_document, file_id, extracted, filename)
    record = UploadedFile(id=file_id, owner_id=user.id, filename=filename,
                          stored_path=str(stored_path), extension=extension,
                          size_bytes=len(body), extracted_text=extracted)
    db.add(record)
    await db.commit()
    return {"file_id": file_id, "filename": filename, "extension": extension,
            "size_bytes": len(body), "preview": truncate_preview(extracted) if extracted else None,
            "original_download_available": True}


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
    # D-P4-A3-6 (F-P2-03): rows carry date + size. The size is the length
    # of the current version's content, computed in SQL over the existing
    # current-version subquery — no schema change, no extra round trip.
    size_expr = func.coalesce(func.length(current_artifact_text()), 0)
    stmt = (
        base.add_columns(size_expr.label("size_bytes"))
        .order_by(desc(Artifact.updated_at), Artifact.id)
        .limit(params.limit)
        .offset(params.offset)
    )
    rows = (await db.execute(stmt)).all()
    items = [
        {"id": a.id, "title": a.title, "type": a.type, "language": a.language,
         "updated_at": a.updated_at.isoformat() if a.updated_at else None,
         "size_bytes": size_bytes}
        for a, size_bytes in rows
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
    manifest = load_manifest(art.id)
    # P3-55: surface the latest render-check verdict only when it was
    # run against this version — a stale verdict is never presented as
    # the current gate state.
    render_check = None
    stored_check = load_render_check(art.id)
    if stored_check and stored_check.get("version") == (ver.version if ver else 1):
        render_check = stored_check
    return {"id": art.id, "title": art.title, "type": art.type,
            "language": art.language, "content": ver.content if ver else "",
            "version": ver.version if ver else 1, "revision_id": ver.id if ver else None,
            "reproduce": manifest.model_dump(mode="json") if manifest is not None else None,
            "render_check": render_check}


@router.post("/artifacts/{artifact_id}/render-check")
async def render_check_artifact(artifact_id: str, db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Render check (P3-55, D-P55-1/2/6): run the P3-53 render gate over
    an HTML artifact's current version in headless Chromium (server-side,
    via ``artifact_render_check.run_artifact_render_check``) and return
    the per-width/per-rule report + verdict.

    ``done`` is True only when the gate passed — a fixable FAIL
    outstanding means ``done`` is False and the verdict is
    ``"not-converged"``, never a silent pass. The outcome is stored as
    the artifact's latest render check (surfaced by GET, bound to this
    version). Owner-only: another account's artifact is 404. Non-HTML
    artifacts are 422 — the checker only applies to HTML. No browser
    on the machine is a 503, not a faked report. Explicit action only:
    no rendering happens inside create/regenerate/save requests.
    """
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    if art.type != "html":
        raise HTTPException(
            status_code=422,
            detail="Render check only applies to HTML artifacts.")
    latest = (await db.execute(_artifact_versions(artifact_id).limit(1))).scalar_one_or_none()
    if latest is None:
        raise HTTPException(status_code=404, detail="Artifact has no saved version")
    try:
        outcome = await run_in_threadpool(
            run_artifact_render_check, latest.content or "",
            label=f"artifact {artifact_id}")
    except BrowserUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    record = save_render_check(artifact_id, latest.version, outcome)
    return {"id": artifact_id, "version": latest.version,
            "revision_id": latest.id, "done": outcome["done"],
            "verdict": outcome["verdict"], "rounds": outcome["rounds"],
            "failing_rules": outcome["failing_rules"],
            "reason": outcome["reason"], "report": outcome["report"],
            "render_check": record}


@router.post("/artifacts/{artifact_id}/reproduce", status_code=200)
async def reproduce_artifact_endpoint(artifact_id: str, db: AsyncSession = Depends(get_db),
                                      user=Depends(get_current_user)):
    """Reproduce action (P3-48, D-P48-3): re-run the artifact's
    recorded recipe and report whether the rebuild matches the stored
    content. Read-only — creates no new version. ``match`` is True
    ONLY on a byte-identical rebuild; anything else is ``differs``
    with a reason and, when a rebuild was possible, a diff summary.
    """
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    latest = (await db.execute(_artifact_versions(artifact_id).limit(1))).scalar_one_or_none()
    if latest is None:
        raise HTTPException(status_code=404, detail="Artifact has no saved version")
    manifest = load_manifest(artifact_id)
    if manifest is None:
        raise HTTPException(
            status_code=422,
            detail="No reproduce manifest is stored for this artifact.")
    outcome = reproduce_artifact(art.type, latest.content or "", manifest)
    return {"id": artifact_id, "version": latest.version,
            "revision_id": latest.id, **outcome}


@router.put("/artifacts/{artifact_id}")
async def update_artifact(artifact_id: str, payload: ArtifactUpdate,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    if payload.content is not None:
        art_type = await db.scalar(select(Artifact.type).where(
            Artifact.id == artifact_id, Artifact.user_id == user.id))
        if art_type == "sheet":
            from ..spreadsheet import SpreadsheetError, is_workbook_content, parse_workbook
            if is_workbook_content(payload.content):
                try:
                    parse_workbook(payload.content)
                except SpreadsheetError as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc
    # P10-DESIGN: poster content is validated (and canonicalised)
    # before the write lock; the type never changes, so this pre-read
    # cannot race the update below. Another account's artifact is the
    # same 404 as a missing one.
    if payload.content is not None:
        art_type = await db.scalar(select(Artifact.type).where(
            Artifact.id == artifact_id, Artifact.user_id == user.id))
        if art_type is None:
            raise HTTPException(status_code=404, detail="Artifact not found")
        if art_type == "poster":
            from ..poster_design import (
                PosterDesignError,
                canonical_poster_content,
            )

            try:
                payload.content = canonical_poster_content(payload.content)
            except PosterDesignError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        elif art_type == "slides":
            # P10-SLIDES: refuse a broken deck before touching the
            # saved version (slides artifacts only).
            from ..slide_deck import SlideDeckError, validate_deck_content

            try:
                validate_deck_content(payload.content)
            except SlideDeckError as exc:
                raise HTTPException(status_code=422,
                                    detail=str(exc)) from exc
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
    # P16-PERF: size via SQL length() — loading every version's full
    # content just to len() it cost ~154 ms CPU + ~36 MB of text at
    # 300 versions x ~119 KB (measured). length() on TEXT counts
    # characters, identical to len(str) including unicode.
    rows = (await db.execute(
        select(ArtifactVersion.id, ArtifactVersion.version,
               ArtifactVersion.created_at,
               func.length(func.coalesce(ArtifactVersion.content, ""))
               .label("size"))
        .where(ArtifactVersion.artifact_id == artifact_id)
        .order_by(*_VERSION_ORDER))).all()
    return {"versions": [
        {"version": v.version, "revision_id": v.id,
         "created_at": v.created_at.isoformat() if v.created_at else None,
         "size": v.size}
        for v in rows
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


# ------------------------------------------- P15-OFFICE review changes
# Track-changes-lite: versions are immutable snapshots, so review is a
# readable diff between two saved versions of a document. Keeping or
# undoing changes produces a draft; saving it creates a new version.
# History is never rewritten and no suggestion markup lives in content.
async def _review_pair(db, user, artifact_id, from_revision_id,
                       to_revision_id):
    rows = await db.execute(
        select(Artifact.type, ArtifactVersion.id, ArtifactVersion.version,
               ArtifactVersion.content)
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .where(Artifact.id == artifact_id, Artifact.user_id == user.id,
               ArtifactVersion.id.in_((from_revision_id, to_revision_id)))
    )
    revisions = {row.id: row for row in rows}
    original = revisions.get(from_revision_id)
    target = revisions.get(to_revision_id)
    if original is None or target is None:
        raise HTTPException(status_code=404,
                            detail="Artifact or revision not found")
    if original.type not in ("doc", "spec"):
        raise HTTPException(
            status_code=422,
            detail="Review changes is for documents — open a document "
                   "to keep or undo changes between its versions.")
    return original, target


@router.get("/artifacts/{artifact_id}/changes")
async def review_artifact_changes(
    artifact_id: str,
    from_revision_id: str = Query(min_length=1, max_length=64),
    to_revision_id: str = Query(min_length=1, max_length=64),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    from ..track_changes import TrackChangesError, review_changes  # noqa: PLC0415,TID252

    original, target = await _review_pair(
        db, user, artifact_id, from_revision_id, to_revision_id)
    try:
        result = review_changes(original.content or "",
                                target.content or "")
    except TrackChangesError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return JSONResponse({
        "from_revision_id": original.id, "from_version": original.version,
        "to_revision_id": target.id, "to_version": target.version,
        **result,
    }, headers={"Cache-Control": "no-store"})


class ChangeDecisionsIn(BaseModel):
    from_revision_id: str = Field(min_length=1, max_length=64)
    to_revision_id: str = Field(min_length=1, max_length=64)
    decisions: dict[str, str] = Field(default_factory=dict)


@router.post("/artifacts/{artifact_id}/changes/apply")
async def apply_artifact_change_decisions(
    artifact_id: str, payload: ChangeDecisionsIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Reviewed text as a draft only — nothing is saved here. The
    editor puts it in the draft (with undo); Save makes a new version."""
    from ..track_changes import TrackChangesError, apply_decisions  # noqa: PLC0415,TID252

    original, target = await _review_pair(
        db, user, artifact_id, payload.from_revision_id,
        payload.to_revision_id)
    try:
        content, kept, undone = apply_decisions(
            original.content or "", target.content or "", payload.decisions)
    except TrackChangesError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "content": content, "kept": kept, "undone": undone,
        "from_version": original.version, "to_version": target.version,
    }


@router.delete("/artifacts/{artifact_id}")
async def delete_artifact(artifact_id: str, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    await db.delete(art)
    await db.commit()
    delete_manifest(artifact_id)
    delete_render_check(artifact_id)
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



# ------------------------------------------------- P9-EXIST document export
class ExportIn(BaseModel):
    format: str = "pdf"
    # Inline current editor content (unsaved draft) — when present it is
    # exported instead of the last saved version, so Export never forces
    # a save first. Owner check still applies to the artifact.
    content: str | None = None
    title: str | None = None
    # P15-OFFICE: export Word with real tracked changes against this
    # saved revision (the exported text is the draft/latest above).
    tracked_from_revision_id: str | None = Field(
        default=None, min_length=1, max_length=64)
    # Exact newer side of the reviewed pair; without it the draft/latest
    # text above is the newer side.
    tracked_to_revision_id: str | None = Field(
        default=None, min_length=1, max_length=64)


def _export_response(title, content, artifact_type, fmt, tracked_from=None):
    from fastapi.responses import Response

    from ..document_export import (  # noqa: PLC0415,TID252
        DocumentExportError,
        export_document,
        export_tracked_docx,
    )
    try:
        if tracked_from is not None:
            result = export_tracked_docx(title, tracked_from, content or "")
        else:
            result = export_document(title, content or "", artifact_type, fmt)
    except DocumentExportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    from urllib.parse import quote  # noqa: PLC0415 — export-local

    ascii_name = result.filename.encode("ascii", "ignore").decode() \
        .strip("._") or "document"
    if "." not in ascii_name and "." in result.filename:
        ascii_name += "." + result.filename.rsplit(".", 1)[1]
    headers = {"Content-Disposition":
               f'attachment; filename="{ascii_name}"; '
               f"filename*=UTF-8''{quote(result.filename)}",
               "Cache-Control": "private, no-store",
               "X-Content-Type-Options": "nosniff"}
    if result.note:
        headers["X-Sangam-Export-Note"] = result.note
    return Response(content=result.data, media_type=result.media_type, headers=headers)


@router.post("/artifacts/{artifact_id}/export")
async def export_artifact(artifact_id: str, payload: ExportIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Export a saved document/spreadsheet/slides as a real file
    (PDF, Word, Excel, PowerPoint, OpenDocument, HTML, Markdown,
    text, CSV).
    Local and provider-free — works with no model configured."""
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    if payload.content is not None:
        content = payload.content
    else:
        latest = await db.scalar(_artifact_versions(artifact_id).limit(1))
        content = latest.content if latest else ""
    tracked_from = None
    if payload.tracked_from_revision_id is not None:
        if (payload.format or "").strip().lower().lstrip(".") != "docx":
            raise HTTPException(
                status_code=422,
                detail="Tracked changes can only be marked in a Word "
                       "(.docx) file — choose Word, or export without "
                       "tracked changes.")
        if art.type not in ("doc", "spec"):
            raise HTTPException(
                status_code=422,
                detail="Tracked changes are for documents — open a "
                       "document to export it with changes marked.")
        base = await db.scalar(
            select(ArtifactVersion).where(
                ArtifactVersion.id == payload.tracked_from_revision_id,
                ArtifactVersion.artifact_id == artifact_id))
        if base is None:
            raise HTTPException(status_code=404,
                                detail="Artifact or revision not found")
        tracked_from = base.content or ""
        if payload.tracked_to_revision_id is not None:
            target = await db.scalar(
                select(ArtifactVersion).where(
                    ArtifactVersion.id == payload.tracked_to_revision_id,
                    ArtifactVersion.artifact_id == artifact_id))
            if target is None:
                raise HTTPException(status_code=404,
                                    detail="Artifact or revision not found")
            content = target.content or ""
    return await run_in_threadpool(
        _export_response, payload.title or art.title, content, art.type,
        payload.format, tracked_from)


# ------------------------------------------------- P10-SHEET import
_SHEET_IMPORT_MAX_BYTES = 5 * 1024 * 1024


@router.post("/artifacts/import-sheet", status_code=201)
async def import_sheet(file: UploadFile = File(...),
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Import a CSV, Excel or ODS file as a spreadsheet the caller owns.
    Formulas, formats, column widths and every sheet come across from
    .xlsx; ODS keeps formulas, typed values and every sheet; CSV
    becomes one sheet. Local and provider-free."""
    from ..spreadsheet import SpreadsheetError, import_sheet_file, serialize_workbook

    data = await file.read(_SHEET_IMPORT_MAX_BYTES + 1)
    if len(data) > _SHEET_IMPORT_MAX_BYTES:
        raise HTTPException(status_code=422,
                            detail="That file is larger than 5 MB — split it and import again.")
    if not data:
        raise HTTPException(status_code=422, detail="That file is empty.")
    try:
        wb = await run_in_threadpool(import_sheet_file, file.filename or "", data)
    except SpreadsheetError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    stem = re.sub(r"\.[^.]+$", "", file.filename or "Spreadsheet").strip()
    art, ver = stage_artifact(db, user.id, ArtifactIn(
        title=(stem or "Spreadsheet")[:200], type="sheet",
        content=serialize_workbook(wb)))
    await db.commit()
    return {"id": art.id, "version": ver.version, "title": art.title,
            "sheets": [sheet["name"] for sheet in wb["sheets"]]}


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
