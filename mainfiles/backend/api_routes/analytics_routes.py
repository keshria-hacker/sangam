"""
api_routes/analytics_routes.py — private analytics dashboard API.

Opt-in via FEATURE_ANALYTICS. Only the requesting user's own aggregates
are exposed; raw events never leave the backend.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated
import json

from fastapi import Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from ..analytics import events, get_stats, record_event
from ..analytics.stats import get_chat_usage
from ..auth import get_current_user
from ..feature_flags import is_enabled
from ..database import get_db
from .common import router

# OPT-7 (D-OPT7-7): absolute imports (the OPT-4 precedent) so the new
# names add no TID252 relative-import findings to this file.
from backend.analytics.events import is_telemetry_opted_in
from backend.models import UserPreference


def _require_analytics() -> None:
    if not is_enabled("analytics"):
        raise HTTPException(status_code=404, detail="Analytics are not enabled")


RenderCount = Annotated[int, Field(ge=0, le=100_000)]


class ChatStreamSample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    missing_events: Annotated[int, Field(ge=0, le=1_000_000)] | None
    render_updates: RenderCount
    slow_render_updates: RenderCount
    frame_samples: RenderCount = 0
    delayed_frames: RenderCount = 0

    @model_validator(mode="after")
    def validate_sample(self):
        if self.slow_render_updates > self.render_updates:
            raise ValueError("Slow updates cannot exceed total updates.")
        if not self.delayed_frames <= self.frame_samples <= self.render_updates:
            raise ValueError("Delayed frames cannot exceed sampled frames or measured updates.")
        if self.missing_events is None and self.render_updates == 0:
            raise ValueError("A stream sample must contain a measurement.")
        return self


@router.post("/analytics/chat-stream")
async def record_chat_stream(
    sample: ChatStreamSample,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Record bounded counts without reply text, identifiers or raw timings.

    OPT-7 (D-OPT7-7): a 204 means "recorded" to every caller, so it is
    returned ONLY when the sample was actually stored. When the caller
    is not opted in (or the store fails) the response is 200 with
    ``{"recorded": false, "reason": ...}`` — honest, and still
    non-breaking: analytics never throws into the product path.
    """
    _require_analytics()
    pref = await db.get(UserPreference, current_user.id)
    if not is_telemetry_opted_in(pref.settings_json if pref else None):
        return JSONResponse(status_code=200, content={
            "recorded": False, "reason": "not_opted_in",
            "detail": "Usage analytics are not opted in for this account. "
                      "Turn on Usage analytics in Settings to record stream samples.",
        })
    stored = await record_event(db, current_user.id, events.CHAT_STREAM_SAMPLE, sample.model_dump())
    if not stored:
        return JSONResponse(status_code=200, content={
            "recorded": False, "reason": "record_failed",
            "detail": "The stream sample could not be stored. Nothing was recorded.",
        })
    return Response(status_code=204)


@router.get("/analytics/my-events")
async def analytics_my_events(
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Inspection path for the caller's own recorded telemetry (SG-0174).

    Returns exactly what was recorded about this account — event type plus
    the stored properties — newest first. This is the local-only record:
    nothing is ever sent anywhere else. Only the caller's own rows, only
    when the analytics feature flag is on (events cannot exist otherwise).
    """
    from sqlalchemy import desc, select

    from ..models import AnalyticsEvent

    _require_analytics()
    limit = max(1, min(limit, 100))
    rows = (
        await db.execute(
            select(AnalyticsEvent)
            .where(AnalyticsEvent.user_id == current_user.id)
            .order_by(desc(AnalyticsEvent.created_at))
            .limit(limit)
        )
    ).scalars().all()
    events_out = []
    for row in rows:
        try:
            properties = json.loads(row.properties) if row.properties else {}
        except (ValueError, TypeError):
            properties = {}
        events_out.append({
            "id": row.id,
            "event_type": row.event_type,
            "properties": properties if isinstance(properties, dict) else {},
            "created_at": row.created_at.isoformat() if row.created_at else None,
        })
    return {"events": events_out, "limit": limit}


@router.get("/analytics/stats")
async def analytics_stats(
    days: int = 14,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Aggregate usage stats for the current user (last N days)."""
    _require_analytics()
    days = max(1, min(days, 90))
    return await get_stats(db, current_user.id, days=days)


@router.get("/analytics/summary")
async def analytics_summary(
    days: int = 14,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Report the current account's opted-in Chat usage within one date range."""
    _require_analytics()
    days = max(1, min(days, 90))
    since = datetime.now(UTC) - timedelta(days=days)
    usage = await get_chat_usage(db, current_user.id, since)
    return {"days": days, "summary": usage["summary"]}


# ------------------------------------------- P8-MISC-1 telemetry contract
@router.get("/telemetry/contract")
async def telemetry_contract(current_user=Depends(get_current_user)):
    """Vendor-neutral telemetry contract v1: JSON schema + declared
    fields + what is never collected."""
    from ..contracts import (TELEMETRY_CONTRACT_VERSION,
                             telemetry_json_schema)
    return {
        "contract_version": TELEMETRY_CONTRACT_VERSION,
        "schema": telemetry_json_schema(),
        "never_collected": ["prompt/message content", "provider keys",
                            "user identifiers", "file contents"],
        "note": ("Recording stays opt-in (analyticsOptIn); this "
                 "endpoint only publishes the contract shape."),
    }


class TelemetryConformanceIn(BaseModel):
    payload: dict


@router.post("/telemetry/conformance")
async def telemetry_conformance(payload: TelemetryConformanceIn,
                                current_user=Depends(get_current_user)):
    """Check an external telemetry payload against contract v1.
    Violations are named; nothing is stored."""
    from ..contracts import validate_telemetry_conformance
    return validate_telemetry_conformance(payload.payload)
