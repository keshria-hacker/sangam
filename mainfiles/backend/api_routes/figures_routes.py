"""
api_routes/figures_routes.py — SVG isometric explainer figures (Phase 3
P3-23, reference #89 wheresryan22/anatomy, ADAPT, SVG-only).

GET  /figures/examples            built-in example figures (slug/title/concept)
GET  /figures/examples/{slug}     one example figure model (validated before serving)
POST /figures/validate            audit a figure model — 200 with the report,
                                  valid:false when the self-audit fails
"""
from __future__ import annotations

from fastapi import Depends, HTTPException
from pydantic import BaseModel

from ..auth import get_current_user
from ..isometric_figures import FIGURE_EXAMPLE_INDEX, FIGURE_EXAMPLES, validate_figure
from .common import router


@router.get("/figures/examples")
async def list_figure_examples(user=Depends(get_current_user)):
    return {"examples": FIGURE_EXAMPLE_INDEX}


@router.get("/figures/examples/{slug}")
async def get_figure_example(slug: str, user=Depends(get_current_user)):
    model = FIGURE_EXAMPLES.get(slug)
    if model is None:
        raise HTTPException(status_code=404, detail="That figure example could not be found.")
    report = validate_figure(model)
    if not report["valid"]:
        raise HTTPException(status_code=500, detail="The built-in figure example failed its own self-audit.")
    return {"slug": slug, "model": model, "audit": report}


class FigureValidateIn(BaseModel):
    model: dict


@router.post("/figures/validate")
async def validate_figure_endpoint(payload: FigureValidateIn, user=Depends(get_current_user)):
    """Audit a figure model and report the result. Always 200: the audit
    report is the answer (``valid: false`` + issues when the model fails
    its self-audit). Saving is the gate — ``POST /api/artifacts`` with
    ``type: "figure"`` turns a failed audit into a 422."""
    return validate_figure(payload.model)
