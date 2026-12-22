"""
API key resolution - environment variables and database keys.

Per-account scoping (SG-0094 / SG-0147; see
``backend/provider_keys.py`` for the decision record):

* Resolution order for user U: U's own DB key pool -> the operator
  env key (explicit fallback) -> no key. Legacy (``user_id`` NULL)
  rows are NEVER resolved — no account silently spends a key another
  account stored, or a key nobody owns.
* ``user_id`` is optional on every function. When it is not passed,
  the resolver falls back to the ``tool_owner_id`` context variable,
  which ``bind_tool_owner`` sets for every protected HTTP request —
  so request-scoped call sites resolve as the requesting account
  even when they do not thread the user explicitly. Call sites with
  NO user context at all resolve env-only. There is no silent
  global fallback path.

Phase 7 P7-5 (OmniRoute ADAPT, MIT): selection is over the account's
key POOL. :func:`select_connection` picks the first usable
connection in policy order (priority, then least-recently-used —
equal-priority keys rotate), skipping disabled, terminal
(auth-invalid / credits-exhausted), cooled-down (429-benched), and
model-locked keys; the env key is the last connection, benched only
for the account that hit its limit. :func:`record_connection_outcome`
persists what a failed attempt did to that one connection, so the
next selection rotates to a sibling instead of retrying a dead key
or benching the provider for everyone.
"""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import ProviderKey
from ..provider_keys import (
    classify_connection_outcome,
    key_state,
    list_model_lockouts,
    list_pool_rows,
    locked_model_ids,
    pool_order,
    record_key_outcome,
    record_key_success,
)

ENV_CONNECTION_ID = "env"


@dataclass
class ConnectionSelection:
    """One selected connection, or why none could serve."""

    provider_id: str
    user_id: str | None
    status: str  # "selected" | "none_configured" | "all_unavailable"
    api_key: str | None = None
    key_id: str | None = None  # pool row id; None for the env connection
    source: str | None = None  # "db" | "env"
    label: str = ""
    unavailable: list[dict[str, Any]] = field(default_factory=list)

    @property
    def connection_id(self) -> str | None:
        if self.status != "selected":
            return None
        return self.key_id or ENV_CONNECTION_ID

    def describe_unavailable(self) -> str:
        """Honest one-liner for the all-unavailable give-up path."""
        parts = []
        for entry in self.unavailable:
            name = entry.get("label") or entry.get("connection_id") or "key"
            state = entry.get("state") or "unavailable"
            detail = entry.get("terminal_reason") or entry.get("reason") or ""
            parts.append(f"{name}: {state}" + (f" ({detail})" if detail else ""))
        joined = "; ".join(parts) or "no usable key"
        return (f"All {self.provider_id} keys are unavailable for this "
                f"account ({joined}). Re-enable or replace a key in "
                f"Settings → Models.")


def _effective_user_id(user_id: str | None) -> str | None:
    """The account a resolution is for: explicit id, else the request owner."""
    if user_id:
        return user_id
    try:
        from ..auth import tool_owner_id

        return tool_owner_id.get()
    except Exception:  # noqa: BLE001 — no request context (background work)
        return None


def _chain():
    from .fallback_chain import get_fallback_chain

    return get_fallback_chain()


async def select_connection(
    provider_id: str,
    db: AsyncSession | None,
    user_id: str | None = None,
    *,
    model_id: str | None = None,
    touch: bool = False,
) -> ConnectionSelection:
    """Pick the connection that should serve this attempt (P7-5).

    Pool keys first (policy order, skipping disabled / terminal /
    cooled / model-locked), then the operator env key. ``touch``
    stamps ``last_used_at`` on a DB key so equal-priority keys
    rotate; read-only callers (model listing) leave it off.
    ``status="none_configured"`` means no key exists at all (the
    caller proceeds as before — local providers need no key);
    ``"all_unavailable"`` means keys exist but every one is
    benched/terminal/locked for this account/model.
    """
    effective = _effective_user_id(user_id)
    unavailable: list[dict[str, Any]] = []
    configured = False

    if db is not None and effective is not None:
        try:
            rows = await list_pool_rows(db, provider_id, effective)
            lockouts = (await list_model_lockouts(db, effective, provider_id)
                        if model_id else [])
        except Exception:  # noqa: BLE001 — a broken pool read must not
            rows, lockouts = [], []  # invent a key; env fallback remains
        for row in rows:
            configured = True
            state = key_state(row)
            if state != "healthy":
                unavailable.append({
                    "connection_id": row.id, "label": row.label or "",
                    "state": state, "terminal_reason": row.terminal_reason})
                continue
            if model_id and model_id in locked_model_ids(lockouts, row.id):
                unavailable.append({
                    "connection_id": row.id, "label": row.label or "",
                    "state": "model_locked", "reason": model_id})
                continue
            api_key = (row.api_key or "").strip()
            if not api_key:
                unavailable.append({
                    "connection_id": row.id, "label": row.label or "",
                    "state": "unreadable"})
                continue
            if touch:
                from ..provider_keys import _now

                row.last_used_at = _now()
                await db.flush()
            return ConnectionSelection(
                provider_id=provider_id, user_id=effective,
                status="selected", api_key=api_key, key_id=row.id,
                source="db", label=row.label or "",
                unavailable=unavailable)

    env_key = get_static_env_key(provider_id)
    if env_key and env_key.strip():
        configured = True
        blocked = _chain().connection_state(
            effective, provider_id, ENV_CONNECTION_ID, model_id)
        if blocked is None:
            return ConnectionSelection(
                provider_id=provider_id, user_id=effective,
                status="selected", api_key=env_key.strip(), key_id=None,
                source="env", label="operator env key",
                unavailable=unavailable)
        unavailable.append({
            "connection_id": ENV_CONNECTION_ID, "label": "operator env key",
            **blocked})

    return ConnectionSelection(
        provider_id=provider_id, user_id=effective,
        status="all_unavailable" if configured else "none_configured",
        unavailable=unavailable)


