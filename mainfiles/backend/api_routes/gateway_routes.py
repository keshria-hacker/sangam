"""
api_routes/gateway_routes.py — Sangam-native Smart gateway management.

Smart gateway is a self-hosted AI gateway (or cloud) that aggregates 290+
providers behind one OpenAI-compatible endpoint. Sangam uses it to
auto-discover LLMs: once configured here, its models appear in the model
selector automatically. This is Sangam's own UI/API — not Smart gateway's
dashboard.
"""
from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from .. import llm
from ..database import get_db
from ..models import ProviderKey
from ..providers.model_discovery import fetch_models_from_provider
from ..gateway_config import (
    DEFAULT_CLOUD_ENDPOINT,
    DEFAULT_LOCAL_ENDPOINT,
    get_endpoint,
    set_endpoint,
)
from .common import router


class GatewayConfigIn(BaseModel):
    endpoint: str | None = None
    api_key: str | None = None


class GatewayStatusOut(BaseModel):
    endpoint: str
    has_key: bool
    reachable: bool
    model_count: int
    is_default_local: bool


def _get_key(db_key: ProviderKey | None) -> str | None:
    if db_key:
        from ..security import decrypt_field
        try:
            return decrypt_field(db_key.api_key_encrypted)
        except Exception:
            return None
    return None


@router.get("/gateway/status", response_model=GatewayStatusOut)
async def gateway_status(db: AsyncSession = Depends(get_db)):
    """Return Smart gateway configuration + reachability + model count."""
    endpoint = get_endpoint()
    db_key = await db.get(ProviderKey, "gateway")
    has_key = _get_key(db_key) is not None

    reachable = False
    model_count = 0
    if has_key:
        try:
            import httpx
            async with httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client:
                r = await client.get(
                    f"{endpoint}/models",
                    headers={"Authorization": f"Bearer {_get_key(db_key)}"},
                )
                if r.status_code == 200:
                    reachable = True
                    data = r.json()
                    models = data.get("data", []) if isinstance(data, dict) else []
                    model_count = len(models) if isinstance(models, list) else 0
        except Exception:
            pass

    return GatewayStatusOut(
        endpoint=endpoint,
        has_key=has_key,
        reachable=reachable,
        model_count=model_count,
        is_default_local=endpoint == DEFAULT_LOCAL_ENDPOINT,
    )


@router.post("/gateway/config", response_model=GatewayStatusOut)
async def gateway_config(payload: GatewayConfigIn, db: AsyncSession = Depends(get_db)):
    """Set the Smart gateway endpoint and/or API key (Sangam-native, stored locally)."""
    if payload.endpoint:
        try:
            set_endpoint(payload.endpoint)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.api_key:
        from ..security import encrypt_field
        existing = await db.get(ProviderKey, "gateway")
        enc = encrypt_field(payload.api_key.strip())
        if existing:
            existing.api_key_encrypted = enc
        else:
            db.add(ProviderKey(provider_id="gateway", api_key_encrypted=enc))
        await db.commit()
    return await gateway_status(db)


@router.post("/gateway/sync")
async def gateway_sync(db: AsyncSession = Depends(get_db)):
    """Force a model sync from Smart gateway; returns the discovered models."""
    config = llm.registry.get_config("gateway")
    if config is None:
        raise HTTPException(status_code=404, detail="Smart gateway provider not registered")
    db_key = await db.get(ProviderKey, "gateway")
    api_key = _get_key(db_key)
    if not api_key:
        raise HTTPException(status_code=400, detail="No Smart gateway API key saved")
    try:
        models = await fetch_models_from_provider(api_key, config)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sync failed: {exc}") from exc
    return {
        "count": len(models),
        "models": [{"id": m.id, "name": m.name} for m in models[:100]],
    }
