"""Provider resilience: retries with backoff and circuit breakers.

This module is intentionally dependency-light (stdlib + asyncio only at
import time) so it can be imported standalone. The default retryability
check lazily imports :func:`backend.response_events.normalize_error`,
which maps provider exceptions to a ``retryable`` flag (429 / 5xx /
timeouts / network errors are retryable; auth and client errors are not).

Safe-retry policy (SG-0402; the per-provider contracts for SG-0425 and
the per-provider timeouts for SG-0426 live in the tables below):

- Retryable (transient provider failures only): 429 without a usable
  ``Retry-After`` (retried with backoff), retryable 5xx per the provider
  contract (500/502/503/504, plus Anthropic 529), HTTP 408, timeouts,
  and network errors. A 429 WITH a ``Retry-After`` is NEVER silently
  waited out: the wait is surfaced to the user via
  ``NormalizedError.retry_after_seconds`` and the message (D-R2).
- Never retried: authentication (401/403), quota/billing (402 /
  insufficient_quota), model-not-found (404), other 4xx, context-length
  and content-filter failures, ``asyncio.CancelledError`` (cancellation
  is a user action, never a failure to retry), streams after the first
  chunk has been yielded (retrying would duplicate content for the
  downstream consumer), and media completion (a billed, non-idempotent
  generation — a retry could double-bill, D-R3).
- Backoff is exponential with jitter (SG-0403): the delay before retry
  ``attempt`` (0-based) is ``min(max_delay, base_delay * 2**attempt)``
  plus uniform jitter of 0–25% of the delay, per operation in
  :data:`RETRY_POLICIES`. Workflow-node retries are out of scope here:
  they allow at most 2 retries at 0.05s·(attempt+1), which is already
  exponential-shaped for that range.
- Timeouts are per-read/idle timeouts, NOT total stream budgets
  (SG-0426, D-R1): a slow-but-alive stream (long reasoning) must never
  be cut off by a total timeout, so no facade-level total timeout is
  applied; each adapter enforces its table timeout on its own reads.
  A hung provider therefore fails with a timeout error within the
  table bound instead of hanging forever.
- Live-provider behaviour is BLOCKED (no live accounts in this
  environment); these contracts are fixture-verified only (D-R5).
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


@dataclass(frozen=True)
class RetryPolicy:
    """Backoff contract for one operation (SG-0403).

    ``attempts`` is the total number of tries (1 = no retry).
    The delay before retry ``attempt`` (0-based) is
    ``min(max_delay, base_delay * 2**attempt)`` plus uniform jitter
    of 0–25% of the delay (see :func:`_backoff_delay`).
    """

    attempts: int
    base_delay: float
    max_delay: float

    def kwargs(self) -> dict[str, float | int]:
        """Keyword arguments for :func:`retry_async` / stream retry loops."""
        return {
            "attempts": self.attempts,
            "base_delay": self.base_delay,
            "max_delay": self.max_delay,
        }


#: Per-operation retry/backoff contracts (SG-0403). Chat and
#: response-events streams share values today but are separate entries
#: so either can change without touching the other. The provider probe
#: never retries: a probe is a health check, and retrying it would only
#: delay the status the caller is waiting for.
RETRY_POLICIES: dict[str, RetryPolicy] = {
    "chat_stream": RetryPolicy(attempts=3, base_delay=0.5, max_delay=8.0),
    "response_events_stream": RetryPolicy(attempts=3, base_delay=0.5, max_delay=8.0),
    "catalog_fetch": RetryPolicy(attempts=3, base_delay=0.5, max_delay=8.0),
    "provider_probe": RetryPolicy(attempts=1, base_delay=0.0, max_delay=0.0),
}


def retry_policy(operation: str) -> RetryPolicy:
    """Return the backoff contract for ``operation`` (default: chat stream)."""
    return RETRY_POLICIES.get(operation, RETRY_POLICIES["chat_stream"])


#: Provider error codes that are transient by definition, whatever the
#: HTTP status (SG-0425). Matched against the provider error body's
#: ``code``/``type``/``status`` fields (substring match, so
#: ``overloaded_error`` matches ``overloaded``).
TRANSIENT_ERROR_CODES: frozenset[str] = frozenset({
    "overloaded",
    "server_error",
    "service_unavailable",
    "temporarily_unavailable",
    "internal_error",
})


@dataclass(frozen=True)
class ProviderRetryContract:
    """Per-provider retry matrix entry (SG-0425).

    ``retryable_statuses`` is the full set of HTTP statuses that may be
    retried for this provider (429/5xx are the shared core; Anthropic
    additionally documents 529 Overloaded). ``rate_limit_statuses``
    names the statuses that mean "rate limited" for this provider.
    ``transient_error_codes`` is the shared transient-code set above
    (kept per entry so a vendor can diverge later without code
    changes). ``honor_retry_after`` records that a 429 carrying a
    usable ``Retry-After`` is surfaced to the user, never silently
    waited out (D-R2).
    """

    retryable_statuses: frozenset[int]
    rate_limit_statuses: frozenset[int]
    transient_error_codes: frozenset[str] = TRANSIENT_ERROR_CODES
    honor_retry_after: bool = True


#: The shared retryable-status core: 408 (request timeout), 429 (rate
#: limit), and the transient 5xx (500/502/503/504). Exotic 5xx such as
#: 501 (not implemented) are deliberately NOT in the set: they will not
#: fix themselves on retry.
_BASE_RETRYABLE_STATUSES: frozenset[int] = frozenset({408, 429, 500, 502, 503, 504})
_BASE_RATE_LIMIT_STATUSES: frozenset[int] = frozenset({429})

#: All 11 registry providers (SG-0425). Every vendor shares the core
#: set today; only Anthropic documents an extra retryable status (529
#: Overloaded). The table exists so a vendor divergence is a data
#: change, and so tests can pin each provider's matrix explicitly.
PROVIDER_RETRY_CONTRACTS: dict[str, ProviderRetryContract] = {
    pid: ProviderRetryContract(
        retryable_statuses=_BASE_RETRYABLE_STATUSES | ({529} if pid == "anthropic" else set()),
        rate_limit_statuses=_BASE_RATE_LIMIT_STATUSES,
    )
    for pid in (
        "openai", "anthropic", "nvidia", "together", "groq",
        "openrouter", "deepseek", "mistral", "gemini", "ollama", "gateway",
    )
}


def provider_retry_contract(provider_id: str | None) -> ProviderRetryContract | None:
    """Return the retry matrix entry for ``provider_id`` (None if unknown)."""
    if not provider_id:
        return None
    return PROVIDER_RETRY_CONTRACTS.get(provider_id)


@dataclass(frozen=True)
class ProviderTimeouts:
    """Per-provider timeout contract (SG-0426, D-R1).

    ``stream_seconds`` is the per-read/idle timeout for chat/streaming
    calls — the bound within which a hung provider fails with a timeout
    error. ``connect_seconds`` is the connect timeout where the adapter
    sets one separately (None = single-timeout path, e.g. LiteLLM,
    where only ``stream_seconds`` is passed through).
    """

    stream_seconds: float
    connect_seconds: float | None


#: Per-provider stream timeouts (SG-0426). Values are the ones the
#: adapters already used as scattered literals, now pinned in one
#: place: Anthropic/Mistral native httpx 60s, LiteLLM paths 60s,
#: NVIDIA 120s/connect 10s, Ollama 90s/connect 5s. Non-stream
#: operations have their own constants below (catalog 20s, probe 5s);
#: media completion keeps its own 120s constant in
#: ``openai_compatible.MEDIA_COMPLETION_TIMEOUT_SECONDS`` (billed,
#: non-idempotent generation, never auto-retried per D-R3).
PROVIDER_TIMEOUTS: dict[str, ProviderTimeouts] = {
    "openai": ProviderTimeouts(stream_seconds=60.0, connect_seconds=None),
    "anthropic": ProviderTimeouts(stream_seconds=60.0, connect_seconds=60.0),
    "nvidia": ProviderTimeouts(stream_seconds=120.0, connect_seconds=10.0),
    "together": ProviderTimeouts(stream_seconds=60.0, connect_seconds=None),
    "groq": ProviderTimeouts(stream_seconds=60.0, connect_seconds=None),
    "openrouter": ProviderTimeouts(stream_seconds=60.0, connect_seconds=None),
    "deepseek": ProviderTimeouts(stream_seconds=60.0, connect_seconds=None),
    "mistral": ProviderTimeouts(stream_seconds=60.0, connect_seconds=60.0),
    "gemini": ProviderTimeouts(stream_seconds=60.0, connect_seconds=None),
    "ollama": ProviderTimeouts(stream_seconds=90.0, connect_seconds=5.0),
    "gateway": ProviderTimeouts(stream_seconds=60.0, connect_seconds=None),
}

#: Fallback stream timeout for a provider id with no table entry.
DEFAULT_STREAM_TIMEOUT_SECONDS = 60.0

#: Model-catalog fetch timeout (SG-0426, non-stream operation).
CATALOG_FETCH_TIMEOUT_SECONDS = 20.0

#: Provider reachability probe timeout (SG-0426, non-stream operation).
PROVIDER_PROBE_TIMEOUT_SECONDS = 5.0


def provider_stream_timeout(provider_id: str | None) -> float:
    """Per-read stream timeout seconds for ``provider_id`` (default 60s)."""
    entry = PROVIDER_TIMEOUTS.get(provider_id) if provider_id else None
    return entry.stream_seconds if entry else DEFAULT_STREAM_TIMEOUT_SECONDS


def provider_stream_connect_timeout(provider_id: str | None) -> float | None:
    """Connect timeout seconds for ``provider_id`` (None = single timeout)."""
    entry = PROVIDER_TIMEOUTS.get(provider_id) if provider_id else None
    return entry.connect_seconds if entry else None


class CircuitState(StrEnum):
    """Lifecycle states of a :class:`CircuitBreaker`."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(Exception):
    """Raised when a provider's circuit breaker is open."""

    def __init__(self, name: str, retry_after: float) -> None:
        super().__init__(
            f"Circuit breaker open for provider '{name}'; retry after {retry_after:.1f}s"
        )
        self.name = name
        self.retry_after = retry_after


