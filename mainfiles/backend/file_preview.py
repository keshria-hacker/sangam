"""file_preview.py — light file-preview helpers (P33-PERF).

Eager ``chats_routes`` needs ``read_file_preview`` for chat
attachments; the rest of ``api_routes/files_routes`` (upload, list,
view/download, rename/move/delete) registers lazily. These two
helpers therefore live here (the Q3/P32 light-helper precedent:
``backend.agent_access``, ``backend.artifact_staging``);
``files_routes`` re-exports them so existing importers keep the
identical objects.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .text_preview import truncate_preview  # FIX17-SPEED: light (was backend.document, 58 KB at startup)
from .models import UploadedFile
from .schemas import FileUploadOut


async def _load_visible_upload(db: AsyncSession, file_id: str,
                               user_id: str) -> UploadedFile:
    """One visible-to lookup for preview + view (REF-11, D-REF-11-A3).

    The ``visible_to`` gate is the decided single-owner rule
    (SG-0094/SG-0147): legacy files are listable/previewable by every
    account; a missing or invisible id is 404 "Uploaded file not found".
    """
    record = await db.scalar(select(UploadedFile).where(
        UploadedFile.id == file_id, UploadedFile.visible_to(user_id),
    ))
    if record is None:
        raise HTTPException(status_code=404, detail="Uploaded file not found")
    return record


async def read_file_preview(file_id: str, db: AsyncSession,
                            user_id: str) -> FileUploadOut:
    record = await _load_visible_upload(db, file_id, user_id)
    return FileUploadOut(
        file_id=record.id, filename=record.filename, extension=record.extension,
        size_bytes=record.size_bytes, preview=truncate_preview(record.extracted_text) if record.extracted_text else None,
        original_download_available=record.owner_id == user_id and bool(record.stored_path),
    )
