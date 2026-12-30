"""
api_routes/providers_routes.py — provider key management, live model refresh,
web search, and inaccessible-model maintenance endpoints.

P3-28 (#31 open-notebook, ADAPT): provider role defaults — after a
provider key tests successfully, "auto-assign defaults" records which
catalogue model serves the language role and which (if any) serves the
embedding role. The language default is consulted by
``providers.default_model_id``; the embedding default is recorded only
(Sangam embeddings stay local ONNX MiniLM — wiring provider embeddings
into the Chroma embedding function is out of scope). The model now
lives in ``backend/models.py`` (moved in the Phase 3 close-out
re-baseline — the provider layer must not import the HTTP layer,
SG-0131); it needs one Alembic revision (coordinator adds it).
"""
from datetime import UTC, datetime

from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import llm, websearch
from ..auth import get_current_user
from ..config import APP_VERSION, PROJECT_ROOT, settings
from ..database import get_db
from ..models import ProviderKey, ProviderRoleDefault
from ..schemas import (
    ProviderKeyEntryOut,
    ProviderKeyIn,
    ProviderKeyOut,
    ProviderKeyPatchIn,
    ProviderModelEntry,
    ProviderStatus,
    RefreshModelsOut,
)
from .common import account_allows_web_search, logger, router


def _role_default_out(row: ProviderRoleDefault) -> dict:
    return {
        "provider_id": row.provider_id,
        "language_model": row.language_model,
        "embedding_model": row.embedding_model,
        "embedding_source": row.embedding_source,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _pick_role_models(provider_id: str, models: list[dict]) -> tuple[str | None, str | None, str]:
    """P3-28: deterministic role pick over a tested catalogue.
    Language = first model whose id does not contain "embed";
    embedding = first model whose id does (case-insensitive).
    Without an embedding model the embedding role stays local."""
    language = None
    embedding = None
    for model in models:
        raw = str(model.get("id", ""))
        if not raw:
            continue
        app_id = f"{provider_id}::{raw}"
        if "embed" in raw.lower():
            if embedding is None:
                embedding = app_id
        elif language is None:
            language = app_id
    return language, embedding, ("provider" if embedding else "local")


@router.get("/settings/providers", response_model=list[ProviderKeyOut])
async def list_provider_keys(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Return ALL known providers with their key status and human-readable
    label. Unlike /api/providers (which only shows linked providers), this
    endpoint is used by the Settings UI to let users manage keys for any
    provider — linked or not.

    Per-account (SG-0094 / SG-0147): a caller sees only their own keys
    (masked) plus legacy presence — a legacy row is reported as
    ``legacy=True`` with NO masked fragment, since the viewer does not
    own that key and it is never resolved for them.
    """
    from ..provider_keys import (
        key_entry_out,
        list_model_lockouts,
        list_provider_key_rows,
        primary_order,
    )

    db_keys = await llm.get_db_keys(db, user_id=user.id)
    rows = await list_provider_key_rows(db, user.id)
    legacy_ids = {row.provider_id for row in rows if row.user_id is None}
    # P7-5: the caller's pool per provider + active model lockouts,
    # so Settings shows every key's honest state (healthy / cooldown
    # / terminal / disabled / model-locked), masked only.
    pools: dict[str, list] = {}
    for row in rows:
        if row.user_id == user.id:
            pools.setdefault(row.provider_id, []).append(row)
    lockouts = await list_model_lockouts(db, user.id)
    lockouts_by_key: dict[str, list] = {}
    for lock in lockouts:
        if lock.provider_key_id:
            lockouts_by_key.setdefault(lock.provider_key_id, []).append(lock)

    def _entries(pid: str) -> list[ProviderKeyEntryOut]:
        return [ProviderKeyEntryOut(**key_entry_out(
            row, lockouts_by_key.get(row.id, [])))
            for row in primary_order(pools.get(pid, []))]

    out = []
    for pid, meta in llm.list_providers_static().items():
        if meta["local"]:
            continue
        entries = _entries(pid)
        db_key = db_keys.get(pid)
        if db_key:
            masked = f"{db_key[:6]}···{db_key[-4:]}" if len(db_key) > 10 else "···"
            out.append(ProviderKeyOut(
                provider_id=pid, label=meta["label"], linked=True,
                masked_key=masked, keys=entries, key_count=len(entries)))
        elif pid in legacy_ids:
            out.append(ProviderKeyOut(provider_id=pid, label=meta["label"], linked=True, masked_key=None, legacy=True))
        elif meta["env_key_set"]:
            out.append(ProviderKeyOut(provider_id=pid, label=meta["label"], linked=True, masked_key="(from .env)"))
        else:
            out.append(ProviderKeyOut(provider_id=pid, label=meta["label"], linked=False, masked_key=None))
    return out


@router.put("/settings/providers/{provider_id}/key", response_model=ProviderKeyOut)
async def set_provider_key(
    provider_id: str, payload: ProviderKeyIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Link a provider API key from the Settings UI (stored encrypted).

    Per-account: the key is stored as the caller's own row. Another
    account's row is never overwritten, and a legacy row is left in
    place — re-entry creates an owned row, it does not silently
    re-assign the legacy one. Writes a ``provider_key.set`` audit row.
    """
    from ..provider_keys import (
        audit_provider_key,
        clean_pasted_api_key,
        get_owned_provider_key_row,
        mask_key,
    )
    from ..providers.config_validation import validate_provider_configuration

    # SG-0541: the shared per-provider validation is the live check for
    # a registered id and for local runtimes (same 404/400 as before,
    # in the same order — the blank-key 422 still comes after them).
    report = validate_provider_configuration(provider_id, api_key=clean_pasted_api_key(payload.api_key))
    if not report.checks.get("registered"):
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider_id}")
    if report.checks.get("local"):
        raise HTTPException(status_code=400, detail="Local runtimes don't use an API key")

    api_key = clean_pasted_api_key(payload.api_key)
    if not api_key:
        raise HTTPException(status_code=422, detail="API key cannot be blank")

    static = llm.list_providers_static()

    from ..provider_keys import clear_key_health, clear_model_lockouts

    existing = await get_owned_provider_key_row(db, provider_id, user.id)
    if existing:
        existing.api_key = api_key
        if payload.label:
            existing.label = payload.label.strip()
        # P7-5: re-entering a key is the operator fixing it — a
        # terminal/cooled/locked primary becomes selectable again.
        clear_key_health(existing)
        existing.enabled = True
        await clear_model_lockouts(
            db, user_id=user.id, provider_key_id=existing.id)
        _clear_chain_connection(user.id, provider_id, existing.id)
    else:
        db.add(ProviderKey(
            provider_id=provider_id, user_id=user.id, api_key=api_key,
            label=payload.label.strip(), priority=payload.priority))
    audit_provider_key(db, user_id=user.id, action="provider_key.set", provider_id=provider_id)
    await db.commit()

    return ProviderKeyOut(provider_id=provider_id, label=static[provider_id]["label"], linked=True, masked_key=mask_key(api_key))


@router.post("/settings/providers/{provider_id}/key/test", response_model=RefreshModelsOut)
async def test_provider_key(
    provider_id: str, payload: ProviderKeyIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Test a candidate provider key WITHOUT persisting it (REF-3 / D-REF-19d).

    First-run honesty: a key that fails its test must not be stored. The
    wizard calls this endpoint first and only PUTs the key after a
    successful test, so a rejected key never lands in the database and
    never writes a ``provider_key.set`` audit row. The probe logic is the
    same as the refresh endpoint's (SG-0397): an empty catalogue fetch is
    followed by a key probe so a rejected key is distinguishable from an
    empty catalogue or an unreachable provider.
    """
    from ..provider_keys import clean_pasted_api_key
    from ..providers.config_validation import validate_provider_configuration

    # Same validation order as the PUT (SG-0541): unknown provider 404,
    # local runtimes 400, blank key 422.
    api_key = clean_pasted_api_key(payload.api_key)
    report = validate_provider_configuration(provider_id, api_key=api_key)
    if not report.checks.get("registered"):
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider_id}")
    if report.checks.get("local"):
        raise HTTPException(status_code=400, detail="Local runtimes don't use an API key")

    if not api_key:
        raise HTTPException(status_code=422, detail="API key cannot be blank")

    return await _test_provider_key_models(provider_id, api_key)


# RK-B: one plain reason word per probe outcome, so setup/Settings
# can say "no credits" vs "check your connection" instead of one
# generic failure for every shape.
_PROBE_REASONS = {
    "invalid_key": "key_invalid",
    "no_credits": "no_credits",
    "rate_limited": "rate_limited",
    "unreachable": "unreachable",
}


def _probe_reason(outcome: str) -> str:
    return _PROBE_REASONS.get(outcome, "provider_error")


async def _test_provider_key_models(provider_id: str, api_key: str) -> RefreshModelsOut:
    """P3-28: shared key test behind the key-test endpoint and
    auto-assign — one fetch-then-probe behaviour (SG-0397): an empty
    catalogue fetch is followed by a key probe so a rejected key is
    distinguishable from an empty catalogue or an unreachable
    provider. Never raises for a transient blip (success=False)."""
    config = llm.registry.get_config(provider_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Provider not found")

    try:
        models = await llm.fetch_models_from_provider(
            api_key=api_key,
            endpoint_url=config.model_endpoint,
            provider_id=provider_id,
            provider_label=config.label,
            auth_type=config.auth_type,
            auth_header_name=config.auth_header_name or "x-api-key",
            query_key=config.query_key,
            json_path=config.json_path,
            id_field=config.id_field,
            strip_prefix=config.strip_prefix or "",
            extra_headers=config.extra_headers,
            timeout_seconds=20.0,
        )
        if not models:
            from ..providers.model_discovery import probe_provider_key  # noqa: PLC0415 — lazy: discovery imports httpx

            probe = await probe_provider_key(api_key, config)
            if probe.outcome != "valid":
                # The key was NOT proven usable, so the test fails and
                # nothing is persisted; the reason says which failure
                # it was (rejected / no credits / limiting / offline /
                # provider trouble) instead of one generic shrug.
                return RefreshModelsOut(
                    provider_id=provider_id, success=False, count=0, models=[],
                    key_invalid=probe.outcome == "invalid_key",
                    reason=_probe_reason(probe.outcome),
                )
        return RefreshModelsOut(
            provider_id=provider_id,
            success=True,
            count=len(models),
            models=[ProviderModelEntry(**m) for m in models],
            # Accepted key, empty catalogue: proved the key, not a
            # usable model — the UI must not claim "connected".
            reason="" if models else "empty",
        )
    except Exception as exc:  # noqa: BLE001 — never 5xx on a transient blip
        logger.warning("test_provider_key(%s) failed: %s", provider_id, exc)
        return RefreshModelsOut(
            provider_id=provider_id, success=False, count=0, models=[],
            reason="provider_error")


@router.post("/settings/providers/{provider_id}/auto-assign")
async def auto_assign_provider_defaults(
    provider_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P3-28 (#31 open-notebook, ADAPT): test the linked key, then
    assign language/embedding roles automatically — open-notebook's
    "Auto-assign Defaults" pattern. A failing test assigns NOTHING
    (``success: false``, no row written). Language = first
    non-embedding catalogue model; embedding = first model with
    "embed" in its id, else the role stays local. The stored language
    model is consulted by ``providers.default_model_id``."""
    from ..providers.config_validation import validate_provider_configuration  # noqa: PLC0415 — lazy: matches the key endpoints' pattern

    report = validate_provider_configuration(provider_id, api_key="x")
    if not report.checks.get("registered"):
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider_id}")
    if report.checks.get("local"):
        raise HTTPException(status_code=400, detail="Local runtimes don't use an API key")

    keys = await llm.get_db_keys(db, user_id=user.id)
    api_key = keys.get(provider_id)
    if not api_key:
        raise HTTPException(status_code=400, detail="No API key linked for this provider")

    result = await _test_provider_key_models(provider_id, api_key)
    # RK-B: an accepted key listing no models assigns nothing —
    # claiming defaults were picked would be a lie.
    if not result.success or not result.models:
        return {"provider_id": provider_id, "success": False,
                "count": 0, "models": [],
                "key_invalid": result.key_invalid,
                "reason": result.reason, "assigned": None}
    raw_models = [{"id": m.id, "name": m.name} for m in result.models]
    language, embedding, embedding_source = _pick_role_models(provider_id, raw_models)
    row = await db.get(ProviderRoleDefault, (provider_id, user.id))
    if row is None:
        row = ProviderRoleDefault(provider_id=provider_id, user_id=user.id)
        db.add(row)
    row.language_model = language
    row.embedding_model = embedding
    row.embedding_source = embedding_source
    row.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(row)
    return {"provider_id": provider_id, "success": True,
            "count": result.count,
            "models": [{"id": m.id, "name": m.name} for m in result.models],
            "assigned": _role_default_out(row)}


@router.get("/settings/providers/{provider_id}/role-defaults")
async def get_provider_role_defaults(
    provider_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P3-28: read the stored auto-assigned roles for one provider.
    404 when nothing was ever assigned (and for unknown providers)."""
    if provider_id not in llm.list_providers_static():
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider_id}")
    row = await db.get(ProviderRoleDefault, (provider_id, user.id))
    if row is None:
        raise HTTPException(status_code=404, detail="No role defaults assigned for this provider")
    return _role_default_out(row)


@router.delete("/settings/providers/{provider_id}/key", status_code=204)
async def delete_provider_key(
    provider_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Unlink a stored provider API key.

    Per-account: deletes the caller's own row; when the caller owns no
    row, deletes the legacy (ownerless) row, which any authenticated
    account may remove. Another account's row is never touched.
    Writes a ``provider_key.delete`` audit row only when a row was
    actually deleted.
    """
    from ..provider_keys import (
        audit_provider_key,
        delete_provider_key_row,
        get_legacy_provider_key_row,
        get_owned_provider_key_row,
    )

    static = llm.list_providers_static()
    if provider_id not in static:
        raise HTTPException(status_code=404, detail="Provider not found")
    existing = await get_owned_provider_key_row(db, provider_id, user.id)
    if existing is None:
        existing = await get_legacy_provider_key_row(db, provider_id)
    if existing:
        # Core DELETE via the helper (ORM delete cannot delete a
        # legacy row whose PK column is NULL); expunge the loaded
        # instance so the session cannot resurrect it.
        db.expunge(existing)
        await delete_provider_key_row(db, provider_id, existing.user_id)
        audit_provider_key(db, user_id=user.id, action="provider_key.delete", provider_id=provider_id)
        await db.commit()



def _clear_chain_connection(user_id: str, provider_id: str, connection_id: str) -> None:
    """Forget in-process bench/terminal/lockout state (manual fix)."""
    try:
        from ..providers.fallback_chain import get_fallback_chain

        get_fallback_chain().clear_connection_state(
            user_id, provider_id, connection_id)
    except Exception:  # noqa: BLE001 — reporting state only
        pass


def _validate_pool_provider(provider_id: str, api_key: str) -> None:
    """Same 404/400/422 order as the legacy key PUT (SG-0541)."""
    from ..providers.config_validation import validate_provider_configuration

    report = validate_provider_configuration(provider_id, api_key=api_key)
    if not report.checks.get("registered"):
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider_id}")
    if report.checks.get("local"):
        raise HTTPException(status_code=400, detail="Local runtimes don't use an API key")
    if not api_key:
        raise HTTPException(status_code=422, detail="API key cannot be blank")


@router.post(
    "/settings/providers/{provider_id}/keys",
    response_model=ProviderKeyEntryOut, status_code=201)
async def add_provider_pool_key(
    provider_id: str, payload: ProviderKeyIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Add another key to the caller's pool for a provider (P7-5).

    The pool rotates on 429/auth/model failures instead of benching
    the provider. Label + priority are the operator's; selection is
    priority, then least-recently-used.
    """
    from ..provider_keys import (
        audit_provider_key,
        clean_pasted_api_key,
        key_entry_out,
    )

    api_key = clean_pasted_api_key(payload.api_key)
    _validate_pool_provider(provider_id, api_key)
    row = ProviderKey(
        provider_id=provider_id, user_id=user.id, api_key=api_key,
        label=payload.label.strip(), priority=payload.priority)
    db.add(row)
    audit_provider_key(db, user_id=user.id, action="provider_key.set", provider_id=provider_id)
    await db.commit()
    await db.refresh(row)
    return ProviderKeyEntryOut(**key_entry_out(row))


@router.patch(
    "/settings/providers/{provider_id}/keys/{key_id}",
    response_model=ProviderKeyEntryOut)
async def patch_provider_pool_key(
    provider_id: str, key_id: str, payload: ProviderKeyPatchIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Edit one pool key: label/priority/enabled, replace its secret,
    or manually re-enable it (``reset_health`` clears terminal /
    cooldown / model lockouts). Another account's key is a 404."""
    from ..provider_keys import (
        audit_provider_key,
        clean_pasted_api_key,
        clear_key_health,
        clear_model_lockouts,
        get_pool_key_by_id,
        key_entry_out,
        list_model_lockouts,
    )

    row = await get_pool_key_by_id(db, key_id, user.id)
    if row is None or row.provider_id != provider_id:
        raise HTTPException(status_code=404, detail="Provider key not found")
    if payload.label is not None:
        row.label = payload.label.strip()
    if payload.priority is not None:
        row.priority = payload.priority
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.api_key is not None:
        cleaned_key = clean_pasted_api_key(payload.api_key)
        if not cleaned_key:
            raise HTTPException(
                status_code=422,
                detail="Paste the replacement key first — the saved "
                       "key was not changed.")
        row.api_key = cleaned_key
        clear_key_health(row)
        row.enabled = True
        await clear_model_lockouts(db, user_id=user.id, provider_key_id=row.id)
        _clear_chain_connection(user.id, provider_id, row.id)
        audit_provider_key(db, user_id=user.id, action="provider_key.set", provider_id=provider_id)
    elif payload.reset_health:
        clear_key_health(row)
        row.enabled = True
        await clear_model_lockouts(db, user_id=user.id, provider_key_id=row.id)
        _clear_chain_connection(user.id, provider_id, row.id)
    await db.commit()
    await db.refresh(row)
    lockouts = [lock for lock in await list_model_lockouts(db, user.id, provider_id)
                if lock.provider_key_id == row.id]
    return ProviderKeyEntryOut(**key_entry_out(row, lockouts))


@router.delete(
    "/settings/providers/{provider_id}/keys/{key_id}", status_code=204)
async def delete_provider_pool_key(
    provider_id: str, key_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Remove one pool key (siblings keep serving)."""
    from ..provider_keys import (
        audit_provider_key,
        delete_pool_key_by_id,
        get_pool_key_by_id,
    )

    row = await get_pool_key_by_id(db, key_id, user.id)
    if row is None or row.provider_id != provider_id:
        raise HTTPException(status_code=404, detail="Provider key not found")
    db.expunge(row)
    await delete_pool_key_by_id(db, key_id, user.id)
    _clear_chain_connection(user.id, provider_id, key_id)
    audit_provider_key(db, user_id=user.id, action="provider_key.delete", provider_id=provider_id)
    await db.commit()


@router.post("/settings/providers/{provider_id}/keys/{key_id}/reenable",
             response_model=ProviderKeyEntryOut)
async def reenable_provider_pool_key(
    provider_id: str, key_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Manually re-enable a terminal/cooled/model-locked key (P7-5)."""
    return await patch_provider_pool_key(
        provider_id, key_id, ProviderKeyPatchIn(reset_health=True),
        db=db, user=user)


@router.get("/settings/providers/{provider_id}/models/refresh", response_model=RefreshModelsOut)
async def refresh_provider_models(
    provider_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Live-fetch the full model catalogue for a linked provider.

    Queries the provider's model listing endpoint (e.g. ``/v1/models``) and
    returns the standardized model list with a count. Errors inside the fetch
    are caught gracefully (``success=False``), so transient network blips never
    surface as a 5xx.
    """
    config = llm.registry.get_config(provider_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    if config.local:
        raise HTTPException(status_code=400, detail="Local runtimes don't support model listing")

    api_key = await llm.resolve_api_key(provider_id, db, user_id=user.id)
    if api_key is None:
        raise HTTPException(status_code=400, detail="No API key linked")

    try:
        models = await llm.fetch_models_from_provider(
            api_key=api_key,
            endpoint_url=config.model_endpoint,
            provider_id=provider_id,
            provider_label=config.label,
            auth_type=config.auth_type,
            auth_header_name=config.auth_header_name or "x-api-key",
            query_key=config.query_key,
            json_path=config.json_path,
            id_field=config.id_field,
            strip_prefix=config.strip_prefix or "",
            extra_headers=config.extra_headers,
            timeout_seconds=20.0,
        )
        if not models:
            # SG-0397: the catalog fetch swallows 401/403 and returns [],
            # so an empty refresh cannot tell a rejected key from an empty
            # catalog. Probe the same endpoint once to distinguish them.
            from ..providers.model_discovery import probe_provider_key

            probe = await probe_provider_key(api_key, config)
            if probe.outcome != "valid":
                # RK-B: unreachable / no-credits / limiting used to
                # fall through to success=True with 0 models, and
                # Settings toasted "Fetched 0 models" as a win.
                return RefreshModelsOut(
                    provider_id=provider_id, success=False, count=0, models=[],
                    key_invalid=probe.outcome == "invalid_key",
                    reason=_probe_reason(probe.outcome),
                )
        return RefreshModelsOut(
            provider_id=provider_id,
            success=True,
            count=len(models),
            models=[ProviderModelEntry(**m) for m in models],
            reason="" if models else "empty",
        )
    except Exception as exc:  # noqa: BLE001 — never 5xx on a transient blip
        logger.warning("fetch_models_from_provider(%s) failed: %s", provider_id, exc)
        return RefreshModelsOut(
            provider_id=provider_id, success=False, count=0, models=[],
            reason="provider_error")


async def _websearch_choice(db, current_user) -> str:
    """The user's saved search-provider choice, or "auto".

    Direct callers (tests, internal reuse) may not pass a real
    session/user — the FastAPI ``Depends`` defaults are not usable
    objects — so anything without a callable ``get`` and a string
    user id falls back to the configured provider via "auto".
    """
    import json as _json

    if not callable(getattr(db, "get", None)) \
            or not isinstance(getattr(current_user, "id", None), str):
        return "auto"
    from ..models import UserPreference
    pref = await db.get(UserPreference, current_user.id)
    try:
        blob = _json.loads(pref.settings_json) if pref and pref.settings_json else {}
    except (ValueError, TypeError, RecursionError):
        blob = {}
    return str(blob.get("webSearchProvider") or "auto") if isinstance(blob, dict) else "auto"


@router.get("/websearch/providers")
async def get_websearch_providers(db: AsyncSession = Depends(get_db),
                                  current_user=Depends(get_current_user)):
    """Provider choices for Settings; keys reported as present/absent."""
    choice = await _websearch_choice(db, current_user)
    effective, note = websearch.resolve_provider(choice)
    return {**websearch.provider_status(), "choice": choice,
            "effective": effective, "note": note}


@router.get("/websearch")
async def get_websearch(
    q: str, max_results: int = 5, expected_search_provider: websearch.WebSearchProvider | None = None,
    db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user),
):
    """Live web search. Works out of the box via DuckDuckGo (no key); the
    user's provider choice (Personalization) wins when configured."""
    if not q or not q.strip():
        raise HTTPException(status_code=422, detail="Write what to search for first.")
    # FIX22-BACKEND: a 5,000-char query went straight upstream
    # (and into the in-flight cache key); refuse plainly first.
    if len(q.strip()) > 500:
        raise HTTPException(
            status_code=422,
            detail="Search text is too long (500 max)")
    # SB-08: the account opt-out wins even on this explicit route.
    if not await account_allows_web_search(db, current_user.id):
        raise HTTPException(
            status_code=403,
            detail="Web search is turned off in Settings "
                   "(Research → Web search), so nothing was sent out.")
    if not 1 <= max_results <= 20:
        raise HTTPException(
            status_code=422, detail="max_results must be 1-20")
    choice = await _websearch_choice(db, current_user)
    provider, provider_note = websearch.resolve_provider(choice)
    if expected_search_provider is not None and expected_search_provider != provider:
        raise HTTPException(status_code=409, detail="The web search provider changed. Review the new provider and search again.")
    try:
        results = await websearch.web_search(q, max_results=max_results, provider=provider)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        "query": q,
        "provider": provider,
        "provider_note": provider_note,
        "results": [
            {"title": r.title, "url": r.url, "snippet": r.snippet} for r in results
        ],
    }


@router.post("/models/inaccessible/clear", status_code=204)
async def clear_inaccessible_models():
    """Clear models flagged as inaccessible so they reappear on the next fetch."""
    llm.clear_inaccessible_models()


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

from .common import public_router  # noqa: E402


@public_router.get("/health")
async def health():
    """Public liveness probe (no auth)."""
    return {"status": "ok", "app": settings.APP_NAME}


@router.get("/version")
async def app_version():
    """Report the running version and the optional operator-configured release.

    Also the Ollama-inbound version endpoint: Ollama clients GET
    /api/version and read {"version": ...}; the extra keys are ignored
    by them (P8-FIX-3 — one handler, no duplicate route).
    """
    return _version_payload()


def _version_payload() -> dict:
    # P51B125-A (probed): a damaged operator value ("v2.0.0",
    # "2.0.0-beta", a non-text value assigned past validation)
    # 500'd /api/version and /api/about, and a spaced value rode
    # back verbatim. Only the exact shape config accepts
    # (three number groups) is reported; anything else reads
    # honestly as "no newer version known", never an echo.
    import re as _re

    latest = settings.DEPLOYMENT_UPDATE_VERSION
    if not isinstance(latest, str) or not _re.fullmatch(
            r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}", latest):
        latest = None
    available = bool(
        latest and tuple(map(int, latest.split(".")))
        > tuple(map(int, APP_VERSION.split("."))))
    # Exact keys are pinned (SG-0602 backward compatibility).
    return {"version": APP_VERSION, "latest_version": latest,
            "update_available": available}


# ------------------------------------------------------------- About (SG-0173)
# The in-app About surface: version, changelog, documentation and support
# links. Everything served here is a real file in this repository (or the
# repository itself) — no invented URLs. The changelog is parsed live from
# the repo-root CHANGELOG.md so the About page can never drift from it.

PROJECT_REPOSITORY_URL = "https://github.com/keshria-hacker/sangam"

# doc id -> (repo-relative path, display title). The allowlist is the whole
# contract: GET /api/about/doc/{name} serves exactly these files, as text.
ABOUT_DOCUMENTS: dict[str, tuple[str, str]] = {
    "changelog": ("CHANGELOG.md", "Changelog"),
    "credits": ("THIRD_PARTY_NOTICES.md", "Third-party notices"),
    "notice": ("NOTICE", "Notices"),
    "architecture": ("docs/planning/ARCHITECTURE.md", "Architecture"),
}

_CHANGELOG_ENTRY_BODY_LIMIT = 2000
_CHANGELOG_ENTRIES_LIMIT = 6


def parse_changelog(text: str, limit: int = _CHANGELOG_ENTRIES_LIMIT) -> list[dict]:
    """Parse ``## `` sections of CHANGELOG.md into [{title, body}].

    The body is the section's non-empty lines joined with newlines, capped
    so one long entry cannot bloat the About response. A file with no
    ``## `` sections yields an empty list — never an invented entry.
    """
    entries: list[dict] = []
    title: str | None = None
    body_lines: list[str] = []

    def flush() -> None:
        if title is None:
            return
        body = "\n".join(line for line in body_lines if line.strip())
        entries.append({"title": title, "body": body[:_CHANGELOG_ENTRY_BODY_LIMIT]})

    for line in (text or "").splitlines():
        if line.startswith("## "):
            flush()
            if len(entries) >= limit:
                title = None
                body_lines = []
                continue
            title = line[3:].strip()
            body_lines = []
        elif title is not None and len(entries) < limit:
            body_lines.append(line)
    flush()
    return entries[:limit]


# FIX10-PERF: CHANGELOG.md is ~700 KB and only the first 6 entries
# are served, yet every GET /about read + splitlined the whole
# file on the event loop. Cache the parsed entries keyed by
# (mtime_ns, size): an edited changelog is picked up on the next
# request, an unchanged one costs one stat.
_changelog_cache: tuple[tuple[int, int], list[dict]] | None = None


def _read_changelog_entries() -> list[dict]:
    global _changelog_cache
    path = PROJECT_ROOT / "CHANGELOG.md"
    try:
        stat = path.stat()
    except OSError:
        return []
    key = (stat.st_mtime_ns, stat.st_size)
    if _changelog_cache is not None and _changelog_cache[0] == key:
        return _changelog_cache[1]
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    entries = parse_changelog(text)
    _changelog_cache = (key, entries)
    return entries


def _changelog_available() -> bool:
    # D-POL-2 (R-56): the About page must be able to tell "the file is
    # missing on this server" apart from "the file has no entries".
    try:
        return (PROJECT_ROOT / "CHANGELOG.md").is_file()
    except OSError:
        return False


@router.get("/about")
async def about():
    """About Sangam: version, changelog, documentation and support links.

    Authenticated like ``GET /version`` (the shared api router requires
    sign-in) — nothing here is sensitive. Response shape is part of the
    backward-compatibility contract (SG-0602): new optional fields may
    be added, existing fields never change type or meaning.
    ``documents`` entries are served in-app by ``GET /about/doc/{id}``.
    """
    payload = _version_payload()
    # FIX10-PERF: first call reads/parses ~700 KB; keep it off-loop.
    import asyncio

    payload["changelog"] = await asyncio.to_thread(
        _read_changelog_entries)
    payload["changelog_available"] = _changelog_available()
    payload["documents"] = [
        {"id": doc_id, "title": title, "path": path}
        for doc_id, (path, title) in ABOUT_DOCUMENTS.items()
    ]
    payload["support"] = {
        "note": "Sangam is self-hosted. Support is the in-app documentation below and the project repository.",
        "repository_url": PROJECT_REPOSITORY_URL,
    }
    return payload


@router.get("/about/doc/{name}")
async def about_document(name: str):
    """Serve one allowlisted About document as plain text (SG-0173)."""
    from fastapi.responses import FileResponse

    entry = ABOUT_DOCUMENTS.get(name)
    if entry is None:
        raise HTTPException(status_code=404, detail="Unknown document")
    path, _title = entry
    resolved = (PROJECT_ROOT / path).resolve()
    if PROJECT_ROOT.resolve() not in resolved.parents and resolved != PROJECT_ROOT.resolve():
        raise HTTPException(status_code=404, detail="Unknown document")
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="Document unavailable")
    # FIX10-PERF: stream from a threadpool instead of reading up to
    # ~700 KB (CHANGELOG.md) whole on the event loop per request.
    return FileResponse(resolved, media_type="text/plain; charset=utf-8")


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


@router.get("/providers", response_model=list[ProviderStatus])
async def get_providers(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Providers currently reachable (key linked + endpoint up).

    REF-11 (D-REF-11-A4): this is the *reachability* list — which
    providers can answer right now. It says nothing about
    circuit-breaker or quota state; that is GET /providers/status,
    a different payload under a near-identical path, and the two must
    not be confused when building provider UI.
    """
    return await llm.list_provider_status(db, user_id=user.id)


# --- Phase 6.4d: fallback chain status ---
@router.get("/providers/status")
async def get_provider_status(
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Circuit-breaker + quota state for all providers.

    REF-11 (D-REF-11-A4): this is *health* state per provider
    (circuit open/closed, failures, hourly quota used/remaining) —
    not the reachability list. A provider can be listed here with a
    closed circuit and full quota while still unreachable (no key
    linked); for which providers can answer right now, see
    GET /providers.
    """
    from ..providers.fallback_chain import get_fallback_chain
    chain = get_fallback_chain()
    return {
        "providers": chain.get_states(),
        "note": ("Circuit-breaker and quota state for all providers — "
                 "not the reachability list. For providers currently "
                 "reachable (key linked + endpoint up), see GET /providers."),
    }
