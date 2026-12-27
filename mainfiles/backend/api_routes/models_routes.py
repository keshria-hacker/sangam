"""
api_routes/models_routes.py — model catalogue endpoints.
"""
import asyncio
import hashlib
import json
import time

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
from ..database import AsyncSessionLocal, get_db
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
from backend.conditional_json import (
    canonical_json_body,
    conditional_body,
    conditional_json,
)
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


def _models_response(models, incomplete, request, response, stale=False):
    """FIX2-PERF: an unchanged catalogue revalidates 304/0 B.
    FIX6-SPEED: the catalogue itself is cached (below); a
    stale-while-revalidate answer says so plainly in
    ``X-Sangam-Models-Stale: 1`` so the picker can label it instead
    of pretending it just probed. Headers ride both answers."""
    extra = {}
    if incomplete:
        extra["X-Sangam-Incomplete-Providers"] = ",".join(sorted(incomplete))
    if stale:
        extra["X-Sangam-Models-Stale"] = "1"
    extra = extra or None
    if request is None:
        if extra:
            response.headers.update(extra)
        return models
    answer = conditional_json(
        request, [m.model_dump(mode="json") for m in models],
        extra_headers=extra)
    # Round U-A: never let the browser HTTP-cache store this
    # answer. A stored stale-labelled 200 keeps its
    # X-Sangam-Models-Stale header through later 304s (304 header
    # merge retains fields the 304 omits), so the picker said
    # "while they refresh" forever. The manual ETag conditional
    # above still earns 304/0 B; only storage is refused.
    answer.headers["Cache-Control"] = "private, no-store"
    return answer



# FIX6-SPEED: GET /models probed every linked provider live on
# every boot and every picker open — the slowest cloud catalogue
# (or its timeout) gated the model list, repeatedly, for an answer
# that changes when a key is added/removed or a model is pulled.
# Cache per user with a fingerprint of everything that changes the
# answer (own provider keys, env keys, local/gateway endpoints,
# inaccessible set, combos/aliases settings): a key change is a
# different fingerprint, so it is never served the old catalogue.
# Fresh for 30 s; then stale-while-revalidate for 120 s (answer
# now, labelled stale, one background refresh); after that the
# caller waits for the single-flight refresh. Concurrent callers
# share one probe. Internal list_models callers are untouched.
_CATALOG_FRESH_SECONDS = 30.0
_CATALOG_STALE_SECONDS = 120.0
_CATALOG_CACHE_MAX = 8
_catalog_cache: dict[str, tuple[float, list, frozenset]] = {}
_catalog_inflight: dict[str, asyncio.Task] = {}
# FIX45-D: serialised wire body per catalogue version, keyed by
# the same fingerprint and stamped with the entry's fetched_at
# (a refresh replaces fetched_at, so a stale body can never be
# served for a newer catalogue). Bounded with the catalogue
# cache; bodies are ~100 KB at 400 models.
_catalog_body_cache: dict[str, tuple[float, bytes]] = {}


def reset_model_catalog_cache() -> None:
    """Forget cached catalogues (tests; provider-key changes are
    already fingerprint-visible, this is the hard reset)."""
    _catalog_cache.clear()
    _catalog_body_cache.clear()


async def _catalog_fingerprint(db, user_id: str) -> str | None:
    """Hash of the inputs that change this user's catalogue.

    Returns None when the inputs cannot be read — the caller then
    probes live, exactly as before caching. Key material is only
    ever hashed, never stored or logged.
    """
    try:
        from ..models import UserPreference
        from ..providers.inaccessible import _inaccessible_models
        from ..providers.key_resolver import chosen_key_ciphertexts, get_static_env_key
        from ..providers.mock_provider import mock_enabled

        # FIX22-SPEED: fingerprint the chosen ciphertexts — no
        # Fernet decrypt per provider to earn a cache hit.
        db_keys = await chosen_key_ciphertexts(db, user_id=user_id)
        env_keys = {
            pid: get_static_env_key(pid)
            for pid in ("openai", "anthropic", "nvidia", "together", "groq",
                        "openrouter", "deepseek", "mistral", "gemini",
                        "gateway", "azure")
        }
        pref = await db.get(UserPreference, user_id)
        settings_json = getattr(pref, "settings_json", None) if pref else None
        virtual = {}
        if isinstance(settings_json, str) and settings_json:
            parsed = json.loads(settings_json)
            if isinstance(parsed, dict):
                virtual = {k: parsed.get(k) for k in ("modelCombos", "modelAliases")}
        material = repr((
            str(getattr(db.bind, "url", "")), user_id, sorted(db_keys.items()),
            sorted((k, v) for k, v in env_keys.items() if v),
            settings.OLLAMA_BASE_URL, settings.GATEWAY_BASE_URL,
            sorted(_inaccessible_models), mock_enabled(), virtual,
        ))
        return hashlib.sha256(material.encode()).hexdigest()
    except Exception:  # noqa: BLE001 — unreadable inputs: probe live
        return None


