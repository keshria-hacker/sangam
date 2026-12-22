"""quota_telemetry.py — live, provider-reported quota telemetry (P7-6).

OmniRoute inventory row #28 (ADAPT, MIT, idea-level): read the quota a
provider itself reports — rate-limit response headers and, where a
provider publishes one, a usage/credits endpoint — and feed it to
routing (headroom / reset-aware ordering, the ``auto`` scorer) and to
the Routes quota card.

Honesty rules, enforced here:

- A snapshot exists only when the provider actually reported numbers.
  No headers, no endpoint, an unparseable value -> the provider's
  quota is ``known: False`` ("unknown"), never a fabricated 100%.
- Snapshots carry ``observed_at`` and ``source``; a snapshot whose
  reset time has passed, or that is older than
  :data:`STALE_AFTER_SECONDS`, is reported ``stale`` and routing
  treats its remaining fraction as unknown again (the window has
  moved on; yesterday's remaining is not today's).
- State is per account: ``(user_id, provider_id)``. One account's
  provider quota never leaks into another account's routing or UI.
  The store is in-process (like the P7-5 env-connection benching);
  a restart honestly returns every provider to "unknown" until the
  next provider response or an explicit refresh.

Header families parsed (all are shapes real providers send):

- OpenAI / Groq style: ``x-ratelimit-limit-requests``,
  ``x-ratelimit-remaining-requests``, ``x-ratelimit-reset-requests``
  (a duration like ``6m0s`` / ``7.66s`` / ``1h2m3s``) and the
  ``-tokens`` twins.
- Anthropic style: ``anthropic-ratelimit-requests-limit`` /
  ``-remaining`` / ``-reset`` (ISO-8601), ``-tokens-`` and
  ``-input-tokens-`` / ``-output-tokens-`` variants.
- Generic: ``x-ratelimit-limit`` / ``-remaining`` / ``-reset``
  (epoch seconds, seconds-from-now, or ISO) and the IETF draft
  ``ratelimit-limit`` / ``ratelimit-remaining`` / ``ratelimit-reset``
  (seconds-from-now).

Credits endpoint: OpenRouter publishes ``GET /api/v1/auth/key``
returning ``data.limit`` / ``data.limit_remaining`` / ``data.usage``
for the caller's own key. That is the only provider with a documented
per-key quota read among Sangam's registry today; the refresh path
says so honestly for every other provider instead of guessing an
endpoint.
"""
from __future__ import annotations

import contextlib
import contextvars
import re
import time
from datetime import UTC, datetime
from typing import Any

#: A snapshot older than this (with no reset time to judge by) is
#: stale: routing stops trusting its remaining fraction.
STALE_AFTER_SECONDS = 3600.0

#: Providers with a documented per-key quota/credits read endpoint.
QUOTA_ENDPOINT_PROVIDERS = ("openrouter",)

# (user_id, provider_id) -> snapshot dict (see _snapshot_out shape).
# FIX22-SPEED: bounded LRU — provider ids arrive from routing
# attempts, so distinct (account, provider) pairs previously
# accumulated for the process lifetime. Evicting the oldest only
# loses a stale quota hint (routing treats it as unknown).
_STORE_MAX = 512
_store: dict[tuple[str, str], dict[str, Any]] = {}

# The attempt currently calling a provider, set by llm.py so provider
# adapters (which do not know the account) can attribute the headers
# they receive. Value: (user_id, provider_id) or None.
_attempt_context: contextvars.ContextVar[tuple[str, str] | None] = (
    contextvars.ContextVar("sangam_quota_attempt", default=None)
)


def set_attempt_context(user_id: str | None, provider_id: str | None):
    """Bind provider-header capture to one account+provider attempt.

    Returns the contextvars token; pass it to
    :func:`reset_attempt_context` when the attempt ends.
    """
    if not user_id or not provider_id:
        return _attempt_context.set(None)
    return _attempt_context.set((user_id, provider_id))


