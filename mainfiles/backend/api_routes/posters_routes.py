"""
api_routes/posters_routes.py — design-by-hand poster export (P10-DESIGN).

POST /posters/export-svg   design JSON -> standalone SVG (images embedded)
POST /posters/export-png   design JSON -> PNG or JPG (``format``) at
                           1x/2x/3x (Pillow, vendored fonts)

Saving/loading posters reuses the artifacts API (type ``poster``,
owner-scoped, versioned); these two routes only render. An image layer
that points at an uploaded file resolves through the same visibility
gate as the file preview (``UploadedFile.visible_to``): another
account's file is indistinguishable from a missing one, and the export
fails honestly instead of silently dropping the picture.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..models import UploadedFile
from ..poster_design import (
    PosterDesignError,
    export_poster_svg,
    render_poster_jpeg,
    render_poster_png,
    validate_poster_design,
)
from .common import router
from .files_routes import _VIEWABLE_MIME_TYPES, _original_path


class PosterExportIn(BaseModel):
    design: dict
    scale: int = Field(default=1, ge=1, le=3)
    # Raster format for /export-png ("jpg" flattens transparency onto
    # paper white). One route, so the route count does not move.
    format: str = Field(default="png", pattern="^(png|jpg)$")


async def _file_resolver(db: AsyncSession, user_id: str, design: dict):
    """Pre-resolve uploaded-file image layers (owner/legacy visible)."""
    resolved: dict[str, tuple[bytes, str]] = {}
    for layer in design["layers"]:
        if layer["type"] != "image" or layer["source"]["kind"] != "file":
            continue
        file_id = layer["source"]["file_id"]
        if file_id in resolved:
            continue
        record = await db.scalar(select(UploadedFile).where(
            UploadedFile.id == file_id,
            UploadedFile.visible_to(user_id),
        ))
        mime = _VIEWABLE_MIME_TYPES.get(record.extension) if record else None
        path = _original_path(record) if record else None
        if record is None or mime is None or mime == "application/pdf" \
                or path is None:
            raise HTTPException(
                status_code=404,
                detail=f"The picture in layer '{layer['name']}' could not "
                       "be found. It may have been deleted or belong to "
                       "another account.")
        # P10-STRESS: never read an unbounded uploaded file into
        # memory for one poster layer.
        if await run_in_threadpool(lambda p=path: p.stat().st_size) \
                > 20 * 1024 * 1024:
            raise HTTPException(
                status_code=422,
                detail=f"The picture in layer '{layer['name']}' is "
                       "larger than 20 MB — use a smaller picture.")
        resolved[file_id] = (await run_in_threadpool(path.read_bytes), mime)
    return lambda layer: resolved.get(layer["source"]["file_id"])


def _validated(payload: PosterExportIn) -> dict:
    try:
        return validate_poster_design(payload.design)
    except PosterDesignError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/posters/export-svg")
async def export_poster_svg_endpoint(
        payload: PosterExportIn, db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    design = _validated(payload)
    resolver = await _file_resolver(db, user.id, design)
    try:
        svg = await run_in_threadpool(
            export_poster_svg, design, resolver)
    except PosterDesignError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=svg, media_type="image/svg+xml",
        headers={"Content-Disposition": 'attachment; filename="poster.svg"',
                 "Cache-Control": "private, no-store",
                 "X-Content-Type-Options": "nosniff"})


@router.post("/posters/export-png")
async def export_poster_png_endpoint(
        payload: PosterExportIn, db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    design = _validated(payload)
    resolver = await _file_resolver(db, user.id, design)
    render = render_poster_jpeg if payload.format == "jpg" \
        else render_poster_png
    try:
        image = await run_in_threadpool(
            render, design, payload.scale, resolver)
    except PosterDesignError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=image,
        media_type="image/jpeg" if payload.format == "jpg" else "image/png",
        headers={"Content-Disposition":
                 f'attachment; filename="poster.{payload.format}"',
                 "Cache-Control": "private, no-store",
                 "X-Content-Type-Options": "nosniff"})