async def _refresh_catalog(key: str, user_id: str) -> tuple[list, frozenset]:
    """One live probe (own session: background refresh outlives the
    request that triggered it), stored under ``key``."""
    async with AsyncSessionLocal() as session:
        models, incomplete = await _fetch_catalog(session, user_id)
    if len(_catalog_cache) >= _CATALOG_CACHE_MAX and key not in _catalog_cache:
        _catalog_cache.clear()
    _catalog_cache[key] = (time.monotonic(), models, frozenset(incomplete))
    return models, frozenset(incomplete)


def _schedule_catalog_refresh(key: str, user_id: str) -> asyncio.Task:
    task = _catalog_inflight.get(key)
    if task is None or task.done():
        task = asyncio.get_running_loop().create_task(
            _refresh_catalog(key, user_id))
        _catalog_inflight[key] = task
        task.add_done_callback(
            lambda _t, k=key: _catalog_inflight.pop(k, None))
    return task


async def _cached_catalog_entry(db, user_id: str, force: bool = False):
    """(key, fetched_at, models, incomplete, stale) — the cached
    entry itself; callers must not mutate ``models``. ``key`` /
    ``fetched_at`` are None on the uncacheable live-probe path."""
    key = await _catalog_fingerprint(db, user_id)
    if key is None:
        models, incomplete = await _fetch_catalog(db, user_id)
        return None, None, models, incomplete, False
    cached = None if force else _catalog_cache.get(key)
    if cached is not None:
        fetched_at, models, incomplete = cached
        age = time.monotonic() - fetched_at
        # Refine E: Ollama is optional. When it is simply not running
        # and no Ollama models are listed, "incomplete" is the normal
        # state — revalidating on every call labelled the catalogue
        # stale forever, so the picker permanently said "Showing the
        # last loaded models while they refresh." Only an incomplete
        # provider with something to recover forces revalidation.
        revalidate = incomplete if any(
            m.provider == "ollama" for m in models) else incomplete - {"ollama"}
        if age < _CATALOG_FRESH_SECONDS and not revalidate:
            return key, fetched_at, models, set(incomplete), False
        if revalidate and age < _CATALOG_FRESH_SECONDS + _CATALOG_STALE_SECONDS:
            # A partial catalogue revalidates at once (labelled
            # stale) instead of sitting "fresh" while a provider
            # recovers or a key gets rejected.
            _schedule_catalog_refresh(key, user_id)
            return key, fetched_at, models, set(incomplete), True
        if age < _CATALOG_FRESH_SECONDS + _CATALOG_STALE_SECONDS:
            _schedule_catalog_refresh(key, user_id)
            return key, fetched_at, models, set(incomplete), True
    models, incomplete = await asyncio.shield(
        _schedule_catalog_refresh(key, user_id))
    entry = _catalog_cache.get(key)
    fetched_at = entry[0] if entry is not None else None
    return key, fetched_at, models, set(incomplete), False