def reset_attempt_context(token: Any) -> None:
    # Capture bookkeeping never breaks a call.
    with contextlib.suppress(Exception):
        _attempt_context.reset(token)


def record_headers_for_attempt(provider_id: str | None, headers: Any) -> None:
    """Record rate-limit headers from a provider response, if the
    current attempt context matches that provider. Best-effort:
    telemetry must never break a provider call."""
    try:
        context = _attempt_context.get()
        if not context or not provider_id or context[1] != provider_id:
            return
        snapshot = parse_rate_limit_headers(headers)
        if snapshot is not None:
            record_snapshot(context[0], provider_id, snapshot,
                            source="response_headers")
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)\s*(h|m|s|ms)")


def _parse_duration_seconds(value: str) -> float | None:
    """``6m0s`` / ``7.66s`` / ``1h2m`` / plain seconds -> seconds."""
    text = value.strip().lower()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    parts = _DURATION_PART.findall(text)
    if not parts or _DURATION_PART.sub("", text).strip():
        return None
    total = 0.0
    for amount, unit in parts:
        factor = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}[unit]
        total += float(amount) * factor
    return total


def _parse_reset(value: str, now: float) -> float | None:
    """A reset header -> epoch seconds, or None when unparseable.

    Accepts ISO-8601, epoch seconds/milliseconds, a duration
    (``6m0s``), and plain seconds-from-now. A bare number is read as
    epoch when it is plausibly one (>= 2001-09-09), else as
    seconds-from-now — the two conventions providers actually use.
    """
    text = value.strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.timestamp()
    except ValueError:
        pass
    duration = _parse_duration_seconds(text)
    if duration is None or duration < 0:
        return None
    if duration >= 1_000_000_000_000:  # epoch milliseconds
        return duration / 1000.0
    if duration >= 1_000_000_000:  # epoch seconds
        return duration
    return now + duration


def _number(value: Any) -> float | None:
    try:
        number = float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


# (bucket, limit headers, remaining headers, reset headers) in
# preference order. First family that yields a remaining or a limit
# for a bucket wins that bucket.
_HEADER_FAMILIES: tuple[tuple[str, tuple[str, ...], tuple[str, ...], tuple[str, ...]], ...] = (
    ("requests",
     ("x-ratelimit-limit-requests", "anthropic-ratelimit-requests-limit"),
     ("x-ratelimit-remaining-requests", "anthropic-ratelimit-requests-remaining"),
     ("x-ratelimit-reset-requests", "anthropic-ratelimit-requests-reset")),
    ("tokens",
     ("x-ratelimit-limit-tokens", "anthropic-ratelimit-tokens-limit",
      "anthropic-ratelimit-input-tokens-limit"),
     ("x-ratelimit-remaining-tokens", "anthropic-ratelimit-tokens-remaining",
      "anthropic-ratelimit-input-tokens-remaining"),
     ("x-ratelimit-reset-tokens", "anthropic-ratelimit-tokens-reset",
      "anthropic-ratelimit-input-tokens-reset")),
    ("requests",
     ("x-ratelimit-limit", "ratelimit-limit"),
     ("x-ratelimit-remaining", "ratelimit-remaining"),
     ("x-ratelimit-reset", "ratelimit-reset")),
)


