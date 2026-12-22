"""api_routes/budget_routes.py — budgets + usage ledger API (P7-3).

Owner-scoped throughout; NOT gated by the analytics feature flag or
telemetry opt-in (budgets are enforcement + the owner's own spend
record, D-P73-1). See ``backend/budgets.py`` for the decisions.
"""
from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..budgets import (
    UsageLedgerEntry,
    load_policy,
    policy_has_caps,
    preflight,
    prices_for_model,
    save_policy,
    spend_status,
    usage_analytics,
    worst_case_estimate,
)
from ..database import get_db
from .common import router


def _csv_cell(value):
    # FIX4-SEC: formula injection — provider/model/error text is
    # partly caller/provider-controlled; a cell starting with
    # = + - @ (or tab/CR then one) executes as a formula when
    # the export is opened in a spreadsheet. Prefix with '
    # (the document_export._num precedent).
    if isinstance(value, str) and value.lstrip(" \t\r\n")[:1] in (
            "=", "+", "-", "@"):
        return "'" + value
    return value


class ScopedCapIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_hard_usd: float | None = Field(default=None, ge=0)
    monthly_hard_usd: float | None = Field(default=None, ge=0)


class BudgetPolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_soft_usd: float | None = Field(default=None, ge=0)
    daily_hard_usd: float | None = Field(default=None, ge=0)
    monthly_soft_usd: float | None = Field(default=None, ge=0)
    monthly_hard_usd: float | None = Field(default=None, ge=0)
    on_hard_cap: str = "refuse"
    unknown_price: str = "allow"
    per_provider: dict[str, ScopedCapIn] = Field(default_factory=dict)
    per_model: dict[str, ScopedCapIn] = Field(default_factory=dict)


class PreflightIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=256)
    prompt_chars: int = Field(default=0, ge=0, le=10_000_000)
    max_tokens: int | None = Field(default=None, gt=0, le=128_000)
    budget_confirmed: StrictBool = False  # FIX45-B


async def _status(db: AsyncSession, user_id: str) -> dict[str, Any]:
    policy = await load_policy(db, user_id)
    return {
        "policy": policy,
        "has_caps": policy_has_caps(policy),
        "spend": await spend_status(db, user_id),
    }


@router.get("/budgets")
async def get_budget(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """The caller's budget policy + current day/month spend."""
    return await _status(db, current_user.id)


@router.put("/budgets")
async def put_budget(
    payload: BudgetPolicyIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Replace the caller's budget policy (all-null clears caps)."""
    try:
        await save_policy(db, current_user.id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return await _status(db, current_user.id)


@router.post("/budgets/preflight")
async def budget_preflight(
    payload: PreflightIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Dry-run the worst-case estimate + cap check for one call.

    Records nothing; the same verdict the send path would produce.
    """
    from ..quota_routing import split_model_id

    provider, _litellm = split_model_id(payload.model)
    prices = prices_for_model(payload.model)
    estimate = worst_case_estimate(
        prompt_chars=payload.prompt_chars, max_tokens=payload.max_tokens,
        prices=prices)
    verdict = await preflight(
        db, current_user.id, provider=provider, model=payload.model,
        estimate=estimate, confirmed=payload.budget_confirmed)
    return verdict


@router.get("/budgets/usage")
async def budget_usage(
    days: int = 30,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """All-modality ledger analytics for the caller (p95, cache, …)."""
    return await usage_analytics(db, current_user.id, days=days)


@router.get("/budgets/usage.csv")
async def budget_usage_csv(
    days: int = 30,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """The caller's own ledger rows as CSV (bounded, newest last)."""
    days = max(1, min(int(days), 365))
    since = datetime.now(UTC) - timedelta(days=days)
    # FIX21-SPEED: only the exported columns (10,000 rows max).
    rows = (await db.execute(
        select(
            UsageLedgerEntry.created_at, UsageLedgerEntry.modality,
            UsageLedgerEntry.provider, UsageLedgerEntry.model,
            UsageLedgerEntry.status, UsageLedgerEntry.input_tokens,
            UsageLedgerEntry.output_tokens,
            UsageLedgerEntry.cached_input_tokens,
            UsageLedgerEntry.estimated_cost_usd,
            UsageLedgerEntry.worst_case_cost_usd,
            UsageLedgerEntry.latency_ms,
            UsageLedgerEntry.error_category,
        ).where(
            UsageLedgerEntry.user_id == current_user.id,
            UsageLedgerEntry.created_at >= since,
        ).order_by(UsageLedgerEntry.created_at).limit(10_000)
    )).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "created_at", "modality", "provider", "model", "status",
        "input_tokens", "output_tokens", "cached_input_tokens",
        "estimated_cost_usd", "worst_case_cost_usd", "latency_ms",
        "error_category",
    ])
    for row in rows:
        writer.writerow([
            row.created_at.isoformat() if row.created_at else "",
            _csv_cell(row.modality), _csv_cell(row.provider or ""),
            _csv_cell(row.model or ""), _csv_cell(row.status),
            row.input_tokens if row.input_tokens is not None else "",
            row.output_tokens if row.output_tokens is not None else "",
            row.cached_input_tokens
            if row.cached_input_tokens is not None else "",
            row.estimated_cost_usd
            if row.estimated_cost_usd is not None else "",
            row.worst_case_cost_usd
            if row.worst_case_cost_usd is not None else "",
            row.latency_ms if row.latency_ms is not None else "",
            _csv_cell(row.error_category or ""),
        ])
    return PlainTextResponse(
        buffer.getvalue(), media_type="text/csv",
        headers={"Content-Disposition":
                 'attachment; filename="sangam-usage.csv"'})