def _default_is_retryable(exc: BaseException) -> bool:
    """Retryability via the canonical error normalizer (lazy import).

    A 429 carrying a usable ``Retry-After`` is NOT retried here: the
    wait is surfaced to the user instead of silently waited out (D-R2).
    """
    from backend.response_events import normalize_error

    normalized = normalize_error(exc)
    return normalized.retryable and not normalized.retry_after_seconds


def is_retryable_error(exc: BaseException, provider: str | None = None) -> bool:
    """Shared retryability rule for provider call sites (SG-0402).

    Same rule as :func:`_default_is_retryable` but with the provider
    known, so the per-provider contract in :func:`normalize_error`
    applies. Used by the catalog-fetch retry and by
    :func:`backend.providers._stream_with_resilience`.
    """
    from backend.response_events import normalize_error

    normalized = normalize_error(exc, provider=provider)
    return normalized.retryable and not normalized.retry_after_seconds


def _backoff_delay(attempt: int, base_delay: float, max_delay: float) -> float:
    """Exponential backoff with jitter for a 0-based retry ``attempt``."""
    delay = min(max_delay, base_delay * 2**attempt)
    return delay + random.uniform(0, 0.25 * delay)


async def retry_async(
    call: Callable[[], Awaitable[Any]],
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 8.0,
    is_retryable: Callable[[BaseException], bool] | None = None,
) -> Any:
    """Call zero-arg async ``call`` with retries on retryable errors.

    Sleeps ``min(max_delay, base_delay * 2**attempt)`` plus jitter between
    attempts. ``asyncio.CancelledError`` is never retried.
    """
    check = is_retryable or _default_is_retryable
    for attempt in range(attempts):
        try:
            return await call()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if attempt >= attempts - 1 or not check(exc):
                raise
            await asyncio.sleep(_backoff_delay(attempt, base_delay, max_delay))
    raise RuntimeError("retry_async exhausted attempts without result")  # pragma: no cover


