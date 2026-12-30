"""
api_routes/artifacts_routes.py — typed artifacts with version history (Phase 4).
"""
import re
import urllib.parse
import uuid
from datetime import datetime, UTC
from pathlib import Path

from fastapi import Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, delete as sa_delete, func, or_, select, desc, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.artifact_reproduce import (
    build_manifest,
    delete_manifest,
    delete_manifests,
    load_manifest,
    reproduce_artifact,
    save_manifest,
)
from ..artifact_capability import chart_from_rows, regenerate_content, validate_react_source
from backend.artifact_render_check import (
    delete_render_check,
    delete_render_checks,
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
from ..models import Artifact, ArtifactKVEntry, ArtifactVersion, UploadedFile
from ..rag import index_document
from backend.artifact_staging import (  # noqa: F401 — re-exported for existing importers
    _VERSION_ORDER,
    REPLY_DOCUMENT_SLOT,
    ArtifactIn,
    _artifact_versions,
    current_artifact_text,
    locked_reply,
    saved_family_version,
    stage_artifact,
    stage_reply_artifact,
    stage_reply_document,
    visible_reply_family,
)
from backend.single_call_once import (
    KeyedIn,
    PreEffectRefusal,
    rollback_on_error,
    run_create_once,
)

from .common import case_variants, public_router, router
from ..media_store import safe_media_filename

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
_DIFF_SOURCE_LIMIT = 128_000
_DIFF_LINE_LIMIT = 1_500
_DIFF_OUTPUT_LIMIT = 64_000

class ArtifactUpdate(KeyedIn):
    title: str | None = None

    @field_validator("title", mode="after")
    @classmethod
    def _bound_title(cls, value: str | None) -> str | None:
        # FIX9-E2E: same String(200) bound as ArtifactIn (truncate,
        # never reject a save over a long title).
        return value[:200] if value is not None else None

    content: str | None = None
    language: str | None = Field(default=None, max_length=32)
    expected_version: int | None = Field(default=None, ge=1)



def _validate_artifact_content(art_type: str, content: str,
                               *, creating: bool) -> str:
    """Type validation for artifact content (pure CPU).

    Returns the content to store (poster designs canonicalised).
    Raises HTTPException(422) with the same detail as before.
    """
    if creating and art_type == "react":
        try:
            validate_react_source(content)
        except DocumentCapabilityError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if art_type == "slides":
        # P10-SLIDES: a drag-editor deck is validated before it is
        # stored; old markdown slides content is untouched by this
        # check. Only slides artifacts: a doc quoting deck JSON is
        # just text (P10-STRESS).
        from ..slide_deck import SlideDeckError, validate_deck_content

        try:
            validate_deck_content(content)
        except SlideDeckError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if creating and art_type == "figure":
        # P3-23 (#89 anatomy, SVG-only): a figure artifact is its
        # model, so creation re-runs the geometric self-audit — an
        # intersecting figure, a readout that disagrees with the
        # model, or a WebGL/shader payload cannot be saved.
        from ..isometric_figures import validate_figure_content

        try:
            validate_figure_content(content)
        except DocumentCapabilityError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if art_type == "sheet" and content.strip():
        from ..spreadsheet import SpreadsheetError, is_workbook_content, parse_workbook
        if is_workbook_content(content):
            try:
                parse_workbook(content)
            except SpreadsheetError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
    if art_type == "poster":
        # P10-DESIGN: a poster artifact is its design JSON — validate
        # and store the canonical form, so a broken design cannot be
        # saved and later fail at export time.
        from ..poster_design import PosterDesignError, canonical_poster_content

        try:
            content = canonical_poster_content(content)
        except PosterDesignError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return content


# P51B22-B: plain words a person types for an artifact kind
# ("Document", "spreadsheet", "presentation") map to the stored
# type; case/spacing never refuse. Junk still refuses plainly.
_ARTIFACT_TYPE_WORDS = {
    "document": "doc", "text": "doc", "markdown": "doc",
    "spreadsheet": "sheet", "excel": "sheet", "table": "sheet",
    "presentation": "slides", "deck": "slides",
    "webpage": "html", "web page": "html", "website": "html",
    "drawing": "diagram", "flowchart": "diagram",
    "graph": "chart",
}


def _clean_artifact_type(value: str) -> str:
    kind = " ".join((value or "").strip().lower().split())
    return _ARTIFACT_TYPE_WORDS.get(kind, kind)

async def _validate_artifact_content_async(
        art_type: str, content: str, *, creating: bool) -> str:
    """FIX16-SPEED: large artifact validation off the event loop.

    A 15,000-cell workbook parse measured ~38 ms CPU here (deck /
    poster / figure validation scale with content too, and content
    rides the 40 MiB large body tier); inline it stalled chat and
    phone polls on every big save. Small content stays inline — a
    thread hop would cost more than the check.
    """
    if len(content) > 65_536:
        return await run_in_threadpool(
            _validate_artifact_content, art_type, content,
            creating=creating)
    return _validate_artifact_content(art_type, content,
                                      creating=creating)


@router.post("/artifacts", status_code=201)
async def create_artifact(payload: ArtifactIn, db: AsyncSession = Depends(get_db),  # noqa: PLR0912 — one branch per artifact type's validator
                          user=Depends(get_current_user)):
    from ..artifact_capability import ARTIFACT_TYPES

    payload.type = _clean_artifact_type(payload.type)
    if payload.type not in ARTIFACT_TYPES:
        raise HTTPException(
            status_code=422,
            detail="That artifact type is not known. "
                   f"Use one of: {', '.join(ARTIFACT_TYPES)}.")  # P51B51-B plain words
    payload.content = await _validate_artifact_content_async(
        payload.type, payload.content, creating=True)
    # P49-PERF: exactly-once sibling — validation above is pure and
    # runs before the claim (a refusal burns no intent); staging +
    # commit + manifest are the claimed effect. A double-tap or a
    # lost response on the phone used to duplicate the artifact
    # (diagram saves ride this route too).

    async def _produce():
        art, ver = stage_artifact(db, user.id, payload)
        await db.commit()
        # P3-48: persist the reproduce manifest only after commit.
        if payload.reproduce is not None:
            # FIX23-SPEED: whole-store rewrite off the event loop.
            await run_in_threadpool(save_manifest, art.id, payload.reproduce)
        return {"id": art.id, "version": ver.version}

    return await run_create_once(
        user.id, scope="artifact-create", label="artifact",
        kind="artifact", key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce))


