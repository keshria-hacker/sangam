"""
api_routes/models_routes.py — model catalogue endpoints.
"""
import asyncio

# P34-PERF: fit registers BEFORE models on every load path (lazy
# prefix, backend.api.__getattr__, direct import): its literal
# GET /models/hardware etc. must beat GET /models/{provider} below.
# Importing fit here makes that order dependency-driven, so the
# pair can register lazily together (see backend.lazy_routes).
from . import fit_routes as _fit_routes  # noqa: F401

import httpx
from ..http_client import async_client
from fastapi import Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from .. import llm
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..providers.anthropic import anthropic_chat_capabilities, anthropic_chat_context_window
from ..providers.deepseek_models import DEEPSEEK_CONTEXT_WINDOW, deepseek_chat_capabilities, deepseek_chat_slug
from ..providers.gemini import (
    gemini_accepts_chat_images,
    gemini_chat_auto_reply_tokens,
    gemini_chat_context_window,
    gemini_chat_output_limit,
    gemini_has_separate_output_budget,
    gemini_prefers_default_sampling,
    gemini_reasoning_options,
)
from ..providers.nvidia import nvidia_reasoning_options
from ..providers.openai_models import openai_chat_profile
from backend.providers.model_discovery import fetch_ollama_models
from ..providers.ollama import (
    ollama_chat_capabilities,
    read_model_details,
    schedule_ollama_preload,
)
from backend.conditional_json import conditional_json
from ..response_events import ModelCapabilities
from ..schemas import ModelInfo, ProviderModelEntry
from .common import router


def _to_model_info(model) -> ModelInfo:
    """Normalize a provider model (dataclass *or* dict) into the wire schema."""
    if isinstance(model, dict):
        return ModelInfo(
            id=model["id"],
            name=model.get("name") or model["id"],
            provider=model.get("provider") or model.get("provider_id", ""),
            provider_label=model.get("provider_label"),
            litellm_id=model.get("litellm_id") or model["id"],
            context_window=model.get("context_window"),
            input_price_per_token_usd=model.get("input_price_per_token_usd"),
            output_price_per_token_usd=model.get("output_price_per_token_usd"),
            capabilities=model.get("capabilities"),
        )
    return ModelInfo(
        id=model.id,
        name=model.name,
        provider=getattr(model, "provider", None) or getattr(model, "provider_id", ""),
        provider_label=getattr(model, "provider_label", None),
        litellm_id=getattr(model, "litellm_id", None) or model.id,
        context_window=getattr(model, "context_window", None),
        input_price_per_token_usd=getattr(model, "input_price_per_token_usd", None),
        output_price_per_token_usd=getattr(model, "output_price_per_token_usd", None),
        capabilities=getattr(model, "capabilities", None),
    )


def _models_response(models, incomplete, request, response):
    """FIX2-PERF: the catalogue is fetched on every boot / picker open
    and shipped in full even when unchanged. It still probes live
    (freshness unchanged); an unchanged answer revalidates 304/0 B.
    The incomplete-providers header rides both answers."""
    extra = ({"X-Sangam-Incomplete-Providers": ",".join(sorted(incomplete))}
             if incomplete else None)
    if request is None:
        if extra:
            response.headers.update(extra)
        return models
    return conditional_json(
        request, [m.model_dump(mode="json") for m in models],
        extra_headers=extra)


