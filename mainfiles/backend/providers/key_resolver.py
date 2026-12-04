"""
API key resolution - environment variables and database keys.

Per-account scoping (SG-0094 / SG-0147; see
``backend/provider_keys.py`` for the decision record):

* Resolution order for user U: U's own DB key -> the operator env key
  (explicit fallback) -> no key. Legacy (``user_id`` NULL) rows are
  NEVER resolved — no account silently spends a key another account
  stored, or a key nobody owns.
* ``user_id`` is optional on every function. When it is not passed,
  the resolver falls back to the ``tool_owner_id`` context variable,
  which ``bind_tool_owner`` sets for every protected HTTP request
  (``main.py`` mounts the API router with it) — so request-scoped
  call sites resolve as the requesting account even when they do not
  thread the user explicitly. Call sites with NO user context at all
  (background automations that do not pass a user, scheduled jobs)
  resolve env-only: never another account's key, never a legacy row.
  There is no silent global fallback path.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import ProviderKey


def _effective_user_id(user_id: str | None) -> str | None:
    """The account a resolution is for: explicit id, else the request owner."""
    if user_id:
        return user_id
    try:
        from ..auth import tool_owner_id

        return tool_owner_id.get()
    except Exception:  # noqa: BLE001 — no request context (background work)
        return None


async def get_db_keys(db: AsyncSession, user_id: str | None = None) -> dict[str, str]:
    """Fetch the caller's own stored provider keys from the database.

    Legacy (ownerless) rows are never returned: they are not the
    caller's keys. With no user context at all, returns {} — the env
    fallback in ``resolve_api_key`` is the only remaining source.
    """
    effective = _effective_user_id(user_id)
    if effective is None:
        return {}
    result = await db.execute(
        select(ProviderKey).where(ProviderKey.user_id == effective)
    )
    return {record.provider_id: record.api_key for record in result.scalars()}


async def resolve_api_key(
    provider_id: str, db: AsyncSession, user_id: str | None = None
) -> str | None:
    """Resolve the API key for a provider: own DB key first, then env."""
    keys = await get_db_keys(db, user_id=user_id)
    key = keys.get(provider_id)
    if key and key.strip():
        return key.strip()

    # Fallback to environment (operator key, explicit and documented).
    config = get_static_env_key(provider_id)
    return config.strip() if config and config.strip() else None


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
        "openrouter", "deepseek", "mistral", "gemini", "gateway"
    ]:
        if get_static_env_key(provider_id):
            linked.add(provider_id)

    # Mock provider for smoke testing (test infrastructure, env-gated).
    from .mock_provider import mock_enabled

    if mock_enabled():
        linked.add("mock")

    return linked
