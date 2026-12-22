"""
api_routes/diagrams_routes.py — editorial diagrams API (Batch 7).

GET  /diagrams/catalogue        template entries (id, name, use, template)
POST /diagrams/lint             statically checkable style-guide issues
GET  /diagrams/brands           saved brand profiles
POST /diagrams/brands           create a brand profile
POST /diagrams/brands/apply     substitute a brand into a template
POST /diagrams/import           mermaid|drawio|excalidraw -> mermaid + warnings
GET  /diagrams/types            (P3-10) renderable IR types only, with use-when
POST /diagrams/import-ir        (P3-10) mermaid|plantuml|drawio|excalidraw
                                -> diagram_ir doc + layout + verification
POST /diagrams/export-svg       (P3-10) IR doc -> standalone SVG
POST /diagrams/export-png       (P3-10) IR doc -> PNG at 2x (Pillow)
"""

from __future__ import annotations

import asyncio
import uuid

from backend.diagram_import import (
    ACCENT_DEFAULT,
    RENDERABLE_TYPES,
    SUPPORTED_FORMATS,
    export_standalone_svg,
    import_diagram_ir,
    render_png_2x,
)
from backend.diagram_ir import validate_diagram
from backend.diagram_story import diagram_story
from fastapi import Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..colours import normalise_colour
from ..database import get_db
from ..diagrams import (
    CATALOGUE,
    DiagramBrand,
    apply_brand,
    import_diagram,
    lint_mermaid,
)
from backend.single_call_once import KeyedIn, run_create_once

from .common import router


@router.get("/diagrams/catalogue")
async def diagrams_catalogue(user=Depends(get_current_user)):
    return {"diagrams": CATALOGUE}


@router.get("/diagrams/types")
async def diagrams_types(user=Depends(get_current_user)):
    """P3-10 — the type chooser: only the types ``diagram_ir`` can
    actually render (the skill's 54-type catalogue reduced to 5), each
    with a one-line "use when…". The other 49 types are not listed
    because the renderer cannot draw them."""
    return {"types": RENDERABLE_TYPES}


class LintIn(BaseModel):
    mermaid: str


@router.post("/diagrams/lint")
async def diagrams_lint(payload: LintIn, user=Depends(get_current_user)):
    issues = lint_mermaid(payload.mermaid)
    return {
        "issues": issues,
        "note": (
            "This check covers the words and structure only. Look at the "
            "finished diagram once to be sure nothing overlaps or is cut off."
        ),
    }


class BrandIn(KeyedIn):
    name: str = Field(min_length=1, max_length=128)
    # P51B20-B: no regex pattern — "red"/"#f00" are accents a
    # person writes; the handler normalises or refuses plainly
    # instead of returning the pattern as the error.
    accent: str = Field(default="#3A7BD5", max_length=40)
    font: str | None = None
    logo_text: str | None = None