class CircuitBreaker:
    """Per-provider circuit breaker: fail fast when a provider is down.

    After ``failure_threshold`` consecutive failures the breaker opens and
    :meth:`guard` raises :class:`CircuitOpenError` until ``cooldown_seconds``
    elapse. Then one probe is allowed (half-open): success closes the
    breaker, failure re-opens it.
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        cooldown_seconds: float = 60.0,
        half_open_probe: bool = True,
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.half_open_probe = half_open_probe
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._opened_at: float | None = None
        self._probe_in_flight = False
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        return self._state

    @property
    def failures(self) -> int:
        return self._failures

    def retry_after(self) -> float:
        """Seconds until the breaker allows a probe (0 if not open)."""
        if self._state != CircuitState.OPEN or self._opened_at is None:
            return 0.0
        return max(0.0, self.cooldown_seconds - (time.monotonic() - self._opened_at))

    async def guard(self) -> None:
        """Raise :class:`CircuitOpenError` if calls are currently blocked."""
        async with self._lock:
            if self._state == CircuitState.OPEN:
                remaining = self.retry_after()
                if remaining > 0:
                    raise CircuitOpenError(self.name, remaining)
                # Cooldown elapsed: allow a single half-open probe.
                if self.half_open_probe and self._probe_in_flight:
                    raise CircuitOpenError(self.name, 0.0)
                self._state = CircuitState.HALF_OPEN
                self._probe_in_flight = True
            elif self._state == CircuitState.HALF_OPEN and self._probe_in_flight:
                raise CircuitOpenError(self.name, 0.0)

    def release_probe_now(self) -> None:
        """FIX9-CHAT: a cancelled half-open probe (user pressed
        Stop) recorded neither success nor failure, leaving
        ``_probe_in_flight`` set forever — every later message was
        refused with retry-after 0 until restart. Synchronous on
        purpose: it must run inside a cancellation handler, where
        awaiting the lock may never complete. The breaker returns
        to open with its (already elapsed) cooldown, so the next
        caller becomes the new probe."""
        if self._state == CircuitState.HALF_OPEN and self._probe_in_flight:
            self._probe_in_flight = False
            self._state = CircuitState.OPEN

    async def record_success(self) -> None:
        async with self._lock:
            self._failures = 0
            self._state = CircuitState.CLOSED
            self._probe_in_flight = False
            self._opened_at = None

    async def record_failure(self) -> None:
        async with self._lock:
            self._failures += 1
            self._probe_in_flight = False
            if self._state == CircuitState.HALF_OPEN or self._failures >= self.failure_threshold:
                self._state = CircuitState.OPEN
                self._opened_at = time.monotonic()


class CircuitBreakerRegistry:
    """Owns one :class:`CircuitBreaker` per provider id (created on demand)."""

    def __init__(
        self,
        failure_threshold: int = 5,
        cooldown_seconds: float = 60.0,
        half_open_probe: bool = True,
    ) -> None:
        self._defaults = {
            "failure_threshold": failure_threshold,
            "cooldown_seconds": cooldown_seconds,
            "half_open_probe": half_open_probe,
        }
        self._breakers: dict[str, CircuitBreaker] = {}

    def get(self, provider_id: str) -> CircuitBreaker:
        """Return the breaker for ``provider_id``, creating it on demand."""
        breaker = self._breakers.get(provider_id)
        if breaker is None:
            breaker = CircuitBreaker(provider_id, **self._defaults)
            self._breakers[provider_id] = breaker
        return breaker

    def states(self) -> dict[str, dict[str, Any]]:
        """Snapshot of every known breaker for health reporting."""
        return {
            pid: {
                "state": b.state.value,
                "failures": b.failures,
                "retry_after": b.retry_after(),
            }
            for pid, b in self._breakers.items()
        }


#: Module-level registry used by the provider facade.
breakers = CircuitBreakerRegistry()
