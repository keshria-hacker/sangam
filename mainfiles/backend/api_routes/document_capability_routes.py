"""
api_routes/document_capability_routes.py — document capability API (SG-0316–SG-0328).

Deterministic, provider-free endpoints over the engine in
``backend/document_capability.py`` (decision D-DOC-1): summarization,
structured extraction, comparison, report generation, cross-file
synthesis, and section/page segmentation. Inputs are either an owned
uploaded file (RAG-visible to the caller) or inline text; over-limit
input is refused with 422 + a bounded preview (D-DOC-4).

P19-PERF: every engine call runs via ``asyncio.to_thread`` — at the
2M-char cap these are 0.2–0.7 s of CPU each and previously froze the
event loop (every other request, streaming included) for the duration.
"""
from __future__ import annotations

import asyncio
from typing import NoReturn

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..contracts import redact_error_message
from ..database import get_db
from ..document_capability import (
    MAX_DOCUMENT_CHARS,
    DocumentCapabilityError,
    build_report,
    compare_documents,
    extract_structured,
    format_citation,
    segment_document,
    summarize,
    synthesize_across_files,
)
from ..models import UploadedFile
from ..rag_visibility import rag_visible_to
from .common import router


class SummarizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str | None = None
    text: str | None = None
    style: str = "medium"
    format: str = "paragraph"


class ExtractIn(BaseModel):
    # Alias keeps the API field ``schema``; the attribute name must
    # not shadow ``BaseModel.schema`` (startup UserWarning).
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    file_id: str | None = None
    text: str | None = None
    json_schema: dict = Field(default_factory=dict, alias="schema")  # P51B114-F


class CompareIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id_a: str | None = None
    text_a: str | None = None
    name_a: str = "A"
    file_id_b: str | None = None
    text_b: str | None = None
    name_b: str = "B"


class ReportDocIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str | None = None
    text: str | None = None
    name: str = "Document"


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=200)
    documents: list[ReportDocIn] = Field(
        default_factory=list, max_length=20)  # P51B114-F


class SynthesizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_ids: list[str] = Field(default_factory=list, max_length=10)
    texts: list[ReportDocIn] = Field(default_factory=list, max_length=10)
    question: str = Field(default="", max_length=2000)  # P51B114-F


async def _owned_file_text(db: AsyncSession, file_id: str, user_id: str) -> tuple[str, str]:
    """Extracted text + filename of a file the caller may use (404 otherwise)."""
    record = await db.scalar(select(UploadedFile).where(
        UploadedFile.id == file_id, rag_visible_to(user_id)))
    if record is None:
        raise HTTPException(status_code=404, detail="That file could not be found. It may have been deleted.")  # P51B114-F
    if not (record.extracted_text or "").strip():
        raise HTTPException(status_code=422, detail="Sangam could not read any text from this file, so there is nothing to work with. Try a different file.")
    return record.extracted_text, record.filename


def _resolve_text(text: str | None) -> str:
    if text is None or not text.strip():
        raise HTTPException(status_code=422, detail="Choose a file or paste the document text first.")  # P51B114-F
    if len(text) > MAX_DOCUMENT_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"That document is too large ({len(text):,} "
                   f"characters; the limit is "
                   f"{MAX_DOCUMENT_CHARS:,}). Split it into "
                   "smaller parts and try again.")  # P51B114-F no echo
    return text


async def _input_text(db: AsyncSession, file_id: str | None, text: str | None,
                      user_id: str) -> tuple[str, str]:
    if file_id:
        extracted, filename = await _owned_file_text(db, file_id, user_id)
        if len(extracted) > MAX_DOCUMENT_CHARS:
            raise HTTPException(
                status_code=422,
                detail=f"That document is too large "
                       f"({len(extracted):,} characters; the "
                       f"limit is {MAX_DOCUMENT_CHARS:,}). "
                       "Split it into smaller parts and try "
                       "again.")  # P51B114-F no echo
        return extracted, filename
    return _resolve_text(text), "inline text"


