"""session_affinity.py — P8-CONN-2 sticky gateway routing + leases.

``X-Session-Id`` used to round-trip as a label only. Now, when the
requested model is virtual (auto/combo/alias/agent/workspace — where
resolution could legitimately change between requests), the first
resolved concrete model is pinned for (account, session, requested)
for 30 minutes, so a conversation keeps one model (prompt-cache and
behaviour consistency) instead of drifting per request. Exact model
requests are never redirected. ``X-Session-Exclusive: 1`` additionally
takes an in-flight lease: a second concurrent request with the same
session is refused 409 rather than interleaving. In-memory and
bounded — a restart honestly forgets pins, like idempotency.
"""
from __future__ import annotations

import time
import uuid

PIN_TTL_SECONDS = 1800.0
LEASE_TTL_SECONDS = 300.0
_MAX_PINS = 1024

_PINS: dict[tuple[str, str, str], tuple[float, str]] = {}
_LEASES: dict[tuple[str, str], tuple[float, str]] = {}


def _prune(now: float) -> None:
    for store in (_PINS, _LEASES):
        for key in [k for k, (exp, _) in store.items() if exp < now]:
            store.pop(key, None)


def get_pin(user_id: str, session_id: str, requested: str) -> str | None:
    now = time.monotonic()
    _prune(now)
    hit = _PINS.get((user_id, session_id, requested))
    return hit[1] if hit else None


def set_pin(user_id: str, session_id: str, requested: str, model_id: str) -> None:
    now = time.monotonic()
    _prune(now)
    if len(_PINS) >= _MAX_PINS:
        _PINS.pop(next(iter(_PINS)), None)
    _PINS[(user_id, session_id, requested)] = (now + PIN_TTL_SECONDS, model_id)


def clear_pin(user_id: str, session_id: str, requested: str) -> None:
    _PINS.pop((user_id, session_id, requested), None)


def acquire_lease(user_id: str, session_id: str) -> str | None:
    """Return a lease token, or None if another request holds it."""
    now = time.monotonic()
    _prune(now)
    key = (user_id, session_id)
    if key in _LEASES:
        return None
    token = uuid.uuid4().hex
    _LEASES[key] = (now + LEASE_TTL_SECONDS, token)
    return token


def release_lease(user_id: str, session_id: str, token: str | None) -> None:
    if not token:
        return
    key = (user_id, session_id)
    hit = _LEASES.get(key)
    if hit and hit[1] == token:
        _LEASES.pop(key, None)


def reset_for_testing() -> None:
    _PINS.clear()
    _LEASES.clear()