class ArtifactDuplicateIn(KeyedIn):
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
    # P51B109-A: artifact 404s in plain words everywhere (the export
    # route's P51B106-F wording, without "Nothing was downloaded"):
    # the user opened a document, not an "artifact", and the bare
    # not-found phrase gave no next step. Same for the KV,
    # connector, distribution, goal-artifact and agent-tool sites.
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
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
    content = latest.content if latest else ""
    shown_once: dict = {}

    async def _produce():
        copy, ver = stage_artifact(db, user.id, ArtifactIn(
            title=title, type=art.type, content=content,
            language=art.language))
        await db.commit()
        out = {"id": copy.id, "title": copy.title, "type": copy.type,
               "version": ver.version}
        shown_once.update(out)
        return out

    # P50-AUTO: exactly-once sibling — ownership/blank-name
    # refusals above are pre-effect and burn no intent; the exact
    # copy title rides shown_once, the stored replay is scrubbed.

    return await run_create_once(
        user.id, scope=f"artifact-duplicate-{artifact_id}",
        label="artifact copy", kind="artifact",
        key=payload.idempotency_key if payload else None,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


class ChartRowIn(BaseModel):
    label: str = Field(min_length=1, max_length=160)
    value: float


class ArtifactFromDataIn(KeyedIn):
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
    shown_once: dict = {}

    async def _produce():
        art, ver = stage_artifact(
            db, user.id, ArtifactIn(
                title=payload.title, type="chart",
                content=_json.dumps(chart, ensure_ascii=False)))
        await db.commit()
        # P3-48: a chart from rows is deterministic, so its
        # reproduce manifest is populated at generation time —
        # the rows are the recipe, and Reproduce rebuilds the
        # identical chart.
        await run_in_threadpool(save_manifest, art.id, build_manifest(
            kind="chart",
            params={"kind": payload.kind, "title": payload.title},
            source_text=_json.dumps(chart, ensure_ascii=False),
            rows=[row.model_dump() for row in payload.rows]))
        out = {"id": art.id, "version": ver.version, "type": "chart",
               "title": payload.title}
        shown_once.update(out)
        return out

    # P50-AUTO: exactly-once sibling; chart validation above is
    # pure and pre-claim, so a refusal burns no intent.

    return await run_create_once(
        user.id, scope="artifact-from-data", label="chart",
        kind="artifact", key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


class RegenerateIn(KeyedIn):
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
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
    latest = (await db.execute(_artifact_versions(artifact_id).limit(1))).scalar_one_or_none()
    current_version = latest.version if latest else 1
    # P50-AUTO: the stale-expected check lives inside produce,
    # not before the claim, so the winning intent's replay
    # answers from its stored result instead of 409-ing on the
    # version it itself created (P45 extract precedent).
    try:
        content = regenerate_content(
            art.type, latest.content if latest else "",
            source_text=payload.source_text,
            rows=[row.model_dump() for row in payload.rows] if payload.rows is not None else None,
            schema=payload.json_schema)
    except DocumentCapabilityError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    seen_updated_at = art.updated_at

    async def _produce():
        # P50-AUTO CAS: claim the exact row read — a concurrent
        # regenerate/save landing first loses with a plain 409
        # (intent released) instead of minting a duplicate
        # version number. Same-intent twins replay via the claim.
        if payload.expected_version is not None \
                and payload.expected_version != current_version:
            raise PreEffectRefusal(
                409, "The saved artifact version has changed.")
        now = _dt.now(UTC)
        guard = Artifact.updated_at.is_(None) \
            if seen_updated_at is None \
            else Artifact.updated_at == seen_updated_at
        result = await db.execute(
            update(Artifact).where(
                Artifact.id == artifact_id,
                Artifact.user_id == user.id, guard)
            .values(updated_at=now)
            .execution_options(synchronize_session=False))
        if result.rowcount != 1:
            raise PreEffectRefusal(
                409, "The saved artifact version has changed.")
        new_version = current_version + 1
        revision_id = f"ver-{uuid.uuid4().hex[:12]}"
        db.add(ArtifactVersion(
            id=revision_id, artifact_id=artifact_id,
            version=new_version, content=content, created_at=now))
        await db.commit()
        return {"id": artifact_id, "version": new_version,
                "revision_id": revision_id}


    return await run_create_once(
        user.id, scope=f"artifact-regenerate-{artifact_id}",
        label="regeneration", kind="artifact",
        key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce))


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
    name = safe_media_filename(name)  # P51B4-B: keep Hindi names
    if name == "file.bin":
        name = f"external.{_EXTERNAL_TYPES[content_type]}"
    return content_type, name, body

class ImportExternalIn(KeyedIn):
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
    shown_once: dict = {}

    async def _produce():
        # FIX7-REL: atomic write + uncommitted cleanup, the upload
        # path's precedent. A plain write_bytes could tear on
        # disk-full, and a failure after the write (extract, index,
        # commit) orphaned the stored file and any indexed chunks
        # with no row pointing at them — disk grew and search could
        # surface a file that does not exist.
        from ..json_store import atomic_write_bytes
        from ..rag import delete_document_chunks

        settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        file_id = uuid.uuid4().hex[:12]
        stored_path = settings.UPLOAD_DIR / f"{file_id}_{filename}"
        committed = False
        extracted = None
        try:
            await run_in_threadpool(atomic_write_bytes, stored_path, body)
            extracted = await run_in_threadpool(
                extract_text, stored_path, extension)
            if extracted:
                await run_in_threadpool(
                    index_document, file_id, extracted, filename)
            record = UploadedFile(
                id=file_id, owner_id=user.id, filename=filename,
                stored_path=str(stored_path), extension=extension,
                size_bytes=len(body), extracted_text=extracted)
            db.add(record)
            await db.commit()
            committed = True
        finally:
            if not committed:
                try:
                    await run_in_threadpool(
                        stored_path.unlink, missing_ok=True)
                except OSError:
                    pass
                if extracted:
                    try:
                        await run_in_threadpool(
                            delete_document_chunks, file_id)
                    except Exception:  # noqa: BLE001 — cleanup is best-effort
                        pass
        out = {"file_id": file_id, "filename": filename,
               "extension": extension, "size_bytes": len(body),
               "preview": truncate_preview(extracted)
               if extracted else None,
               "original_download_available": True}
        shown_once.update(out)
        return out

    # P50-AUTO: exactly-once sibling. The fetch above is
    # pre-claim (a fetch refusal burns no intent; losing twins
    # each pay the fetch — the pack-to-chat precedent), the
    # stored file/record/index are the claimed effect.

    return await run_create_once(
        user.id, scope="artifact-import-external",
        label="external import", kind="artifact",
        key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


@router.get("/artifacts")
async def list_artifacts(db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user),
                         type: str | None = None,
                         limit: int = 50, offset: int = 0,
                         q: str = Query(default="", max_length=150), search_content: bool = False):
    """Phase 1: pagination block alongside the unchanged artifacts list."""
    from sqlalchemy import func

    params = PaginationParams(limit=limit, offset=offset)
    conditions = [Artifact.user_id == user.id]
    if type:
        conditions.append(Artifact.type == _clean_artifact_type(type))
    if term := q.strip():
        # RJ-C: SQLite LIKE folds ASCII case only, so searching
        # CAFÉ found nothing titled "Café notes" while chat search
        # (variant-OR) found it. Same variant-OR here.
        variants = case_variants(term)
        title_matches = or_(*(Artifact.title.icontains(v, autoescape=True)
                               for v in variants))
        conditions.append(
            or_(title_matches,
                *(current_artifact_text().icontains(v, autoescape=True)
                  for v in variants))
            if search_content else title_matches
        )
    total = (await db.execute(
        select(func.count()).select_from(Artifact).where(
            *conditions))).scalar() or 0
    # D-P4-A3-6 (F-P2-03): rows carry date + size. The size is the length
    # of the current version's content, computed in SQL over the existing
    # current-version subquery — no schema change.
    # FIX23-SPEED: page first, sizes second. With the size expression
    # in the page query SQLite evaluated length(content) for every
    # matching artifact before LIMIT (2,000 x 50 KB measured ~244 ms
    # for a 50-row page); the same expression restricted to the
    # page ids measures ~8 ms. Light columns too — the list never
    # returns user_id/created_at.
    rows = (await db.execute(
        select(Artifact.id, Artifact.title, Artifact.type,
               Artifact.language, Artifact.updated_at)
        .where(*conditions)
        .order_by(desc(Artifact.updated_at), Artifact.id)
        .limit(params.limit)
        .offset(params.offset))).all()
    sizes: dict[str, int] = {}
    if rows:
        size_expr = func.coalesce(func.length(current_artifact_text()), 0)
        sizes = dict((await db.execute(
            select(Artifact.id, size_expr).where(
                Artifact.id.in_([row[0] for row in rows])))).all())
    items = [
        {"id": row[0], "title": row[1], "type": row[2],
         "language": row[3],
         "updated_at": row[4].isoformat() if row[4] else None,
         "size_bytes": sizes.get(row[0], 0)}
        for row in rows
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
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
    art, ver = row
    if not ver and (version or revision_id is not None):
        raise HTTPException(status_code=404, detail="That saved version could not be found. "
            "It may have been deleted.")
    # FIX23-SPEED: store reads off the event loop (cached parse,
    # but a cold store is a whole-file parse).
    manifest = await run_in_threadpool(load_manifest, art.id)
    # P3-55: surface the latest render-check verdict only when it was
    # run against this version — a stale verdict is never presented as
    # the current gate state.
    render_check = None
    stored_check = await run_in_threadpool(load_render_check, art.id)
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
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
    if art.type != "html":
        raise HTTPException(
            status_code=422,
            detail="Render check only applies to HTML artifacts.")
    latest = (await db.execute(_artifact_versions(artifact_id).limit(1))).scalar_one_or_none()
    if latest is None:
        raise HTTPException(status_code=404, detail="That document has no saved version yet. "
            "Save it first, then try again.")
    try:
        outcome = await run_in_threadpool(
            run_artifact_render_check, latest.content or "",
            label=f"artifact {artifact_id}")
    except BrowserUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    record = await run_in_threadpool(
        save_render_check, artifact_id, latest.version, outcome)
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
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
    latest = (await db.execute(_artifact_versions(artifact_id).limit(1))).scalar_one_or_none()
    if latest is None:
        raise HTTPException(status_code=404, detail="That document has no saved version yet. "
            "Save it first, then try again.")
    manifest = await run_in_threadpool(load_manifest, artifact_id)
    if manifest is None:
        raise HTTPException(
            status_code=422,
            detail="No reproduce manifest is stored for this artifact.")
    outcome = await run_in_threadpool(
        reproduce_artifact, art.type, latest.content or "", manifest)
    return {"id": artifact_id, "version": latest.version,
            "revision_id": latest.id, **outcome}


@router.put("/artifacts/{artifact_id}")
async def update_artifact(artifact_id: str, payload: ArtifactUpdate,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    if payload.content is not None:
        # FIX16-SPEED: one type read (was the same scalar query
        # twice, once for sheet and once for poster/slides), and
        # validation off the event loop for large content. The
        # type never changes, so this pre-read cannot race the
        # update below; another account's artifact is the same 404
        # as a missing one.
        art_type = await db.scalar(select(Artifact.type).where(
            Artifact.id == artifact_id, Artifact.user_id == user.id))
        if art_type is None:
            raise HTTPException(status_code=404, detail="That document could not be found. "
                "It may have been deleted.")
        payload.content = await _validate_artifact_content_async(
            art_type, payload.content, creating=False)
    # P51-AUTO-AGENT: one intent per save — a lost response used
    # to append another version per retry. The exact row read is
    # claimed conditionally when expected_version guards the save
    # (the P50 regenerate CAS), so concurrent same-expected saves
    # land exactly one instead of racing the version counter; the
    # stale check lives inside produce so the winning intent's
    # replay answers stored instead of 409-ing on its own version.
    # Unguarded legacy saves keep last-writer-wins under the write
    # lock. Title rides shown_once; stored replays are scrubbed.
    seen = await db.scalar(select(Artifact.updated_at).where(
        Artifact.id == artifact_id, Artifact.user_id == user.id))
    shown_once: dict = {}

    async def _produce():
        now = datetime.now(UTC)
        changes: dict[str, datetime | str] = {"updated_at": now}
        if payload.title is not None:
            # FIX21-BACKEND: "   " is truthy, so a blank rename
            # saved a blank title. Refuse it plainly, save nothing.
            if not payload.title.strip():
                raise PreEffectRefusal(422, "Enter an artifact title.")
            changes["title"] = payload.title.strip()[:200]
        if payload.language is not None:
            changes["language"] = payload.language
        stmt = update(Artifact).where(
            Artifact.id == artifact_id, Artifact.user_id == user.id)
        if payload.expected_version is not None:
            guard = Artifact.updated_at.is_(None) if seen is None \
                else Artifact.updated_at == seen
            stmt = stmt.where(guard)
        # Acquire the database write lock before reading latest.
        result = await db.execute(stmt.values(**changes))
        if result.rowcount != 1:
            exists = await db.scalar(select(Artifact.id).where(
                Artifact.id == artifact_id,
                Artifact.user_id == user.id))
            if exists is None:
                raise PreEffectRefusal(404, "That document could not be found. "
                    "It may have been deleted.")
            raise PreEffectRefusal(
                409, "The saved artifact version has changed.")
        latest = (await db.execute(
            _artifact_versions(artifact_id).limit(1))
        ).scalar_one_or_none()
        current_version = latest.version if latest else 1
        if payload.expected_version is not None \
                and payload.expected_version != current_version:
            raise PreEffectRefusal(
                409, "The saved artifact version has changed.")
        new_version = current_version + 1
        revision_id = f"ver-{uuid.uuid4().hex[:12]}"
        db.add(ArtifactVersion(
            id=revision_id,
            artifact_id=artifact_id,
            version=new_version,
            content=payload.content if payload.content is not None
            else (latest.content if latest else ""),
            created_at=now,
        ))
        await db.commit()
        out = {"id": artifact_id, "version": new_version,
               "revision_id": revision_id,
               "title": payload.title[:200] if payload.title else None}
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"artifact-save-{artifact_id}",
        label="artifact save", kind="artifact",
        key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once, status_code=200)


@router.get("/artifacts/{artifact_id}/versions")
async def list_versions(artifact_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    art = await db.get(Artifact, artifact_id)
    if not art or art.user_id != user.id:
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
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
        raise HTTPException(status_code=404, detail="That document or saved version could not be "
            "found. It may have been deleted.")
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

    def _diff() -> tuple[str, bool]:
        # FIX27-B: diff compute off the event loop (1,500-line cap).
        remaining = _DIFF_OUTPUT_LIMIT
        output = []
        truncated = False
        for line in unified_diff(old_lines, new_lines,
                                 fromfile=source_name, tofile=target_name):
            if not line.endswith(("\n", "\r")):
                line += "\n\\ No newline at end of file\n"
            output.append(line[:remaining])
            if len(line) > remaining:
                truncated = True
                break
            remaining -= len(line)
        return "".join(output), truncated

    diff_text, truncated = await run_in_threadpool(_diff)
    return JSONResponse({
        "from_revision_id": original.id, "from_version": original.version,
        "to_revision_id": target.id, "to_version": target.version,
        "diff": diff_text, "truncated": truncated,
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
                            detail="That document or saved version could not be "
                                "found. It may have been deleted.")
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
        # FIX27-B: review compute off the event loop.
        result = await run_in_threadpool(
            review_changes, original.content or "", target.content or "")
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
        content, kept, undone = await run_in_threadpool(
            apply_decisions, original.content or "",
            target.content or "", payload.decisions)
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
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
    # FIX24-E2E: the clicked delete was unjournaled (only the
    # agent-tool delete was) — undo undid an older action and the
    # document stayed gone. Same snapshot shape as the tool.
    versions = (await db.execute(
        select(ArtifactVersion)
        .where(ArtifactVersion.artifact_id == art.id)
        .order_by(ArtifactVersion.version))).scalars().all()
    # Round Y-B: saved mini-app data cascades with the artifact;
    # snapshot it or Undo silently drops it (versions only before).
    kv_rows = (await db.execute(
        select(ArtifactKVEntry)
        .where(ArtifactKVEntry.artifact_id == art.id,
               ArtifactKVEntry.user_id == user.id)
        .order_by(ArtifactKVEntry.key))).scalars().all()
    from ..undo_journal import journal_add
    entry = await journal_add(
        db, user.id, action="delete_artifact",
        surface="work.artifacts",
        label=f"Deleted document '{art.title}'",
        inverse_kind="artifact_restore",
        payload={"mode": "recreate",
                 "artifact": {"id": art.id, "title": art.title,
                              "type": art.type,
                              "language": art.language},
                 "versions": [
                     {"id": v.id, "version": v.version,
                      "content": v.content} for v in versions],
                 "kv": [{"id": r.id, "key": r.key,
                         "value_json": r.value_json,
                         "value_bytes": r.value_bytes} for r in kv_rows]},
        actor="user")
    await db.delete(art)
    await db.commit()
    await run_in_threadpool(delete_manifest, artifact_id)
    await run_in_threadpool(delete_render_check, artifact_id)
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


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
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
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
        # P51B106-F: notes carry em dashes (and can carry a user's
        # named-range name), which a raw header cannot hold — the
        # latin-1 header encode crashed the whole export with a 500
        # instead of downloading the file with its plain note.
        # Percent-encoded UTF-8, like filename* above; the frontend
        # decodes it back to the exact plain words.
        headers["X-Sangam-Export-Note"] = quote(result.note, safe="")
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
        # P51B106-F: the user opened a document, not an "artifact".
        raise HTTPException(
            status_code=404,
            detail="That document could not be found. It may have "
                   "been deleted. Nothing was downloaded.")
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
            raise HTTPException(
                status_code=404,
                detail="That saved version could not be found. "
                       "Nothing was downloaded.")
        tracked_from = base.content or ""
        if payload.tracked_to_revision_id is not None:
            target = await db.scalar(
                select(ArtifactVersion).where(
                    ArtifactVersion.id == payload.tracked_to_revision_id,
                    ArtifactVersion.artifact_id == artifact_id))
            if target is None:
                raise HTTPException(
                    status_code=404,
                    detail="That saved version could not be found. "
                           "Nothing was downloaded.")
            content = target.content or ""
    return await run_in_threadpool(
        _export_response, payload.title or art.title, content, art.type,
        payload.format, tracked_from)


# ------------------------------------------------- P10-SHEET import
_SHEET_IMPORT_MAX_BYTES = 5 * 1024 * 1024


@router.post("/artifacts/import-sheet", status_code=201)
async def import_sheet(request: Request, file: UploadFile = File(...),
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
    # P50-AUTO: the body is the file itself, so the intent key
    # rides X-Idempotency-Key (project-import precedent); size /
    # parse refusals above are pre-claim and burn no intent.
    from backend.run_guardrails import clean_client_idempotency_key

    raw_key = request.headers.get("x-idempotency-key")
    if raw_key is not None and len(raw_key) > 128:
        raise HTTPException(status_code=422,
                            detail="That repeat-protection code is too "
                            "long. Nothing was imported.")
    try:
        key = clean_client_idempotency_key(raw_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    shown_once: dict = {}

    async def _produce():
        art, ver = stage_artifact(db, user.id, ArtifactIn(
            title=(stem or "Spreadsheet")[:200], type="sheet",
            content=serialize_workbook(wb)))
        await db.commit()
        out = {"id": art.id, "version": ver.version,
               "title": art.title,
               "sheets": [sheet["name"] for sheet in wb["sheets"]]}
        shown_once.update(out)
        return out


    return await run_create_once(
        user.id, scope="artifact-import-sheet",
        label="spreadsheet import", kind="artifact", key=key,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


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

    if payload.days < 1 or payload.days > 36500:
        # FIX18: huge days overflowed timedelta into a bare 500.
        raise HTTPException(status_code=422,
                            detail="days must be between 1 and 36500")
    cutoff = datetime.now(UTC) - timedelta(days=payload.days)
    # FIX12-PERF/REL: id-only select + chunked bulk deletes (the
    # old path ORM-deleted row by row), and the reproduce-manifest
    # / render-check entries the single-delete route drops were
    # left behind here forever. Cleanup is one store rewrite each,
    # off the event loop.
    ids = list((await db.execute(select(Artifact.id).where(
        Artifact.user_id == user.id, Artifact.updated_at < cutoff)
    )).scalars().all())
    for offset in range(0, len(ids), 500):
        chunk = ids[offset:offset + 500]
        await db.execute(sa_delete(ArtifactVersion).where(
            ArtifactVersion.artifact_id.in_(chunk)))
        await db.execute(sa_delete(ArtifactKVEntry).where(
            ArtifactKVEntry.artifact_id.in_(chunk)))
        await db.execute(sa_delete(Artifact).where(
            Artifact.id.in_(chunk), Artifact.user_id == user.id))
    await db.commit()
    if ids:
        await run_in_threadpool(delete_manifests, ids)
        await run_in_threadpool(delete_render_checks, ids)
    return {"deleted": len(ids), "days": payload.days}