@router.get("/models", response_model=list[ModelInfo])
async def get_models(
    response: Response,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
    request: Request = None,
):
    """Get all selectable models from every linked provider.

    REF-11 (D-REF-11-A4): this is the *live* list — models your linked
    providers can actually serve right now (with live capabilities and
    context windows). It is not the static catalogue: for fit advice
    and hardware estimates from public model-card sizes, see
    GET /models/catalogue, whose numbers are estimates, not live
    measurements.
    """
    incomplete: set[str] = set()
    models = [_to_model_info(m) for m in await llm.list_models(db, incomplete=incomplete, user_id=user.id, include_virtual=True)]
    ollama_models = []
    for model in models:
        if model.provider == "anthropic":
            model.capabilities = anthropic_chat_capabilities(model.litellm_id, model.capabilities)
            model.context_window = anthropic_chat_context_window(model.litellm_id, model.context_window)
        if model.provider == "openai" and (profile := openai_chat_profile(model.litellm_id)):
            model.capabilities = profile.capabilities(model.capabilities)
            model.context_window = model.context_window or profile.context_window
        if model.provider == "deepseek" and (slug := deepseek_chat_slug(model.litellm_id)):
            if model.capabilities is None or model.capabilities.reasoning_efforts is None:
                model.capabilities = deepseek_chat_capabilities(slug)
            model.context_window = model.context_window or DEEPSEEK_CONTEXT_WINDOW
        if model.provider in {"gemini", "nvidia"}:
            options = {}
            if model.provider == "nvidia":
                options = nvidia_reasoning_options(model.litellm_id, settings.NVIDIA_NIM_BASE_URL)
            elif model.provider == "gemini":
                options = gemini_reasoning_options(model.litellm_id)
            capabilities = model.capabilities or ModelCapabilities()
            gemini_images = model.provider == "gemini" and gemini_accepts_chat_images(model.litellm_id)
            model.capabilities = capabilities.model_copy(update={
                "reasoning": capabilities.reasoning or bool(options), "reasoning_efforts": list(options),
                "vision": capabilities.vision or gemini_images,
                "chat_image_input": capabilities.chat_image_input or gemini_images,
            })
            if model.provider == "gemini":
                model.context_window = gemini_chat_context_window(model.litellm_id, model.context_window)
                model.capabilities.auto_reply_tokens = gemini_chat_auto_reply_tokens(model.litellm_id)
                model.capabilities.separate_output_budget = gemini_has_separate_output_budget(model.litellm_id)
                model.capabilities.max_output_tokens = gemini_chat_output_limit(
                    model.litellm_id, model.capabilities.max_output_tokens,
                )
                if gemini_prefers_default_sampling(model.litellm_id):
                    model.capabilities.temperature_adjustable = False
        if model.provider == "ollama":
            model.capabilities = ollama_chat_capabilities({})
            ollama_models.append(model)

    if ollama_models:
        base_url = settings.OLLAMA_BASE_URL.rstrip("/")
        limits = httpx.Limits(max_connections=6)
        async with async_client(timeout=settings.HTTP_PROBE_TIMEOUT_SECONDS, limits=limits) as client:
            async def enrich(model: ModelInfo) -> None:
                name = model.litellm_id.removeprefix("ollama/")
                details = await read_model_details(client, base_url, name)
                model.capabilities = ollama_chat_capabilities(details)

            try:
                async with asyncio.timeout(2.0):
                    await asyncio.gather(*(enrich(model) for model in ollama_models))
            except TimeoutError:
                # The model list remains usable with the metadata already returned.
                pass
    return _models_response(models, incomplete, request, response)


@router.get("/models/{provider}", response_model=list[ProviderModelEntry])
async def get_provider_models(
    provider: str,
    warm: str | None = None,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get the selectable models that belong to one provider.

    P51-FIX: ``?warm=<model>`` (Ollama only) also preloads that local
    model in the background when it is one of the installed models,
    so selecting it in the picker does not leave the first message
    paying the cold load (owner laptop: 47 s for "hi").

    FIX5-SPEED: the Ollama branch used to build its answer from
    ``llm.list_models`` — a live probe of *every* linked provider —
    then throw all but the Ollama rows away. The preload therefore
    only started after the slowest cloud catalogue answered (or
    timed out), defeating the warm-up overlap, and setup's plain
    ``GET /models/ollama`` paid the same full probe. Ollama rows
    come from the same ``fetch_ollama_models`` the full catalogue
    uses, so the answer is identical; only the wasted probes go."""
    if provider == "ollama":
        entries = [_to_model_info(m) for m in await fetch_ollama_models()]
    else:
        entries = [_to_model_info(m) for m in await llm.list_models(db, user_id=user.id)]
    if provider == "ollama" and warm:
        installed = {
            m.litellm_id.removeprefix("ollama/")
            for m in entries if m.provider == "ollama"
        }
        if warm in installed:
            schedule_ollama_preload(warm)
    return [
        ProviderModelEntry(id=m.id, name=m.name, provider=m.provider)
        for m in entries
        if m.provider == provider
    ]