def _capability_error(exc: DocumentCapabilityError) -> NoReturn:
    # P4-B1 (P2-14): this used to RETURN the HTTPException and every
    # call site had to remember to raise it — one missed ``raise``
    # would have served a 200 with the exception serialised. The
    # helper raises now, so the failure shape cannot be lost.
    raise HTTPException(status_code=422, detail=redact_error_message(str(exc)))


@router.post("/documents/summarize")
async def summarize_document(payload: SummarizeIn, db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    text, name = await _input_text(db, payload.file_id, payload.text, user.id)
    try:
        result = await asyncio.to_thread(summarize, text, payload.style, payload.format)
    except DocumentCapabilityError as exc:
        _capability_error(exc)
    return {"source": name, **result}


@router.post("/documents/extract-structured")
async def extract_structured_document(payload: ExtractIn, db: AsyncSession = Depends(get_db),
                                      user=Depends(get_current_user)):
    text, name = await _input_text(db, payload.file_id, payload.text, user.id)
    try:
        result = await asyncio.to_thread(extract_structured, text, payload.json_schema)
    except DocumentCapabilityError as exc:
        _capability_error(exc)
    return {"source": name, **result}


@router.post("/documents/compare")
async def compare_document_pair(payload: CompareIn, db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    text_a, name_a = await _input_text(db, payload.file_id_a, payload.text_a, user.id)
    text_b, name_b = await _input_text(db, payload.file_id_b, payload.text_b, user.id)
    try:
        result = await asyncio.to_thread(
            compare_documents, text_a, text_b,
            payload.name_a or name_a, payload.name_b or name_b)
    except DocumentCapabilityError as exc:
        _capability_error(exc)
    return result


@router.post("/documents/report")
async def report_from_documents(payload: ReportIn, db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    documents = []
    for doc in payload.documents:
        text, name = await _input_text(db, doc.file_id, doc.text, user.id)
        documents.append({"name": doc.name or name, "text": text})
    try:
        return await asyncio.to_thread(build_report, payload.title, documents)
    except DocumentCapabilityError as exc:
        _capability_error(exc)


@router.post("/documents/synthesize")
async def synthesize_from_files(payload: SynthesizeIn, db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    if not payload.file_ids and not payload.texts:
        raise HTTPException(status_code=422, detail="Choose at least one file, or paste document text first.")  # P51B114-F
    files = []
    for file_id in payload.file_ids:
        # _input_text enforces the size cap the file_id path used to skip.
        text, name = await _input_text(db, file_id, None, user.id)
        files.append({"name": name, "text": text})
    for item in payload.texts:
        files.append({"name": item.name or "inline text", "text": _resolve_text(item.text)})
    try:
        return await asyncio.to_thread(synthesize_across_files, files, payload.question)
    except DocumentCapabilityError as exc:
        _capability_error(exc)


@router.get("/documents/{file_id}/segments")
async def document_segments(file_id: str, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Section/page segmentation of an owned file (D-DOC-2, SG-0324)."""
    from pathlib import Path

    record = await db.scalar(select(UploadedFile).where(
        UploadedFile.id == file_id, rag_visible_to(user.id)))
    if record is None:
        raise HTTPException(status_code=404, detail="That file could not be found. It may have been deleted.")  # P51B114-F
    if not record.stored_path:
        raise HTTPException(status_code=422, detail="Sangam does not have the original of this file, so it cannot split it into sections.")
    path = Path(record.stored_path)
    if not path.exists():
        raise HTTPException(status_code=422, detail="The original of this file is missing, so Sangam cannot split it into sections.")
    try:
        segments = await asyncio.to_thread(segment_document, path, record.extension)
    except Exception as exc:  # noqa: BLE001 — segmentation must never 500
        raise HTTPException(status_code=422, detail="Sangam could not split this file into sections. Try a different file.") from exc  # P51B114-F no echo
    citations = [format_citation(record.filename, seg["page"], seg["section"]) for seg in segments]
    return {"file_id": file_id, "filename": record.filename, "segments": segments,
            "citations": citations}