def parse_rate_limit_headers(headers: Any, *, now: float | None = None) -> dict[str, Any] | None:
    """Parse provider rate-limit headers into a snapshot, or None.

    ``headers`` is any mapping (httpx.Headers works). The snapshot is
    ``{"requests": {...}|None, "tokens": {...}|None}`` where a bucket
    is ``{"limit": float|None, "remaining": float|None,
    "reset_at": epoch|None}``. None means the provider reported
    nothing usable — quota stays honestly unknown.
    """
    if headers is None:
        return None
    try:
        lowered = {str(k).lower(): str(v) for k, v in dict(headers).items()}
    except Exception:  # noqa: BLE001 — a weird header object is "no report"
        return None
    observed = time.time() if now is None else now
    snapshot: dict[str, Any] = {"requests": None, "tokens": None}
    for bucket, limit_names, remaining_names, reset_names in _HEADER_FAMILIES:
        if snapshot[bucket] is not None:
            continue
        limit = next((_number(lowered[n]) for n in limit_names if n in lowered), None)
        remaining = next((_number(lowered[n]) for n in remaining_names if n in lowered), None)
        if limit is None and remaining is None:
            continue
        reset_at = next(
            (_parse_reset(lowered[n], observed) for n in reset_names if n in lowered),
            None,
        )
        snapshot[bucket] = {
            "limit": limit, "remaining": remaining, "reset_at": reset_at,
        }
    if snapshot["requests"] is None and snapshot["tokens"] is None:
        return None
    return snapshot