@router.get("/diagrams/brands")
async def list_brands(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    # P4-B2 (D-P4-B2-2): the caller's own brands plus legacy rows
    # (user_id NULL, created before scoping). Another account's
    # brands are never listed.
    res = await db.execute(select(DiagramBrand).where(
        or_(DiagramBrand.user_id == user.id, DiagramBrand.user_id.is_(None))
    ).order_by(DiagramBrand.created_at.desc()))
    rows = res.scalars().all()
    return {
        "brands": [
            {
                "id": r.id,
                "name": r.name,
                "accent": r.accent,
                "font": r.font,
                "logo_text": r.logo_text,
            }
            for r in rows
        ]
    }


@router.post("/diagrams/brands")
async def create_brand(
    payload: BrandIn, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    # P51B20-B: a spaces-only brand name saved (200) a brand
    # the person could not identify; padded names kept padding.
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422,
                            detail="Enter a brand name.")
    accent = normalise_colour(payload.accent)
    if accent is None:
        raise HTTPException(
            status_code=422,
            detail=f"“{payload.accent.strip()[:40]}” is not a "
                   "colour Sangam knows — try red, sky blue or "
                   "#ff0000.")
    shown_once: dict = {}

    async def _produce():
        row = DiagramBrand(
            id=uuid.uuid4().hex[:12],
            user_id=user.id,
            name=name,
            accent=accent,
            font=(payload.font or "").strip()
            or "Inter, system-ui, sans-serif",
            logo_text=(payload.logo_text or "").strip(),
        )
        db.add(row)
        await db.commit()
        out = {
            "id": row.id,
            "name": row.name,
            "accent": row.accent,
            "font": row.font,
            "logo_text": row.logo_text,
        }
        shown_once.update(out)
        return out

    # P50-AUTO: exactly-once sibling — a double-click used to
    # save the same brand twice. Exact name/logo ride
    # shown_once; the stored replay is secret-scrubbed. The
    # legacy 200 status is preserved.
    return await run_create_once(
        user.id, scope="diagram-brand-create", label="brand",
        kind="diagram", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once, status_code=200)


class BrandApplyIn(BaseModel):
    template: str
    brand_id: str | None = None
    accent: str | None = None
    font: str | None = None


@router.post("/diagrams/brands/apply")
async def apply_brand_endpoint(
    payload: BrandApplyIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    accent, font = payload.accent, payload.font
    if payload.brand_id:
        row = await db.get(DiagramBrand, payload.brand_id)
        if not row:
            raise HTTPException(status_code=404, detail="Brand not found")
        # P4-B2 (D-P4-B2-2): legacy rows (user_id NULL) are shared;
        # another account's brand is not applicable, same as not found.
        if row.user_id is not None and row.user_id != user.id:
            raise HTTPException(status_code=404, detail="Brand not found")
        accent, font = row.accent, row.font
    if not accent:
        raise HTTPException(
            status_code=422,
            detail="Choose a saved brand or give an accent colour.")
    # P51B20-B: any accent text was substituted into the
    # diagram verbatim ("banana;evil"); normalise or refuse.
    normalised = normalise_colour(accent)
    if normalised is None:
        raise HTTPException(
            status_code=422,
            detail=f"“{str(accent).strip()[:40]}” is not a colour "
                   "Sangam knows — try red, sky blue or #ff0000.")
    if not payload.template.strip():
        raise HTTPException(
            status_code=422,
            detail="Paste a diagram template first.")
    return {"mermaid": apply_brand(payload.template, normalised, font)}


class ImportIn(BaseModel):
    format: str
    content: str


@router.post("/diagrams/import")
async def import_diagram_endpoint(payload: ImportIn, user=Depends(get_current_user)):
    try:
        return import_diagram(payload.format, payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class ImportIrIn(BaseModel):
    format: str
    content: str


@router.post("/diagrams/import-ir")
async def import_diagram_ir_endpoint(payload: ImportIrIn, user=Depends(get_current_user)):
    """P3-10 — parse Mermaid / PlantUML / draw.io / Excalidraw into the
    ``diagram_ir`` model (nodes/edges/labels) with a computed layout,
    the existing ``verify_layout`` result, line-numbered errors, and a
    Mermaid round-trip for the editor. Errors are fatal: the response
    carries ``diagram: null`` and nothing is imported. A failed
    verification (``verification.valid`` false) must not be rendered —
    the UI gates on it."""
    fmt = (payload.format or "").lower()
    if fmt not in SUPPORTED_FORMATS:
        raise HTTPException(
            status_code=422,
            detail="That file kind is not supported here. "
                   f"Choose one of: {', '.join(SUPPORTED_FORMATS)}. "
                   "Nothing was imported.",
        )
    return import_diagram_ir(fmt, payload.content)


class DiagramExportIrIn(BaseModel):
    diagram: dict
    nodes: list[dict] | None = None
    accent: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?$")


def _validated_export_diagram(payload: DiagramExportIrIn) -> dict:
    diags = validate_diagram(payload.diagram)
    if diags:
        raise HTTPException(status_code=422, detail=diags[0]["message"])
    return payload.diagram


@router.post("/diagrams/export-svg")
async def export_diagram_svg_endpoint(payload: DiagramExportIrIn, user=Depends(get_current_user)):
    """P3-10 — standalone SVG: styles embedded as concrete attribute
    values, no external references. The diagram must validate first."""
    diagram = _validated_export_diagram(payload)
    try:
        svg = export_standalone_svg(
            diagram, payload.nodes, accent=payload.accent or ACCENT_DEFAULT)
    except ValueError as exc:  # P12-STRESS: oversized diagram/canvas
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={"Content-Disposition": 'attachment; filename="diagram.svg"',
                 "Cache-Control": "private, no-store"},
    )


@router.post("/diagrams/export-png")
async def export_diagram_png_endpoint(payload: DiagramExportIrIn, user=Depends(get_current_user)):
    """P3-10 — PNG at exactly 2x the SVG canvas, rendered with Pillow
    (declared dependency; works offline, no system rasteriser). The
    diagram must validate first."""
    diagram = _validated_export_diagram(payload)
    try:
        # FIX15-SPEED: Pillow raster at 2x off the event loop
        # (poster export already threadpools its render).
        png = await asyncio.to_thread(
            render_png_2x, diagram, payload.nodes,
            accent=payload.accent or ACCENT_DEFAULT)
    except ValueError as exc:  # P12-STRESS: oversized diagram/canvas
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=png,
        media_type="image/png",
        headers={"Content-Disposition": 'attachment; filename="diagram.png"',
                 "Cache-Control": "private, no-store"},
    )



class StoryIn(BaseModel):
    diagram: dict
    max_steps: int = 50


@router.post("/diagrams/story")
async def diagram_story_endpoint(payload: StoryIn,
                                 user=Depends(get_current_user)):
    """Phase D P3-70 (#19): story walkthrough over an architecture
    diagram — dependency-first steps highlighting one component at a
    time, markdown, and Manim scene code + storyboard steps for the
    motion pipeline (quality 'high' renders 1920x1080 when an engine
    is available; no video is faked here). An invalid diagram is a
    422 with the validation reason."""
    try:
        return diagram_story(payload.diagram, max_steps=payload.max_steps)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