async def record_connection_outcome(
    db: AsyncSession | None,
    selection: ConnectionSelection | None,
    error: Any,
    *,
    model_id: str | None,
) -> str:
    """Persist a failed attempt's effect on its connection (P7-5).

    DB keys: health lands on the row / lockout table (committed —
    the bench must survive the request). Env connection: scoped
    in-process state for this account only. Returns the action
    (``cooldown`` / ``terminal:...`` / ``lock_model:...`` /
    ``failure``). Best-effort: bookkeeping never masks the error.
    """
    action = classify_connection_outcome(error)
    if selection is None or selection.status != "selected":
        return action
    provider_id = selection.provider_id
    user_id = selection.user_id
    try:
        if selection.source == "db" and db is not None and selection.key_id:
            row = await db.get(ProviderKey, selection.key_id)
            if row is not None:
                await record_key_outcome(db, row, error, model_id=model_id)
                await db.commit()
        elif user_id:
            chain = _chain()
            if action == "cooldown":
                from ..provider_keys import _cooldown_seconds

                chain.record_quota_exhausted(
                    provider_id,
                    retry_after_seconds=_cooldown_seconds(error),
                    reason=str(getattr(getattr(error, "category", None),
                                       "value", "rate_limit")),
                    user_id=user_id, connection_id=ENV_CONNECTION_ID)
            elif action.startswith("terminal:"):
                chain.record_connection_terminal(
                    user_id, provider_id, ENV_CONNECTION_ID,
                    action.split(":", 1)[1])
            elif action.startswith("lock_model:") and model_id:
                chain.record_model_lockout(
                    user_id, provider_id, ENV_CONNECTION_ID, model_id,
                    action.split(":", 1)[1])
                if db is not None:
                    from ..provider_keys import upsert_model_lockout

                    await upsert_model_lockout(
                        db, provider_key_id=None, provider_id=provider_id,
                        user_id=user_id, model_id=model_id,
                        reason=action.split(":", 1)[1], locked_until=None)
                    await db.commit()
    except Exception:  # noqa: BLE001 — health bookkeeping is best-effort
        if db is not None:
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
    return action


async def record_connection_success(
    db: AsyncSession | None,
    selection: ConnectionSelection | None,
) -> None:
    """Clear a DB key's failure streak after a served request."""
    if (selection is None or selection.status != "selected"
            or selection.source != "db" or db is None
            or not selection.key_id):
        return
    try:
        row = await db.get(ProviderKey, selection.key_id)
        if row is not None and (row.consecutive_failures
                                or row.last_error_category):
            record_key_success(row)
            await db.commit()
    except Exception:  # noqa: BLE001 — best-effort
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass


