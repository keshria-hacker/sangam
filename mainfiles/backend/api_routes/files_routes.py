"""
api_routes/files_routes.py — document upload endpoint (validation, storage,
text extraction, RAG indexing).
"""
import logging
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from anyio import CancelScope
from backend.file_preview import _load_visible_upload, read_file_preview  # noqa: F401 — re-exported; identity pinned (P33-PERF)
from fastapi import Depends, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import case, cast, delete, func, literal, select, text, update
from ..tolerant_types import TolerantString as String  # FIX4-REL
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from .. import concurrency
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..document import extract_text, truncate_preview
from ..models import Message, Project, ProjectFile, UploadedFile
from ..rag import chunk_text, delete_document_chunks, get_indexed_chunk, index_document
from ..schemas import FileUploadOut
from .common import (
    ALLOWED_MIME_TYPES,
    content_disposition,
    file_match_snippets,
    file_text_matches,
    refuse_unknown_query,
    router,
    search_terms,
    validate_upload_file,
)
from ..project_access import lock_owned_project
from ..media_store import safe_media_filename

logger = logging.getLogger(__name__)

# P12-CAPABILITY: plain-language file kinds for the Files filter.
# Extensions are the upload allow-list's own set, grouped the way a
# person looks for a file ("show me my photos"), not by MIME type.
FILE_KINDS: dict[str, tuple[str, ...]] = {
    "documents": ("pdf", "docx", "txt", "md", "pptx", "html", "xml",
                  "odt", "odp"),
    "images": ("png", "jpg", "jpeg", "gif", "webp"),
    "code": ("py", "java", "js", "c", "cpp", "cs", "go", "rs", "php",
             "sql", "r"),
    "data": ("csv", "xlsx", "json", "ods"),
}


FILE_SORTS = ("newest", "oldest", "name", "name_desc", "largest", "smallest")