def parse_openrouter_key_payload(payload: Any) -> dict[str, Any] | None:
    """OpenRouter ``GET /auth/key`` body -> snapshot, or None.

    ``data.limit_remaining`` is the provider-reported remaining
    credit for this key; ``data.limit`` may be null (no cap set) —
    then remaining is known but the fraction is not, and the
    snapshot says exactly that.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        return None
    remaining = _number(data.get("limit_remaining")) \
        if data.get("limit_remaining") is not None else None
    limit = _number(data.get("limit")) if data.get("limit") is not None else None
    usage = _number(data.get("usage")) if data.get("usage") is not None else None
    if remaining is None and limit is None and usage is None:
        return None
    return {
        "requests": None,
        "tokens": None,
        "credits": {
            "limit": limit, "remaining": remaining, "used": usage,
            "reset_at": None,
            "is_free_tier": bool(data.get("is_free_tier")),
        },
    }


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------

def record_snapshot(
    user_id: str, provider_id: str, snapshot: dict[str, Any],
    *, source: str, now: float | None = None,
) -> dict[str, Any]:
    """Store one provider-reported snapshot for one account."""
    entry = {
        **snapshot,
        "source": source,
        "observed_at": time.time() if now is None else now,
    }
    _store.pop((user_id, provider_id), None)  # refresh LRU recency
    _store[(user_id, provider_id)] = entry
    while len(_store) > _STORE_MAX:
        _store.pop(next(iter(_store)))
    return entry


def _bucket_out(bucket: dict[str, Any] | None, now: float) -> dict[str, Any] | None:
    if not bucket:
        return None
    limit, remaining = bucket.get("limit"), bucket.get("remaining")
    fraction = None
    if limit and remaining is not None and limit > 0:
        fraction = max(0.0, min(1.0, remaining / limit))
    reset_at = bucket.get("reset_at")
    return {
        "limit": limit,
        "remaining": remaining,
        "remaining_fraction": fraction,
        "reset_at": reset_at,
        "reset_in_seconds": (
            max(0.0, reset_at - now) if isinstance(reset_at, (int, float)) else None
        ),
    }


def snapshot_out(
    user_id: str | None, provider_id: str, *, now: float | None = None,
) -> dict[str, Any]:
    """The quota view for one provider: known numbers or honest unknown."""
    moment = time.time() if now is None else now
    entry = _store.get((user_id or "", provider_id)) if user_id else None
    if entry is None:
        return {
            "provider_id": provider_id, "known": False, "stale": False,
            "source": None, "observed_at": None,
            "requests": None, "tokens": None, "credits": None,
            "remaining_fraction": None, "reset_at": None,
            "note": "This provider has not reported quota to Sangam yet.",
        }
    requests = _bucket_out(entry.get("requests"), moment)
    tokens = _bucket_out(entry.get("tokens"), moment)
    credits_raw = entry.get("credits")
    credits = None
    if isinstance(credits_raw, dict):
        credits = _bucket_out(credits_raw, moment)
        credits["used"] = credits_raw.get("used")
        credits["is_free_tier"] = bool(credits_raw.get("is_free_tier"))
    # The binding constraint is the emptiest known bucket.
    fractions = [b["remaining_fraction"] for b in (requests, tokens, credits)
                 if b and b["remaining_fraction"] is not None]
    resets = [b["reset_at"] for b in (requests, tokens)
              if b and isinstance(b.get("reset_at"), (int, float))]
    reset_at = min(resets) if resets else None
    observed_at = entry.get("observed_at")
    stale = bool(
        (reset_at is not None and reset_at <= moment)
        or (isinstance(observed_at, (int, float))
            and moment - observed_at > STALE_AFTER_SECONDS
            and reset_at is None)
    )
    return {
        "provider_id": provider_id,
        "known": True,
        "stale": stale,
        "source": entry.get("source"),
        "observed_at": observed_at,
        "requests": requests,
        "tokens": tokens,
        "credits": credits,
        # Stale numbers are shown (labelled stale) but routing must
        # not rank on them: the fraction routing sees is None.
        "remaining_fraction": None if stale else (min(fractions) if fractions else None),
        "reset_at": reset_at,
        "note": ("Provider-reported quota; the window has reset since, "
                 "so routing treats headroom as unknown until the next report."
                 if stale else "Provider-reported quota."),
    }


def quota_by_provider(
    user_id: str | None, provider_ids: Any, *, now: float | None = None,
) -> dict[str, dict[str, Any]]:
    """Snapshots for routing: provider id -> :func:`snapshot_out`."""
    return {pid: snapshot_out(user_id, pid, now=now) for pid in provider_ids}


def clear_quota_telemetry(user_id: str | None = None) -> None:
    """Forget snapshots (tests; account removal)."""
    if user_id is None:
        _store.clear()
        return
    for key in [k for k in _store if k[0] == user_id]:
        del _store[key]


# ---------------------------------------------------------------------------
# Provider quota endpoint refresh (OpenRouter credits)
# ---------------------------------------------------------------------------

async def refresh_provider_quota(
    user_id: str, provider_id: str, api_key: str | None,
    *, client: Any = None,
) -> dict[str, Any]:
    """Fetch provider-reported quota where a documented endpoint exists.

    Returns the snapshot view plus ``refreshed`` / ``refresh_note``.
    Providers without a quota endpoint, and fetch failures, leave any
    existing snapshot untouched and say why — never a guessed number.
    ``client`` is injectable for tests (an httpx.AsyncClient-like).
    """
    if provider_id not in QUOTA_ENDPOINT_PROVIDERS:
        return {
            **snapshot_out(user_id, provider_id), "refreshed": False,
            "refresh_note": (
                f"{provider_id} does not publish a per-key quota endpoint "
                "Sangam can read; quota is learned from rate-limit "
                "response headers when it reports them."),
        }
    if not api_key:
        return {
            **snapshot_out(user_id, provider_id), "refreshed": False,
            "refresh_note": "No key is configured for this provider.",
        }
    owns_client = client is None
    try:
        if owns_client:
            from ..http_client import async_client  # noqa: PLC0415,TID252 — lazy: cycle avoidance

            client = async_client(timeout=10.0)
        response = await client.get(
            "https://openrouter.ai/api/v1/auth/key",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        response.raise_for_status()
        snapshot = parse_openrouter_key_payload(response.json())
    except Exception as exc:  # noqa: BLE001 — honest failure, keep old snapshot
        return {
            **snapshot_out(user_id, provider_id), "refreshed": False,
            "refresh_note": f"Quota refresh failed: {type(exc).__name__}.",
        }
    finally:
        if owns_client and client is not None:
            with contextlib.suppress(Exception):
                await client.aclose()
    if snapshot is None:
        return {
            **snapshot_out(user_id, provider_id), "refreshed": False,
            "refresh_note": "The provider's quota endpoint returned no quota fields.",
        }
    record_snapshot(user_id, provider_id, snapshot, source="quota_endpoint")
    return {
        **snapshot_out(user_id, provider_id), "refreshed": True,
        "refresh_note": "Quota refreshed from the provider's own key endpoint.",
    }
