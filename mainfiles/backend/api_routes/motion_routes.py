"""
api_routes/motion_routes.py — Motion explainer studio API (P3-41).

GET /motion/engines    engine availability (manim-ce / manimgx / ffmpeg)
GET /motion/templates   starter scenes (single source of truth — the
                       studio fetches them, never a stale frontend copy)
Rendering itself rides POST /media-jobs kind="motion" (no new table,
no Alembic revision).
"""
from __future__ import annotations

import asyncio

from backend.auth import get_current_user
from backend.motion_explainer import MOTION_TEMPLATES, detect_engines
from fastapi import Depends

from .common import router


@router.get("/motion/engines")
async def motion_engines(user=Depends(get_current_user)):
    """What can actually render on this machine (D-P341-2/4).

    ``manimgx`` reports unavailable with the exact reason (needs
    Python >= 3.13); ``manim-ce`` reports available only when the
    engine python really has manim. The studio shows this before the
    user writes a scene, so an unavailable engine is visible up front
    instead of failing a render.
    """
    # FIX12-PERF: interpreter probes are subprocess work; never
    # on the event loop (60 s cache inside detect_engines).
    return await asyncio.to_thread(detect_engines)


@router.get("/motion/templates")
async def motion_templates(user=Depends(get_current_user)):
    """Starter scenes (D-P341-7) — Text-only, no Tex (no latex binary)."""
    return {"templates": MOTION_TEMPLATES}