async def _cached_catalog(db, user_id: str, force: bool = False):
    """(models, incomplete, stale) — copies the caller may mutate."""
    _key, _fetched_at, models, incomplete, stale = \
        await _cached_catalog_entry(db, user_id, force=force)
    return [m.model_copy(deep=True) for m in models], incomplete, stale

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
    context windows), cached briefly per user (FIX6-SPEED: 30 s fresh,
    then labelled stale-while-revalidate; a provider-key change is a
    new fingerprint and probes live at once). It is not the static
    catalogue: for fit advice
    and hardware estimates from public model-card sizes, see
    GET /models/catalogue, whose numbers are estimates, not live
    measurements.
    """
    # FIX36-D: the force-refresh header bypasses the catalogue
    # cache and probes every provider with the stored keys (the
    # models/refresh session-only precedent) — a PAT read still
    # gets the cached catalogue, it just cannot force the probe.
    from ..account_security import request_is_pat

    force = bool(request and request.headers.get('x-sangam-refresh') == '1'
                 and not request_is_pat(request))
    if request is None:
        models, incomplete, stale = await _cached_catalog(
            db, user.id, force=force)
        return _models_response(
            models, incomplete, request, response, stale=stale)
    # FIX45-D: serve the catalogue's cached wire body. The old
    # path deep-copied every ModelInfo, model_dumped each copy,
    # canonicalised and hashed the whole list on every boot /
    # picker open — and again to earn a 304 (400 models in the
    # bench: ~48 ms of copy+dump+hash for a 106 KB body, peak
    # ~0.65 MB). The body is serialised once per catalogue
    # version (stamped by fetched_at); bytes, ETag and the
    # stale/incomplete headers are exactly as before.
    key, fetched_at, models, incomplete, stale = \
        await _cached_catalog_entry(db, user.id, force=force)
    extra = {}
    if incomplete:
        extra["X-Sangam-Incomplete-Providers"] = ",".join(
            sorted(incomplete))
    if stale:
        extra["X-Sangam-Models-Stale"] = "1"
    body = None
    if key is not None and fetched_at is not None:
        cached_body = _catalog_body_cache.get(key)
        if cached_body is not None and cached_body[0] == fetched_at:
            body = cached_body[1]
    if body is None:
        body = canonical_json_body(
            [m.model_dump(mode="json") for m in models])
        if key is not None and fetched_at is not None:
            if (len(_catalog_body_cache) >= _CATALOG_CACHE_MAX
                    and key not in _catalog_body_cache):
                _catalog_body_cache.clear()
            _catalog_body_cache[key] = (fetched_at, body)
    answer = conditional_body(request, body, extra_headers=extra or None)
    # Round U-A: no HTTP-cache storage (see _models_response) —
    # a stored stale label survives 304 header merging forever.
    answer.headers["Cache-Control"] = "private, no-store"
    return answer


async def _fetch_catalog(db, user_id: str):
    """The live probe + enrichment (FIX6-SPEED: formerly the whole
    GET /models body; now the cache-miss path)."""
    incomplete: set[str] = set()
    models = [_to_model_info(m) for m in await llm.list_models(db, incomplete=incomplete, user_id=user_id, include_virtual=True)]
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
    return models, incomplete


@router.get("/models/{provider}", response_model=list[ProviderModelEntry])
async def get_provider_models(
    provider: str,
    warm: str | None = None,
    request: Request = None,
    response: Response = None,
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
    from ..account_security import request_is_pat

    is_pat = request is not None and request_is_pat(request)
    if is_pat:
        # P51B7-E: this GET probed live on every call — the
        # non-Ollama branch fetched every linked provider with
        # the stored keys (the /providers twin, uncached), the
        # Ollama branch probed the local engine (the
        # local-engines twin) — so a read PAT could trigger
        # both repeatedly. A PAT now reads the same briefly-
        # cached catalogue GET /models serves it (FIX36-D
        # precedent: cached read, never a forced probe); the
        # session path below is unchanged.
        entries, _incomplete, _stale = await _cached_catalog(
            db, user.id)
    elif provider == "ollama":
        # RJ-B: an empty list cannot distinguish "Ollama running, no
        # models yet" from "Ollama not running" — first-run setup
        # claimed the former either way. Say which, in a header, so
        # the list shape every other caller reads is unchanged.
        incomplete: set[str] = set()
        entries = [_to_model_info(m) for m in
                   await fetch_ollama_models(incomplete=incomplete)]
        if response is not None:
            response.headers["X-Sangam-Ollama-Reachable"] = (
                "0" if "ollama" in incomplete else "1")
    else:
        entries = [_to_model_info(m) for m in await llm.list_models(db, user_id=user.id)]
    # FIX36-D: ?warm= loads a local model into memory — a read
    # PAT listing models must not trigger that load (the
    # models/{engine}/serve session-only precedent). The list
    # itself is unchanged for a PAT.

    if provider == "ollama" and warm and not is_pat:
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
