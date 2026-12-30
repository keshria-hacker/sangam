"""
api_routes/gateway_routes.py — Sangam-native Smart gateway management.

Smart gateway is a self-hosted AI gateway (or cloud) that aggregates 290+
providers behind one OpenAI-compatible endpoint. Sangam uses it to
auto-discover LLMs: once configured here, its models appear in the model
selector automatically. This is Sangam's own UI/API — not Smart gateway's
dashboard.
"""
import logging

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

from .. import llm
from ..auth import get_current_user
from ..contracts import redact_error_message
from ..database import get_db
from ..http_client import async_client  # P9-PERF: shared SSL context
from ..models import ProviderKey
from ..provider_keys import (
    audit_provider_key,
    clean_pasted_api_key,
    get_owned_provider_key_row,
)
from ..providers.model_discovery import fetch_models_from_provider
from ..gateway_config import (
    DEFAULT_LOCAL_ENDPOINT,
    get_endpoint,
    set_endpoint,
)
from .common import router


class GatewayConfigIn(BaseModel):
    endpoint: str | None = None
    # RAQ-B: same cleaned-key cap as provider keys — raw room
    # for a paste label, cleaned key held to 500, plainly.
    api_key: str | None = Field(default=None, max_length=1024)

    @field_validator("api_key")
    @classmethod
    def _api_key_cleaned(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_pasted_api_key(value)
        if len(cleaned) > 500:
            raise ValueError(
                "That key is too long to be a gateway key — "
                "paste just the key itself and try again.")
        return cleaned or None


class GatewayStatusOut(BaseModel):
    endpoint: str
    has_key: bool
    reachable: bool
    model_count: int
    is_default_local: bool


@router.get("/gateway/status", response_model=GatewayStatusOut)
async def gateway_status(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Return Smart gateway configuration + reachability + model count.

    Per-account (SG-0094 / SG-0147): the key is resolved through the
    user-scoped resolver — the caller's own ``gateway`` key, else the
    operator env key — never a legacy row and never another account's
    key. (The old code read the DB row directly with no env fallback,
    unlike the LLM path; that divergence is closed here.)
    """
    endpoint = get_endpoint()
    api_key = await llm.resolve_api_key("gateway", db, user_id=user.id)
    has_key = api_key is not None

    reachable = False
    model_count = 0
    if has_key:
        try:
            async with async_client(timeout=5.0, follow_redirects=False) as client:
                r = await client.get(
                    f"{endpoint}/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if r.status_code == 200:
                    reachable = True
                    data = r.json()
                    models = data.get("data", []) if isinstance(data, dict) else []
                    model_count = len(models) if isinstance(models, list) else 0
        except Exception as exc:
            # P4-B2 (P2-11): the probe failure is the cause the user
            # sees as "unreachable" — log it so the cause is
            # observable instead of indistinguishable from down.
            logger.warning("Gateway probe failed: %s", exc)

    return GatewayStatusOut(
        endpoint=endpoint,
        has_key=has_key,
        reachable=reachable,
        model_count=model_count,
        is_default_local=endpoint == DEFAULT_LOCAL_ENDPOINT,
    )


@router.post("/gateway/config", response_model=GatewayStatusOut)
async def gateway_config(
    payload: GatewayConfigIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Set the Smart gateway endpoint and/or API key (Sangam-native, stored locally).

    Per-account: the key is stored as the caller's own ``gateway`` row
    (a legacy row is left in place — re-entry creates an owned row).
    The endpoint itself is installation-wide configuration, unchanged.
    """
    if payload.endpoint:
        try:
            set_endpoint(payload.endpoint)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    if payload.api_key:
        from ..security import encrypt_field
        cleaned_key = clean_pasted_api_key(payload.api_key)
        if not cleaned_key:
            raise HTTPException(
                status_code=422,
                detail="Paste the gateway key first — nothing was saved.")
        existing = await get_owned_provider_key_row(db, "gateway", user.id)
        enc = encrypt_field(cleaned_key)
        if existing:
            existing.api_key_encrypted = enc
        else:
            db.add(ProviderKey(provider_id="gateway", user_id=user.id, api_key_encrypted=enc))
        audit_provider_key(db, user_id=user.id, action="provider_key.set", provider_id="gateway")
        await db.commit()
    return await gateway_status(db, user)


@router.post("/gateway/sync")
async def gateway_sync(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Force a model sync from Smart gateway; returns the discovered models."""
    config = llm.registry.get_config("gateway")
    if config is None:
        raise HTTPException(status_code=404, detail="Smart gateway provider not registered")
    api_key = await llm.resolve_api_key("gateway", db, user_id=user.id)
    if not api_key:
        raise HTTPException(status_code=400, detail="No Smart gateway API key saved")
    try:
        models = await fetch_models_from_provider(api_key, config)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sync failed: {redact_error_message(str(exc))}") from exc
    return {
        "count": len(models),
        "models": [{"id": m.id, "name": m.name} for m in models[:100]],
    }
