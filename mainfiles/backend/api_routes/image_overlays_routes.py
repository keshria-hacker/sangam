"""api_routes/image_overlays_routes.py — annotated SVG overlays (P3-24).

Mechanism reimplemented from first principles after the SketchVLM idea
(reference #85, Brandon-Collins7/sketchvlm — no licence, nothing copied).

GET  /images/{media_id}/grid                       grid spec + grid token
GET  /images/{media_id}/grid.png                   gridded image (the
                                                   artifact shown to the
                                                   model at inference time)
GET  /images/{media_id}/overlays                   stored overlay (or empty)
POST /images/{media_id}/overlays                   validate + save strokes
POST /images/{media_id}/overlays/render            restyle -> standalone
                                                   annotated SVG, no model
POST /images/{media_id}/overlays/sessions          start stepwise session
GET  /images/{media_id}/overlays/sessions/{sid}    session state
POST /images/{media_id}/overlays/sessions/{sid}/turn  one stroke per turn

Ownership: the media sidecar's owner must match the caller; an ownerless
(legacy) sidecar is usable, the same legacy-allowance the chat attachment
route uses. A sidecar owned by another account yields 404.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..auth import get_current_user
from ..diagrams import DEFAULT_ACCENT
from ..image_overlays import (
    MAX_STEPWISE_TURNS,
    OverlayError,
    append_stepwise_turn,
    compute_grid,
    grid_token_for,
    image_dimensions,
    load_overlay_doc,
    load_session_doc,
    new_stepwise_session,
    render_annotated_svg,
    render_grid_png,
    save_overlay_doc,
    save_session_doc,
    validate_strokes,
)
from .common import router
from ..media_store import _media_dir, _stored_media_file, load_media_attachment


def _media_or_404(media_id: str, user_id: str):
    """The attachment, or 404 (unknown id, other owner's sidecar)."""
    attachment = load_media_attachment(media_id, user_id=user_id, require_owner=False)
    if attachment is None or attachment.kind != "image":
        raise HTTPException(status_code=404, detail="Image not found")
    stored = _stored_media_file(attachment)
    if stored is None:
        raise HTTPException(status_code=404, detail="Image bytes not found")
    return attachment, stored


def _read_source(stored: Path) -> bytes:
    try:
        return stored.read_bytes()
    except OSError as exc:
        raise HTTPException(status_code=404, detail="Image bytes not found") from exc


def _grid_for(media_id: str, source: bytes) -> tuple[dict, str]:
    try:
        width, height = image_dimensions(source)
        grid = compute_grid(width, height)
    except OverlayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return grid, grid_token_for(media_id, grid)


def _overlay_payload(media_id: str, grid: dict, token: str, doc: dict | None) -> dict:
    strokes = doc["strokes"] if doc else []
    return {
        "media_id": media_id,
        "width": grid["width"],
        "height": grid["height"],
        "grid": grid,
        "grid_token": token,
        "strokes": strokes,
    }


class OverlaysIn(BaseModel):
    strokes: list = Field(default_factory=list)
    grid_token: str | None = None


class RenderIn(BaseModel):
    accent: str | None = None


class SessionIn(BaseModel):
    max_turns: int = MAX_STEPWISE_TURNS


class TurnIn(BaseModel):
    stroke: dict | None = None


@router.get("/images/{media_id}/grid")
async def image_grid(media_id: str, user=Depends(get_current_user)):
    # FIX15-SPEED: sidecar read + whole-image read + dimension
    # probe off the event loop (a 40 MP source froze chat/polls).
    def _work():
        _, stored = _media_or_404(media_id, user.id)
        return _grid_for(media_id, _read_source(stored))

    grid, token = await asyncio.to_thread(_work)
    return {"media_id": media_id, **grid, "grid_token": token}


@router.get("/images/{media_id}/grid.png")
async def image_grid_png(media_id: str, user=Depends(get_current_user)):
    # FIX15-SPEED: decode + draw + PNG-encode of up to 40 MP
    # measured ~0.5-1.1 s at 9 MP on the loop — worker thread.
    def _work():
        _, stored = _media_or_404(media_id, user.id)
        source = _read_source(stored)
        grid, _token = _grid_for(media_id, source)
        return render_grid_png(source, grid)

    try:
        png = await asyncio.to_thread(_work)
    except OverlayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/images/{media_id}/overlays")
async def get_image_overlays(media_id: str, user=Depends(get_current_user)):
    _, stored = _media_or_404(media_id, user.id)
    grid, token = _grid_for(media_id, _read_source(stored))
    doc = load_overlay_doc(_media_dir(), media_id)
    return _overlay_payload(media_id, grid, token, doc)


@router.post("/images/{media_id}/overlays")
async def save_image_overlays(media_id: str, payload: OverlaysIn, user=Depends(get_current_user)):
    _, stored = _media_or_404(media_id, user.id)
    grid, token = _grid_for(media_id, _read_source(stored))
    if payload.grid_token != token:
        raise HTTPException(
            status_code=422,
            detail="strokes are not grounded in the current grid: fetch GET /grid and ground against its grid_token",
        )
    try:
        clean = validate_strokes(payload.strokes, grid_token=payload.grid_token)
    except OverlayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    doc = {
        "media_id": media_id,
        "width": grid["width"],
        "height": grid["height"],
        "grid": grid,
        "grid_token": token,
        "strokes": clean,
        "updated_at": datetime.now(UTC).isoformat(),
    }
    save_overlay_doc(_media_dir(), doc)
    return _overlay_payload(media_id, grid, token, doc)


@router.post("/images/{media_id}/overlays/render")
async def render_image_overlays(media_id: str, payload: RenderIn, user=Depends(get_current_user)):
    attachment, stored = _media_or_404(media_id, user.id)
    source = _read_source(stored)
    grid, token = _grid_for(media_id, source)
    doc = load_overlay_doc(_media_dir(), media_id)
    strokes = doc["strokes"] if doc else []
    try:
        svg = render_annotated_svg(
            source,
            attachment.mime_type,
            strokes,
            grid=grid,
            accent=payload.accent or DEFAULT_ACCENT,
        )
    except OverlayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "media_id": media_id,
        "grid_token": token,
        "strokes": strokes,
        "svg": svg,
    }