async def _chosen_key_ciphertexts(
    db: AsyncSession, effective: str,
) -> dict[str, bytes]:
    """Provider -> chosen pool row's ciphertext (no decryption).

    FIX22-SPEED: selection needs only the ordering/health columns;
    the old shape hydrated every pool row whole — encrypted blob,
    label, health columns — to pick one key per provider, on the
    plan-pill poll, the model-catalogue fingerprint, and provider
    status. Light columns pick the chosen id per provider, then
    only the chosen rows' ciphertext is fetched.
    """
    rows = (await db.execute(select(
        ProviderKey.id, ProviderKey.provider_id, ProviderKey.priority,
        ProviderKey.enabled, ProviderKey.terminal_reason,
        ProviderKey.cooldown_until, ProviderKey.last_used_at,
        ProviderKey.created_at,
    ).where(ProviderKey.user_id == effective))).all()
    by_provider: dict[str, list] = {}
    for record in rows:
        by_provider.setdefault(record.provider_id, []).append(record)
    chosen_ids: dict[str, str] = {}
    for provider_id, pool in by_provider.items():
        ordered = pool_order(pool)
        chosen = next((r for r in ordered if key_state(r) == "healthy"),
                      ordered[0] if ordered else None)
        if chosen is not None:
            chosen_ids[provider_id] = chosen.id
    if not chosen_ids:
        return {}
    ciphertexts = dict((await db.execute(select(
        ProviderKey.id, ProviderKey.api_key_encrypted).where(
        ProviderKey.id.in_(list(chosen_ids.values()))))).all())
    return {provider_id: ciphertexts.get(key_id) or b""
            for provider_id, key_id in chosen_ids.items()}


async def chosen_key_ciphertexts(
    db: AsyncSession, user_id: str | None = None,
) -> dict[str, bytes]:
    """Chosen ciphertext per provider, for cache fingerprints.

    A fingerprint only needs to change when the chosen key does;
    hashing ciphertext avoids a Fernet decrypt per provider on
    every catalogue/status revalidation. A corrupt/empty chosen
    key may appear here where get_db_keys would omit it — that
    only ever costs one cache reprobe, never a wrong catalogue.
    """
    effective = _effective_user_id(user_id)
    if effective is None or db is None:
        return {}
    return await _chosen_key_ciphertexts(db, effective)


async def get_db_keys(db: AsyncSession, user_id: str | None = None) -> dict[str, str]:
    """The caller's best own key per provider (pool-aware).

    Healthy keys win in policy order; when every key for a provider
    is benched/terminal the primary is still reported so the
    provider stays listed as linked (its state is shown separately)
    — resolution for actual calls goes through
    :func:`select_connection`, which skips unavailable keys.
    Legacy rows are never returned; no user context returns {}.
    """
    from backend.security import EncryptionError, decrypt_field

    effective = _effective_user_id(user_id)
    if effective is None or db is None:
        return {}
    keys: dict[str, str] = {}
    for provider_id, ciphertext in (
            await _chosen_key_ciphertexts(db, effective)).items():
        try:
            plaintext = decrypt_field(ciphertext) if ciphertext else ""
        except EncryptionError:
            plaintext = ""
        if plaintext:
            keys[provider_id] = plaintext
    return keys


async def resolve_api_key(
    provider_id: str, db: AsyncSession, user_id: str | None = None,
    *, model_id: str | None = None,
) -> str | None:
    """Resolve the API key for a provider: healthy pool key, then env.

    Returns None when no key is configured OR every configured key
    is benched/terminal/model-locked for this account — a dead key
    is never handed out to fail again.
    """
    selection = await select_connection(
        provider_id, db, user_id=user_id, model_id=model_id)
    return selection.api_key if selection.status == "selected" else None


def get_static_env_key(provider_id: str) -> str | None:
    """Get the environment variable key for a provider by ID."""
    from ..config import settings

    env_map = {
        "openai": settings.OPENAI_API_KEY,
        "anthropic": settings.ANTHROPIC_API_KEY,
        "nvidia": settings.NVIDIA_NIM_API_KEY or settings.NVIDIA_API_KEY,
        "together": settings.TOGETHER_API_KEY,
        "groq": settings.GROQ_API_KEY,
        "openrouter": settings.OPENROUTER_API_KEY,
        "deepseek": settings.DEEPSEEK_API_KEY,
        "mistral": settings.MISTRAL_API_KEY,
        "gemini": settings.GEMINI_API_KEY,
        "gateway": settings.GATEWAY_API_KEY,
        "azure": settings.AZURE_OPENAI_API_KEY,
    }
    return env_map.get(provider_id)


async def list_linked_providers(
    db: AsyncSession, user_id: str | None = None
) -> set[str]:
    """Return set of provider IDs that have keys available (own DB or env)."""
    db_keys = await get_db_keys(db, user_id=user_id)
    linked = set()

    for provider_id in db_keys:
        linked.add(provider_id)

    # Also check env
    for provider_id in [
        "openai", "anthropic", "nvidia", "together", "groq",
        "openrouter", "deepseek", "mistral", "gemini", "gateway", "azure"
    ]:
        if get_static_env_key(provider_id):
            linked.add(provider_id)

    # Mock provider for smoke testing (test infrastructure, env-gated).
    from .mock_provider import mock_enabled

    if mock_enabled():
        linked.add("mock")

    return linked