async def _ingest_chunk_params(db: AsyncSession, user_id: str) -> dict:
    """Chunking parameters ingest uses for this user (P7-11b tuning).

    The passage viewer's deterministic re-chunk must use the same
    parameters, or its chunk indices/neighbours/count drift from the
    indexed chunks a citation anchor points at (P21 milestone: the
    P21 chunker fix exposed the drift — ingest 300/50 vs re-chunk
    500/100 put the marker in different chunks)."""
    params: dict = {"chunk_size": 500, "overlap": 100}
    try:
        import json as _json

        from ..models import UserPreference as _UP
        from ..preferences import resolve_retrieval_tuning as _tuning

        _pref = await db.get(_UP, user_id)
        _blob = _json.loads(_pref.settings_json) if _pref and _pref.settings_json else {}
        _t = _tuning(_blob if isinstance(_blob, dict) else {})
        params["chunk_size"] = max(50, _t["chunkSize"] // 4)
        params["overlap"] = min(params["chunk_size"] - 1, _t["chunkOverlap"] // 4)
        if isinstance(_blob, dict):
            _mode = str(_blob.get("chunkMode") or "paragraph")
            _separator = str(_blob.get("chunkSeparator") or "")[:200]
            if _mode != "paragraph" or _separator:
                params["mode"] = _mode
                params["separator"] = _separator
    except Exception:  # noqa: BLE001 — chunking prefs never block upload/view
        pass
    return params


@router.get("/files")
async def list_files(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
    q: str = Query(default="", max_length=150),
    offset: int = Query(default=0, ge=0),
    project_id: str | None = None,
    kind: str | None = None,
    sort: str = "newest",
    cursor_created_at: datetime | None = None,
    cursor_id: str | None = Query(default=None, min_length=1, max_length=12),
):
    """List upload metadata, optionally limited to one of the user's projects.

    P13-CAPABILITY: ``sort`` is newest (default, cursor paging),
    oldest, name (A-Z), name_desc (Z-A, P14-CAPABILITY), largest or smallest
    (offset paging; ties break by name then id so pages are stable).
    """
    # RAK judge: a misspelt query key (?limt=) was ignored.
    refuse_unknown_query(
        request,
        {"q", "offset", "project_id", "kind", "sort",
         "cursor_created_at", "cursor_id"},
        "That file list address has a part Sangam does not "
        "understand. Check it and try again.")
    # FIX30-BACKEND: huge offset overflowed SQLite INTEGER (500).
    offset = min(offset, 100_000_000)
    if (cursor_created_at is None) != (cursor_id is None) or (offset and cursor_id is not None):
        raise HTTPException(status_code=422, detail="Use an offset or both file cursor fields.")
    if kind is not None and kind not in FILE_KINDS:
        raise HTTPException(
            status_code=422,
            detail="That kind of file is not supported. Choose what to show.")  # P51B66-B
    if sort not in FILE_SORTS:
        raise HTTPException(
            status_code=422,
            detail="That order is not supported. Choose how to order the files.")  # P51B66-B
    if cursor_id is not None and sort != "newest":
        raise HTTPException(
            status_code=422,
            detail="File cursors only work with sort=newest; "
                   "use offset for other sorts.")

    # SQLite keeps the original date spelling, while cursors carry parsed datetimes.
    stored_stamp = cast(UploadedFile.created_at, String)
    stamp_length = func.length(stored_stamp)
    separated_stamp = func.replace(stored_stamp, "T", " ", type_=String)
    sort_stamp = case(
        (stamp_length == 26, separated_stamp),
        (stamp_length == 10, stored_stamp + " 00:00:00.000000"),
        (stamp_length == 19, separated_stamp + ".000000"),
        (stamp_length.between(21, 25), func.substr(separated_stamp + "000000", 1, 26)),
        else_=separated_stamp,
    )
    query = select(
        UploadedFile.id, UploadedFile.filename, UploadedFile.extension,
        UploadedFile.size_bytes, UploadedFile.created_at, UploadedFile.deletion_pending,
        func.coalesce(UploadedFile.owner_id == user.id, False).label("can_delete"),
    ).where(UploadedFile.visible_to(user.id, include_deleting=True))
    if project_id is not None:
        if await db.scalar(select(Project.id).where(
            Project.id == project_id, Project.user_id == user.id,
        )) is None:
            raise HTTPException(status_code=404, detail="Project not found")
        query = query.join(ProjectFile, ProjectFile.file_id == UploadedFile.id).where(
            ProjectFile.project_id == project_id,
        )
    if kind is not None:
        query = query.where(
            func.lower(UploadedFile.extension).in_(FILE_KINDS[kind]))
    if name := q.strip():
        # OPT-7 (D-OPT7-3): a search term matches the filename OR the
        # extracted text (already stored on the row) — the same match
        # project search already does. Filename-only search used to
        # return an empty list with no hint that content was never tried.
        # P15-PERF: same predicate; opt-in FTS candidate filter when
        # SANGAM_FILES_FTS=1, plain LIKE scan by default.
        query = query.where(file_text_matches(name))
    # RAK judge: the page cut silently with no total.
    total = await db.scalar(
        select(func.count()).select_from(query.subquery()))
    if cursor_created_at is not None:
        if cursor_created_at.tzinfo is not None:
            try:
                cursor_created_at = cursor_created_at.astimezone(UTC).replace(tzinfo=None)
            except (OverflowError, ValueError) as error:
                raise HTTPException(status_code=422, detail="Invalid file cursor timestamp.") from error
        cursor_stamp = cursor_created_at.isoformat(" ", timespec="microseconds")
        query = query.where(
            (sort_stamp < cursor_stamp) | ((sort_stamp == cursor_stamp) & (UploadedFile.id > cursor_id))
        )
    order = {
        "newest": (sort_stamp.desc(), UploadedFile.id),
        "oldest": (sort_stamp.asc(), UploadedFile.id),
        "name": (func.lower(UploadedFile.filename), UploadedFile.id),
        "name_desc": (func.lower(UploadedFile.filename).desc(), UploadedFile.id),
        "largest": (UploadedFile.size_bytes.desc(),
                    func.lower(UploadedFile.filename), UploadedFile.id),
        "smallest": (UploadedFile.size_bytes.asc(),
                     func.lower(UploadedFile.filename), UploadedFile.id),
    }[sort]
    rows = (await db.execute(query.order_by(
        *order,
    ).offset(offset).limit(51))).mappings().all()
    response.headers["Cache-Control"] = "private, no-store"
    files = [dict(row) for row in rows[:50]]
    if q.strip() and files:
        # G2: content matches showed only the filename. Fetch the
        # page's extracted text (search only, ≤50 rows) and attach
        # the matched window; filename-only matches stay snippetless.
        terms = search_terms(q)
        # RJ-F: SQL window around the match, not the whole text.
        snippets = await file_match_snippets(
            db, [f["id"] for f in files], terms)
        for entry in files:
            entry["match_snippet"] = snippets.get(entry["id"])
    return {"files": files, "total": total or 0,
            "has_more": len(rows) > 50}


@router.get("/files/{file_id}/preview", response_model=FileUploadOut)
async def preview_file(file_id: str, response: Response, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "private, no-store"
    return await read_file_preview(file_id, db, user.id)


@router.get("/files/{file_id}/passage")
async def file_passage(  # noqa: PLR0913, PLR0917 — FastAPI handler parameters
    file_id: str,
    response: Response,
    chunk_index: int | None = Query(default=None, ge=0, le=100_000),
    element_id: str | None = Query(default=None, max_length=200),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P4-G1 (G-08, D-P4G1-5): the exact chunk a citation points at.

    Same ``visible_to`` gate as the text preview (owner, or legacy
    readable per SG-0094/SG-0147; another owner's file is the same
    404 as a missing one). The passage is the indexed chunk when the
    vector index has it, else the same-index chunk from re-chunking
    the stored extracted text with the ingest chunker (deterministic,
    so the anchor still lands on the cited text). An anchor that
    resolves to nothing is an honest 404 — never a guessed passage.
    Neighbouring chunks ride along so the viewer can highlight the
    passage in context."""
    response.headers["Cache-Control"] = "private, no-store"
    if chunk_index is None and not element_id:
        raise HTTPException(
            status_code=422,
            detail="Choose which part of the document to open first.")
    record = await _load_visible_upload(db, file_id, user.id)
    indexed = await run_in_threadpool(
        get_indexed_chunk, record.id, chunk_index, element_id)
    _params = await _ingest_chunk_params(db, user.id)
    chunks = (chunk_text(record.extracted_text, **_params)
              if record.extracted_text else [])
    if indexed is not None:
        passage = indexed["text"]
        resolved_index = indexed["chunk_index"]
        before, after = indexed["before"], indexed["after"]
        if chunk_index is not None and chunks and 0 <= chunk_index < len(chunks):
            # Fill neighbours the index could not supply (e.g. the
            # index was pruned) from the deterministic re-chunk.
            before = before or (chunks[chunk_index - 1] if chunk_index > 0 else "")
            after = after or (chunks[chunk_index + 1]
                              if chunk_index + 1 < len(chunks) else "")
    elif chunk_index is not None and 0 <= chunk_index < len(chunks):
        passage = chunks[chunk_index]
        resolved_index = chunk_index
        before = chunks[chunk_index - 1] if chunk_index > 0 else ""
        after = chunks[chunk_index + 1] if chunk_index + 1 < len(chunks) else ""
    else:
        raise HTTPException(
            status_code=404,
            detail="That passage is no longer in this file. "
                   "The file may have changed since the citation was made.")
    return {
        "file_id": record.id,
        "filename": record.filename,
        "chunk_index": resolved_index,
        "chunk_count": len(chunks) or None,
        "before": before,
        "passage": passage,
        "after": after,
    }


# P33-PERF: read_file_preview lives in backend.file_preview
# (imported above, re-exported) so eager chats never imports
# this lazy route module.


# OPT-7 (D-OPT7-1): extensions with a rendered (non-text) view, and the
# MIME type the bytes are served inline as. Deliberately PDF + images
# only: an HTML/TXT file served inline same-origin would execute scripts
# in the app origin (stored XSS via an uploaded file another account
# previews); those types keep the extracted-text preview + download.
_VIEWABLE_MIME_TYPES = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}


async def _load_owned_upload(db: AsyncSession, file_id: str, user_id: str) -> UploadedFile:
    """One owner-only lookup for download (REF-11, D-REF-11-A3).

    Download is owner-only by the same decided rule, and excludes rows
    pending deletion. A wrong-owner, missing, or deleting id is 404
    "Original file is unavailable" — deliberately the same wording as a
    missing original, so a wrong-owner id is indistinguishable from a
    nonexistent one.
    """
    record = await db.scalar(select(UploadedFile).where(
        UploadedFile.id == file_id, UploadedFile.owner_id == user_id,
        UploadedFile.deletion_pending.is_(False),
    ))
    if record is None:
        raise HTTPException(status_code=404, detail="Original file is unavailable")
    return record


async def _serve_original_upload(record: UploadedFile, *, inline: bool) -> FileResponse:
    """One serve-original helper for view + download (REF-11, D-REF-11-A3).

    Gate table (the ONE documented place — the handlers only pick
    which lookup ran):
    - view (``inline=True``): record came from ``_load_visible_upload``
      (``visible_to`` — legacy files viewable by every account, the
      same content the text preview already exposes); only PDF + image
      types are served inline, every other type is 400 pointing at the
      text preview / download (an HTML/TXT file served inline
      same-origin would execute scripts in the app origin — stored
      XSS via an uploaded file another account previews).
    - download (``inline=False``): record came from ``_load_owned_upload``
      (``owner_id`` + not deletion-pending); bytes go out as
      ``application/octet-stream`` with an attachment disposition.

    Both resolve the on-disk path through ``_original_path`` (a row
    with no stored bytes is 404 "Original file is unavailable") and
    set ``Cache-Control: private, no-store`` + ``nosniff``.
    """
    media_type = "application/octet-stream"
    if inline:
        media_type = _VIEWABLE_MIME_TYPES.get(record.extension)
        if media_type is None:
            raise HTTPException(
                status_code=400,
                detail=f"No rendered view for .{record.extension} files. Use the text preview or download the original.",
            )
    path = await run_in_threadpool(_original_path, record)
    if path is None:
        raise HTTPException(status_code=404, detail="Original file is unavailable")
    if inline:
        # No `filename=` argument: Starlette would turn that into
        # `Content-Disposition: attachment`. The header below keeps the
        # inline disposition so the browser renders instead of downloading.
        # FIX17-BACKEND: through the shared safe helper — upload/
        # rename sanitise today, but a legacy/corrupt row with a
        # Hindi or quote/CRLF filename made the view 422/500 on
        # header encoding instead of serving the file.
        return FileResponse(
            path, media_type=media_type,
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": content_disposition(
                    record.filename, "inline"),
                "X-Content-Type-Options": "nosniff",
            },
        )
    return FileResponse(
        path, media_type="application/octet-stream", filename=record.filename,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/files/{file_id}/view", response_class=FileResponse)
async def view_original_upload(
    file_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
) -> FileResponse:
    """Serve the original bytes inline for a rendered preview.

    Visibility and the inline/attachment split live in
    ``_serve_original_upload`` (REF-11, D-REF-11-A3): view uses the
    ``visible_to`` lookup (same as the text preview) and only PDF +
    image types are served inline; every other type gets a 400
    pointing at the text preview / download.
    """
    record = await _load_visible_upload(db, file_id, user.id)
    return await _serve_original_upload(record, inline=True)


class RenameFileIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)


@router.patch("/files/{file_id}", response_model=FileUploadOut)
async def rename_owned_upload(
    file_id: str, payload: RenameFileIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Rename an owned upload (OPT-7, D-OPT7-2).

    The extension must stay the same: the stored bytes and their magic
    validation belong to that type, and the on-disk file is named
    ``{id}_{filename}``, which ``_original_path`` enforces — so a
    rename renames the disk file too. Legacy rows with no stored bytes
    (``stored_path=""``) just update the row. A wrong-owner id is
    indistinguishable from a missing id (404), as in claim/delete.
    """
    record = await db.scalar(select(UploadedFile).where(
        UploadedFile.id == file_id, UploadedFile.owner_id == user.id,
        UploadedFile.deletion_pending.is_(False),
    ))
    if record is None:
        raise HTTPException(status_code=404, detail="Uploaded file not found")
    new_name = safe_media_filename(payload.filename or "")  # P51B4-B: keep Hindi names
    if not new_name or new_name == ".":
        raise HTTPException(status_code=400, detail="Give the file a proper name first.")
    new_ext = (new_name.rsplit(".", 1)[-1] if "." in new_name else "").lower()
    if new_ext != record.extension:
        raise HTTPException(
            status_code=400,
            detail=f"Rename keeps the .{record.extension} extension; use a .{record.extension} name.",
        )
    if new_name == record.filename:
        return FileUploadOut(
            file_id=record.id, filename=record.filename, extension=record.extension,
            size_bytes=record.size_bytes,
            preview=truncate_preview(record.extracted_text) if record.extracted_text else None,
            original_download_available=bool(record.stored_path),
        )
    if record.stored_path:
        path = await run_in_threadpool(_original_path, record, allow_missing=True)
        if path is None:
            raise HTTPException(
                status_code=503,
                detail="The stored file is unavailable. Retry renaming this file.",
            )
        new_path = path.with_name(f"{record.id}_{new_name}")
        # The bytes may already be gone (record says stored, disk says
        # otherwise) — the row rename still goes through and downloads
        # keep 404ing, as before; only rename the file when it exists.
        if await run_in_threadpool(path.exists):
            await run_in_threadpool(path.rename, new_path)
        record.stored_path = str(new_path)
    record.filename = new_name
    await db.commit()
    return FileUploadOut(
        file_id=record.id, filename=record.filename, extension=record.extension,
        size_bytes=record.size_bytes,
        preview=truncate_preview(record.extracted_text) if record.extracted_text else None,
        original_download_available=bool(record.stored_path),
    )


class MoveFileIn(BaseModel):
    project_id: str | None = None


@router.post("/files/{file_id}/move")
async def move_owned_upload(
    file_id: str, payload: MoveFileIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Move an owned upload to another project (OPT-7, D-OPT7-2).

    One call replaces the add-to-new-project + remove-from-old-project
    dance: the file is unlinked from the caller's own projects only
    (another account's links to a shared legacy file are untouched)
    and linked to the given project; ``project_id: null`` unlinks it
    from all of the caller's projects. The existing link/unlink
    endpoint is unchanged.
    """
    record = await db.scalar(select(UploadedFile).where(
        UploadedFile.id == file_id, UploadedFile.owner_id == user.id,
        UploadedFile.deletion_pending.is_(False),
    ))
    if record is None:
        raise HTTPException(status_code=404, detail="Uploaded file not found")
    if payload.project_id is not None:
        await lock_owned_project(db, payload.project_id, user.id)
    own_projects = select(Project.id).where(Project.user_id == user.id)
    await db.execute(delete(ProjectFile).where(
        ProjectFile.file_id == file_id, ProjectFile.project_id.in_(own_projects),
    ))
    if payload.project_id is not None:
        db.add(ProjectFile(project_id=payload.project_id, file_id=file_id))
    await db.commit()
    return {"file_id": file_id, "project_id": payload.project_id}



def _original_path(record: UploadedFile, *, allow_missing: bool = False) -> Path | None:
    path = Path(record.stored_path)
    if not re.fullmatch(r"[a-f0-9]{12}_" + re.escape(record.filename), path.name):
        return None
    try:
        root = Path(settings.UPLOAD_DIR).resolve()
        expected = root / path.name
        if path.parent.resolve() != root or path.resolve() != expected or expected.is_symlink():
            return None
        if expected.is_file() or (allow_missing and not expected.exists()):
            return expected
    except (OSError, RuntimeError, ValueError):
        pass
    return None


@router.get("/files/{file_id}/download", response_class=FileResponse)
async def download_original_upload(
    file_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
) -> FileResponse:
    """Download the original bytes of an owned upload.

    Owner-only (``owner_id`` + not deletion-pending) — see
    ``_serve_original_upload`` (REF-11, D-REF-11-A3) for the gate
    table shared with view.
    """
    record = await _load_owned_upload(db, file_id, user.id)
    return await _serve_original_upload(record, inline=False)


@router.delete("/files/{file_id}", status_code=204, response_class=Response)
async def delete_owned_upload(
    file_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
) -> Response:
    """Remove an owned upload and its search chunks. Incomplete cleanup can be retried."""
    from ..crawl_job import CrawlPage
    from ..models import NotebookSource

    ownership = (UploadedFile.id == file_id, UploadedFile.owner_id == user.id)
    # G2: journal the delete before cleanup so Undo can bring the
    # file back (chat/memory deletes already restore; this one was
    # permanent with no way back). First delete only — a retry of a
    # pending delete may already have lost bytes/chunks, so it must
    # not overwrite the honest snapshot. Over the journal payload
    # cap the delete stays permanent and no Undo is offered (the
    # header below is absent); the confirm wording says so.
    undo_entry_id = None
    existing = (await db.execute(
        select(UploadedFile).where(*ownership))).scalar_one_or_none()
    if existing is None:
        raise HTTPException(status_code=404, detail="Uploaded file not found")
    if not existing.deletion_pending:
        original = None
        if existing.stored_path:
            path = await run_in_threadpool(
                _original_path, existing, allow_missing=True)
            if path is not None and path.is_file() \
                    and (existing.size_bytes or 0) <= 1_200_000:
                original = await run_in_threadpool(path.read_bytes)
        snapshot_size = len(existing.extracted_text or "") + (
            len(original) * 4 // 3 if original else 0)
        if (not existing.stored_path or original is not None) \
                and snapshot_size <= 1_900_000:
            from ..undo_journal import journal_add, uploaded_file_snapshot

            entry = await journal_add(
                db, user.id, action="delete_file", surface="files",
                label=f"Deleted file '{existing.filename}'",
                inverse_kind="uploaded_file_restore",
                payload={"file": uploaded_file_snapshot(existing, original)},
                actor="user")
            undo_entry_id = entry.id if entry is not None else None
    record = (await db.execute(update(UploadedFile).where(*ownership).values(deletion_pending=True)
                               .returning(UploadedFile))).scalar_one_or_none()
    if record is None:
        raise HTTPException(status_code=404, detail="Uploaded file not found")
    # Publish the pending state before cleanup. Every attachment and retrieval
    # path then excludes this file, even if cleanup needs a later retry.
    with CancelScope(shield=True):
        await db.commit()
        if record.extracted_text and not await run_in_threadpool(delete_document_chunks, file_id):
            raise HTTPException(status_code=503, detail={
                "code": "file_cleanup_pending", "message": "Search data is unavailable. Retry deleting this file.",
            })
        try:
            # URL/crawl-ingested rows have no original bytes
            # (stored_path=""); there is nothing to unlink for them.
            if record.stored_path:
                path = await run_in_threadpool(_original_path, record, allow_missing=True)
                if path is None:
                    raise OSError("The saved location is outside the upload store or inaccessible")
                await run_in_threadpool(path.unlink, missing_ok=True)
        except OSError as error:
            logger.warning("Could not remove original upload %s (%s)", file_id, type(error).__name__)
            raise HTTPException(status_code=503, detail={
                "code": "file_cleanup_pending", "message": "Could not remove the original file. Retry deleting this file.",
            }) from None
        await db.execute(delete(NotebookSource).where(
            NotebookSource.user_id == user.id, NotebookSource.kind == "file", NotebookSource.ref == file_id,
        ))
        # URL-ingested rows are joined to their notebook source via
        # NotebookSource.file_id (ref holds the URL string, not the
        # file id), so the kind="file" detach above never matches
        # them. Delete the owner's URL sources backed by this file
        # instead of leaving a dangling reference: the source's
        # whole retrievable content was the ingested document, so
        # clearing file_id would leave an "ingested" row with no
        # text and a misleading retrieve note. The delete is scoped
        # to the deleter's own sources (dedup is per-user, so
        # another account's same-URL source has a different
        # file_id); a source in another notebook of the same user
        # reusing this file_id is detached too. ProjectWebpage
        # links on the deleted sources cascade away (FK ondelete
        # CASCADE, PRAGMA foreign_keys=ON). This runs only after
        # chunk/unlink cleanup succeeded, so a 503 retry leaves
        # the sources in place.
        await db.execute(delete(NotebookSource).where(
            NotebookSource.user_id == user.id, NotebookSource.kind == "url", NotebookSource.file_id == file_id,
        ))
        # Dangling-links batch (SG-0094/SG-0147): strip this file's id
        # from every message's comma-separated file_ids, all accounts,
        # in the same commit as the file-row delete. The id is a pointer
        # to the deleter's file, not the other account's content — the
        # message text is untouched, only a dead pointer is removed;
        # leaving it gives the other account a broken attachment button
        # that 404s (the recorded degradation, not a feature); and it is
        # consistent with ProjectFile, whose FK cascade already deletes
        # other accounts' links on file delete. The HTTP deleter-only
        # precedent for NotebookSource cleanup does NOT apply here
        # because that precedent protects the other account's own
        # content (NotebookSource summary_text/context_mode), while a
        # file_ids entry contains no content of its own. Format: split
        # on ",", drop exact matches of the 12-hex id (and drop empty
        # fragments so a legacy "" or "a,,b" cannot leave "" ids
        # behind), write back ",".join(kept) or None — preserving the
        # NULL-empty invariant. Rows are matched with the
        # delimiter-based instr(',' || file_ids || ',', ',' || :fid ||
        # ',') > 0 predicate (the rag_visibility.py precedent), never
        # bare LIKE. This runs only after chunk/unlink cleanup
        # succeeded, so a 503 retry leaves links in place.
        # ProjectFile needs no explicit delete here: its (project_id,
        # file_id) FKs are both ON DELETE CASCADE (models.py), so the
        # file-row delete below removes every account's link rows for
        # this file (the app engine sets PRAGMA foreign_keys=ON per
        # connection, database.py). The quarantine CLI relies on the
        # same cascade (legacy_quarantine.py).
        rows = (await db.execute(select(Message.id, Message.file_ids).where(
            Message.file_ids.is_not(None),
            func.instr(literal(",") + Message.file_ids + literal(","),
                       literal(",") + file_id + literal(",")) > 0,
        ))).all()
        # FIX13-PERF: group messages by their resulting file_ids and
        # update each group in chunked IN statements (a file attached
        # to 500 messages was 500 single-row UPDATEs; usually every
        # message lands in one or two groups).
        grouped: dict[str | None, list[str]] = {}
        for message_id, file_ids in rows:
            kept = [part for part in (file_ids or "").split(",")
                    if part and part != file_id]
            grouped.setdefault(",".join(kept) or None, []).append(message_id)
        for new_file_ids, message_ids in grouped.items():
            for start in range(0, len(message_ids), 500):
                await db.execute(update(Message).where(
                    Message.id.in_(message_ids[start:start + 500])).values(
                    file_ids=new_file_ids)
                    .execution_options(synchronize_session=False))
        # Stale-pointers batch (SG-0094/SG-0147): clear this file's id
        # from CrawlPage.file_id, in the same commit as the file-row
        # delete below. A crawl page's file_id is a live pointer to
        # the indexed document, not content of its own — the page row
        # keeps its url/title/depth/job history; leaving the id serves
        # a dead pointer to any API consumer, the same defect class
        # as Message.file_ids above. CLEAR to "" (the table's existing
        # sentinel for "no indexed document": run_crawl stores
        # file_id or "" and the column defaults to ""), do not delete
        # the page row. Match on file_id only, no user predicate: a
        # file_id is written only at crawl creation to a
        # freshly-created file owned by the crawler, so rows matching
        # this id can only belong to the creating job — the deleter's
        # own job here. Guarded by a table-existence check: the crawl
        # tables are created only when crawl_job is imported (top-level
        # in knowledge_routes.py since this batch), so a database built
        # before that — or a test DB built without the api import chain
        # — may not have the table, and an unguarded UPDATE would fail
        # the delete. This runs only after chunk/unlink cleanup
        # succeeded, so a 503 retry leaves the pointers in place.
        _crawl_table = (await db.execute(text(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='crawl_pages'"))).first()
        if _crawl_table is not None:
            await db.execute(update(CrawlPage).where(
                CrawlPage.file_id == file_id).values(file_id=""))
        await db.execute(delete(UploadedFile).where(*ownership, UploadedFile.deletion_pending.is_(True)))
        await db.commit()
    headers = {"Cache-Control": "no-store"}
    if undo_entry_id:
        headers["X-Sangam-Undo-Entry"] = undo_entry_id
    return Response(status_code=204, headers=headers)


@router.post("/files/{file_id}/claim")
async def claim_file(
    file_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Claim a legacy (ownerless) upload for the signed-in account.

    Mirrors ``POST /designs/{project_id}/claim``: claiming a row
    that already belongs to another account returns 404 with the
    same "Uploaded file not found" message as a missing row
    (D-STAB7-4 — a wrong-owner id is indistinguishable from a
    nonexistent id) and never changes its owner; claiming your own
    row, or a legacy row, returns its owner and whether it was
    legacy before this call. A row that does not exist returns 404.
    Only the claiming account's future access changes — after the
    claim the row is visible, previewable, downloadable (when
    original bytes exist) and deletable only by the claimer, via the
    existing ``visible_to`` / owner checks; no historic row is
    rewritten and nothing is claimed implicitly by merely reading a
    preview or download. The claim is recorded in the audit log
    (``file.claim``) as well as on the row itself.
    """
    from ..file_ownership import claim_uploaded_file

    record = await db.get(UploadedFile, file_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Uploaded file not found")
    claimed = await claim_uploaded_file(db, file_id, user.id)
    if claimed is None:
        raise HTTPException(status_code=404, detail="Uploaded file not found")
    return claimed


@router.post("/files", response_model=FileUploadOut)
async def upload_file(request: Request, file: UploadFile, db: AsyncSession = Depends(get_db),
                      project_id: str | None = None, user=Depends(get_current_user)):
    """Upload a document, extract its text and index it for RAG."""
    if project_id and await db.scalar(select(Project.id).where(
        Project.id == project_id, Project.user_id == user.id,
    )) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    filename, extension, contents, _detected = await validate_upload_file(
        request, file,
        allowed_extensions=settings.ALLOWED_UPLOAD_EXTENSIONS,
        allowed_mimes=ALLOWED_MIME_TYPES,
        surface="Files", kind="file", max_mb=settings.MAX_UPLOAD_SIZE_MB,
        # OPT-7 (D-OPT7-1): a bare "Unsupported file type: .zip" tells the
        # user nothing. Name what Files accepts; archives have no viewer
        # and are not stored as files.
        hint="Archives (.zip) are not supported as files.",
    )

    file_id = uuid.uuid4().hex[:12]
    stored_name = f"{file_id}_{filename}"
    stored_path = settings.UPLOAD_DIR / stored_name
    extracted = None
    committed = False
    # SG-0558 (D-PERF-7): the upload slot covers write + extract + RAG
    # index + commit — the expensive part. Fast validation failures above
    # (400/413/415) never consume a slot. Released in the finally below,
    # so a failure mid-upload cannot leak one.
    upload_slot = concurrency.acquire_or_raise("upload", user.id)
    try:
        try:
            settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            await run_in_threadpool(stored_path.write_bytes, contents)
        except OSError as error:
            # P6-C: disk-full / permission failure is an honest 507
            # naming storage, not a bare 500. The finally below
            # removes any partial file; no row is created.
            logger.warning("Upload storage write failed (%s)",
                           type(error).__name__)
            raise HTTPException(
                status_code=507,
                detail="The file could not be saved: storage is full "
                       "or not writable. Free some space and try again.",
            ) from error
        extracted = await run_in_threadpool(extract_text, stored_path, extension)
        # OPT-7 (D-OPT7-1): image extraction without OCR (or a failed OCR
        # attempt) yields a bracketed placeholder, not document text.
        # Storing/indexing that placeholder would make every image
        # "match" OCR-related searches and show a bogus preview; an
        # image with no OCR simply has no extracted text. (Images are
        # the viewable types other than PDF — see _VIEWABLE_MIME_TYPES.)
        if (extension in _VIEWABLE_MIME_TYPES and extension != "pdf"
                and extracted and extracted.startswith("[")):
            extracted = None
        if extracted:
            # Index before exposing the row so a concurrent delete cannot race
            # a still-running index write. No database write lock is held here.
            # P7-11b: user chunking settings (chars -> approx tokens),
            # shared with the passage viewer's re-chunk.
            _params = await _ingest_chunk_params(db, user.id)
            _chunks = await run_in_threadpool(
                index_document, file_id, extracted, filename, **_params)
            # P7-3 ledger: local ONNX embedding is a known zero cost.
            if isinstance(_chunks, int) and _chunks > 0:
                from ..budgets import record_usage as _record_usage

                await _record_usage(
                    db, user.id, modality="embedding",
                    provider="local", model="local-embedding",
                    input_tokens=max(1, len(extracted) // 4),
                    estimated_cost_usd=0.0, worst_case_cost_usd=0.0)
        if project_id:
            await lock_owned_project(db, project_id, user.id)
        record = UploadedFile(id=file_id, owner_id=user.id, filename=filename, stored_path=str(stored_path),
                              extension=extension, size_bytes=len(contents), extracted_text=extracted)
        db.add(record)
        if project_id:
            await db.flush()
            db.add(ProjectFile(project_id=project_id, file_id=file_id))
        with CancelScope(shield=True):
            await db.commit()
            committed = True
    finally:
        concurrency.release(upload_slot)
        if not committed:
            with CancelScope(shield=True):
                try:
                    await run_in_threadpool(stored_path.unlink, missing_ok=True)
                except OSError as error:
                    logger.warning("Could not discard uncommitted upload %s (%s)", file_id, type(error).__name__)
                if extracted:
                    await run_in_threadpool(delete_document_chunks, file_id)

    return FileUploadOut(
        file_id=file_id,
        filename=record.filename,
        extension=record.extension,
        size_bytes=record.size_bytes,
        preview=truncate_preview(extracted) if extracted else None,
        original_download_available=True,
    )