@router.post("/images/{media_id}/overlays/sessions")
async def start_stepwise_session(media_id: str, payload: SessionIn, user=Depends(get_current_user)):
    _, stored = _media_or_404(media_id, user.id)
    _, token = _grid_for(media_id, _read_source(stored))
    try:
        session = new_stepwise_session(
            media_id=media_id, grid_token=token, max_turns=payload.max_turns
        )
    except OverlayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    save_session_doc(_media_dir(), session)
    return session


@router.get("/images/{media_id}/overlays/sessions/{session_id}")
async def get_stepwise_session(media_id: str, session_id: str, user=Depends(get_current_user)):
    _media_or_404(media_id, user.id)
    session = load_session_doc(_media_dir(), media_id, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Stepwise session not found")
    return session


@router.post("/images/{media_id}/overlays/sessions/{session_id}/turn")
async def stepwise_turn(
    media_id: str, session_id: str, payload: TurnIn, user=Depends(get_current_user)
):
    _, stored = _media_or_404(media_id, user.id)
    _, token = _grid_for(media_id, _read_source(stored))
    session = load_session_doc(_media_dir(), media_id, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Stepwise session not found")
    if payload.stroke is None:
        raise HTTPException(status_code=422, detail="a stepwise turn adds exactly one stroke")
    try:
        session = append_stepwise_turn(session, payload.stroke)
    except OverlayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    save_session_doc(_media_dir(), session)
    # The updated canvas: the caller re-fetches grid.png (now the model
    # sees the strokes it already placed) before the next turn.
    return {**session, "grid_token": token}
