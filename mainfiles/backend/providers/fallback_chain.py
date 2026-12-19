"""
fallback_chain.py — provider fallback with circuit breakers and quotas (Phase 6.4d).

Tries providers in priority order. Each provider has:
- Circuit breaker (from resilience.py)
- Quota (max requests per hour, configurable)
- Cooldown after failures
"""
from __future__ import annotations

import asyncio
import contextlib
import math
import time
from typing import Any

from .resilience import CircuitBreakerRegistry


#: Quota-exhaustion cooldowns (P3-26, D-P326-6; scoped in P7-5):
#: a 429 / quota-exceeded benches the CONNECTION that hit it — one
#: pool key, or the env connection — for that account only, until
#: its Retry-After elapses (else the 60 s default). Sibling keys and
#: other accounts keep serving. The unscoped (global) form remains
#: only for callers with no connection identity (no key configured,
#: legacy tests): then the provider as a whole cools down, exactly
#: as P3-26 behaved. DB pool-key health is persisted on the key row
#: (``backend/provider_keys.py``); this in-process registry carries
#: the env connection, scoped provider exhaustion, and mirrors for
#: routing-health reporting.
class _QuotaExhaustion:
    """One provider's live quota-exhaustion cooldown."""

    def __init__(self, provider_id: str, retry_after_seconds: float | None,
                 reason: str | None) -> None:
        from ..quota_routing import quota_cooldown_seconds

        self.provider_id = provider_id
        self.cooldown_seconds = quota_cooldown_seconds(retry_after_seconds)
        self.reason = reason or "quota_exceeded"
        self._until = time.monotonic() + self.cooldown_seconds

    def expired(self) -> bool:
        return time.monotonic() >= self._until

    def seconds_remaining(self) -> float:
        return max(0.0, self._until - time.monotonic())

    def state(self) -> dict[str, Any]:
        return {
            "reason": self.reason,
            "cooldown_seconds": round(self.cooldown_seconds, 1),
            "seconds_remaining": round(self.seconds_remaining(), 1),
        }


class ProviderQuota:
    """Track per-provider usage against a quota."""

    def __init__(self, max_requests_per_hour: int = 1000):
        self.max_requests = max_requests_per_hour
        self._requests: list[float] = []  # timestamps

    def check(self) -> tuple[bool, str | None]:
        """Check if quota allows another request."""
        now = time.time()
        # Remove old entries (> 1 hour)
        self._requests = [t for t in self._requests if now - t < 3600]
        if len(self._requests) >= self.max_requests:
            return False, f"Quota exceeded ({self.max_requests}/hour)"
        return True, None

    def record(self):
        self._requests.append(time.time())

    def usage(self) -> dict[str, Any]:
        now = time.time()
        recent = [t for t in self._requests if now - t < 3600]
        return {
            "used": len(recent),
            "limit": self.max_requests,
            "remaining": max(0, self.max_requests - len(recent)),
        }


STRATEGIES = ("priority", "cost-optimized", "headroom", "quota-weighted",
              "round-robin", "fail-closed")


def choose_provider(candidates: list[str], strategy: str,
                    states: dict[str, dict[str, Any]],
                    costs: dict[str, float] | None = None,
                    billable: set[str] | None = None,
                    round_robin_state: dict[str, Any] | None = None,
                    ) -> tuple[str | None, dict[str, Any]]:
    """Smart-gateway strategy layer over Sangam's provider registry (pure).

    ``states`` maps provider id -> get_states() shape (circuit,
    quota{remaining, limit}, plus optional latency_ms / cost_per_1k).
    A provider is healthy when its circuit is closed (or unknown —
    unknown is treated as closed only when no circuit info exists)
    and its quota has remaining capacity. Returns (provider, reasons);
    provider is None when no candidate is usable — including
    fail-closed, which NEVER falls back to a billable provider.

    - priority: first healthy candidate in order.
    - cost-optimized: lowest cost among healthy (costs arg, else
      per-provider cost_per_1k in states; no cost data anywhere ->
      falls back to priority, and says so).
    - headroom: most absolute quota remaining.
    - quota-weighted: highest remaining FRACTION of quota (differs
      from headroom when limits differ).
    - round-robin: next healthy candidate after the stored index;
      the index advances in round_robin_state (caller-owned).
    - fail-closed: healthy AND not in ``billable``; if none, None.
    Session pinning is separate (FallbackChain.pin_session): a pinned
    conversation stays on its provider unless it fails.
    """
    # FIX34-BACKEND: junk shapes crashed the router (a stored
    # strategy with padding, a non-text strategy, corrupt
    # per-provider state) instead of routing around them.
    # Padding/case is the same strategy; a non-text strategy
    # is unknown and raises like any unknown name; corrupt
    # state makes that candidate unhealthy, never the send.
    strategy = (strategy.strip().lower()
                if isinstance(strategy, str) and strategy.strip()
                else strategy if strategy else "priority")
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown routing strategy: {strategy!r} "
                         f"(known: {', '.join(STRATEGIES)})")
    billable = billable if isinstance(billable, (set, frozenset)) else set()
    costs = costs if isinstance(costs, dict) else {}
    states = states if isinstance(states, dict) else {}
    candidates = list(dict.fromkeys(
        c for c in (candidates or []) if isinstance(c, str) and c))

    def _finite(value: Any) -> float | None:
        # FIX9-CHAT: NaN/inf/bool are unknown numbers, never a
        # winning cost, quota, or fraction (NaN comparisons made
        # the first candidate "win" with reason "... (nan)").
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value) if math.isfinite(value) else None

    def _healthy(pid: str) -> bool:
        st = states.get(pid, {})
        if not isinstance(st, dict):
            return False
        circuit = st.get("circuit")
        if circuit not in (None, "closed"):
            return False
        # P3-26: a quota-exhausted provider (live 429 cooldown) is not
        # healthy until its cooldown lapses — states without the key
        # (older callers) behave as before.
        if st.get("quota_exhausted"):
            return False
        quota = st.get("quota") or {}
        if not isinstance(quota, dict):
            return False
        remaining = quota.get("remaining")
        if remaining is not None:
            known = _finite(remaining)
            if known is None or known <= 0:
                return False
        return True

    healthy = [p for p in candidates if _healthy(p)]
    if strategy == "fail-closed":
        healthy = [p for p in healthy if p not in billable]
        if not healthy:
            return None, {"strategy": strategy, "available": False,
                          "reason": "fail-closed: no non-billable provider available; "
                                    "refusing to fall back to a billable provider"}
        return healthy[0], {"strategy": strategy, "available": True,
                            "reason": "first healthy non-billable provider in priority order"}
    if not healthy:
        return None, {"strategy": strategy, "available": False,
                      "reason": "no healthy provider with quota remaining"}
    if strategy == "priority":
        return healthy[0], {"strategy": strategy, "available": True,
                            "reason": "first healthy provider in priority order"}
    if strategy == "cost-optimized":
        def _cost(pid: str) -> float | None:
            raw = costs[pid] if pid in costs else (
                states.get(pid, {}) if isinstance(
                    states.get(pid, {}), dict) else {}
            ).get("cost_per_1k")
            known = _finite(raw)
            return known if known is not None and known >= 0 else None
        priced = [(pid, _cost(pid)) for pid in healthy]
        if all(c is None for _, c in priced):
            return healthy[0], {"strategy": strategy, "available": True,
                                "reason": "no cost data for any provider — fell back to priority order"}
        pid = min(priced, key=lambda kv: (kv[1] if kv[1] is not None else float("inf"),
                                          healthy.index(kv[0])))[0]
        return pid, {"strategy": strategy, "available": True,
                     "reason": f"lowest known cost among healthy providers ({_cost(pid)})"}
    if strategy == "headroom":
        def _remaining(pid: str) -> float:
            st = states.get(pid, {})
            quota = st.get("quota") if isinstance(st, dict) else None
            raw = quota.get("remaining", 0) if isinstance(quota, dict) else 0
            return _finite(raw) or 0.0
        pid = max(healthy, key=lambda p: (_remaining(p), -healthy.index(p)))
        return pid, {"strategy": strategy, "available": True,
                     "reason": f"most absolute quota remaining ({_remaining(pid)})"}
    if strategy == "quota-weighted":
        def _fraction(pid: str) -> float:
            st = states.get(pid, {})
            q = st.get("quota") if isinstance(st, dict) else None
            q = q if isinstance(q, dict) else {}
            limit = _finite(q.get("limit"))
            remaining = _finite(q.get("remaining"))
            if not limit or limit <= 0 or remaining is None:
                return 0.0
            return remaining / limit
        pid = max(healthy, key=lambda p: (_fraction(p), -healthy.index(p)))
        return pid, {"strategy": strategy, "available": True,
                     "reason": f"highest remaining quota fraction ({_fraction(pid):.2f})"}
    # round-robin
    state = round_robin_state if round_robin_state is not None else {}
    # FIX9-CHAT: a corrupt stored index restarts the rotation
    # instead of crashing the send.
    raw_idx = state.get("index", 0)
    idx = raw_idx if type(raw_idx) is int and raw_idx >= 0 else 0
    order = candidates
    for step in range(len(order)):
        pid = order[(idx + step) % len(order)]
        if pid in healthy:
            state["index"] = (idx + step + 1) % len(order)
            return pid, {"strategy": strategy, "available": True,
                         "reason": f"round-robin turn after index {idx}"}
    return None, {"strategy": strategy, "available": False,
                  "reason": "round-robin found no healthy provider"}


# FIX23-SPEED: scoped bench/terminal/lockout/pin registries are
# LRU-bounded. Keys carry connection/model/session ids, entries
# for deleted keys and finished sessions were never removed, and
# connection_states() scans every map — growth was for the process
# life. Eviction only loses a bench/pin hint: the connection is
# reprobed on next use and re-benched if still bad (the FIX22
# quota-LRU precedent); DB pool-key health is unaffected.
_STATE_MAP_MAX = 1024


def _bounded_put(store: dict, key, value) -> None:
    store.pop(key, None)  # refresh recency
    store[key] = value
    while len(store) > _STATE_MAP_MAX:
        store.pop(next(iter(store)))


class FallbackChain:
    """Try providers in order, with circuit breakers and quotas."""

    def __init__(self):
        self.breakers = CircuitBreakerRegistry()
        self.quotas: dict[str, ProviderQuota] = {}
        # P3-26: live quota-exhaustion cooldowns, keyed by provider id
        # (global — only for unscoped/unknown-connection failures).
        self._quota_exhaustions: dict[str, _QuotaExhaustion] = {}
        # P7-5 scoped state, keyed by (user_id, provider_id[, connection]).
        # connection_id is a pool key id or "env" for the operator key.
        self._connection_cooldowns: dict[tuple[str, str, str], _QuotaExhaustion] = {}
        self._connection_terminals: dict[tuple[str, str, str], str] = {}
        self._model_lockouts: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        # Provider exhausted FOR one account (every connection benched):
        # routing for that account skips it; other accounts unaffected.
        self._scoped_provider_cooldowns: dict[tuple[str, str], _QuotaExhaustion] = {}
        self._order: list[str] = []
        self._pins: dict[str, str] = {}
        self._rr_state: dict[str, Any] = {"index": 0}

    @property
    def provider_order(self) -> list[str]:
        """Configured provider priority order (a copy)."""
        return list(self._order)

    # ------------------------------------------------------- quota cooldown
    def record_quota_exhausted(
        self,
        provider_id: str,
        retry_after_seconds: float | None = None,
        reason: str | None = None,
        *,
        user_id: str | None = None,
        connection_id: str | None = None,
    ) -> dict[str, Any]:
        """Cool a connection (or, unscoped, a provider) after a 429.

        P7-5: with ``user_id`` + ``connection_id`` (a pool key id or
        ``"env"``) only that connection benches, for that account
        only — the provider stays up for sibling keys and every
        other account. Without them the legacy P3-26 global provider
        cooldown applies (unknown connection). The cooldown is
        Retry-After when usable (clamped 1–900 s), else 60 s.
        """
        entry = _QuotaExhaustion(provider_id, retry_after_seconds, reason)
        if user_id and connection_id:
            _bounded_put(self._connection_cooldowns,
                         (user_id, provider_id, connection_id), entry)
        else:
            _bounded_put(self._quota_exhaustions, provider_id, entry)
        return entry.state()

    def record_scoped_provider_cooldown(
        self, user_id: str, provider_id: str,
        retry_after_seconds: float | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Every connection of ``provider_id`` is benched FOR this account.

        Routing for this account skips the provider until the
        cooldown lapses; other accounts are unaffected (P7-5).
        """
        entry = _QuotaExhaustion(provider_id, retry_after_seconds, reason)
        _bounded_put(self._scoped_provider_cooldowns,
                      (user_id, provider_id), entry)
        return entry.state()

    def record_connection_terminal(
        self, user_id: str, provider_id: str, connection_id: str, reason: str,
    ) -> None:
        """Terminal state (auth-invalid / credits-exhausted): this
        connection stops being selected until manually re-enabled."""
        _bounded_put(self._connection_terminals,
                      (user_id, provider_id, connection_id), reason)
        self._connection_cooldowns.pop((user_id, provider_id, connection_id), None)

    def record_model_lockout(
        self, user_id: str, provider_id: str, connection_id: str,
        model_id: str, reason: str,
        retry_after_seconds: float | None = None,
    ) -> None:
        """Lock one model on one connection (timed, or until re-enabled)."""
        until = None
        if retry_after_seconds is not None:
            from ..quota_routing import quota_cooldown_seconds

            until = time.monotonic() + quota_cooldown_seconds(retry_after_seconds)
        _bounded_put(
            self._model_lockouts,
            (user_id, provider_id, connection_id, model_id),
            {"reason": reason, "until": until})

    def clear_connection_state(
        self, user_id: str, provider_id: str, connection_id: str,
    ) -> None:
        """Manual re-enable / key replaced: forget bench/terminal/lockouts."""
        self._connection_cooldowns.pop((user_id, provider_id, connection_id), None)
        self._connection_terminals.pop((user_id, provider_id, connection_id), None)
        for key in [k for k in self._model_lockouts
                    if k[:3] == (user_id, provider_id, connection_id)]:
            del self._model_lockouts[key]
        self._scoped_provider_cooldowns.pop((user_id, provider_id), None)

    def connection_state(
        self, user_id: str | None, provider_id: str, connection_id: str,
        model_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Why this connection cannot serve (None = it can).

        Returns ``{"state": "terminal"|"cooldown"|"model_locked", ...}``.
        A global (unscoped) provider cooldown benches every
        connection; scoped state only its own account's.
        """
        if self.quota_exhausted(provider_id):
            return {"state": "cooldown", "scope": "provider",
                    **(self.quota_exhaustion(provider_id) or {})}
        if not user_id:
            return None
        key = (user_id, provider_id, connection_id)
        terminal = self._connection_terminals.get(key)
        if terminal:
            return {"state": "terminal", "terminal_reason": terminal}
        entry = self._connection_cooldowns.get(key)
        if entry is not None:
            if entry.expired():
                del self._connection_cooldowns[key]
            else:
                return {"state": "cooldown", "scope": "connection",
                        **entry.state()}
        if model_id:
            lock = self._model_lockouts.get(
                (user_id, provider_id, connection_id, model_id))
            if lock is not None:
                until = lock.get("until")
                if until is not None and time.monotonic() >= until:
                    del self._model_lockouts[
                        (user_id, provider_id, connection_id, model_id)]
                else:
                    return {"state": "model_locked",
                            "reason": lock.get("reason"),
                            "model_id": model_id,
                            "seconds_remaining": (
                                round(max(0.0, until - time.monotonic()), 1)
                                if until is not None else None),
                            "manual_reenable_required": until is None}
        return None

    def connection_states(
        self, user_id: str, provider_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """All scoped bench/terminal/lockout state for one account."""
        out: list[dict[str, Any]] = []
        for (uid, pid, conn), entry in list(self._connection_cooldowns.items()):
            if uid != user_id or (provider_id and pid != provider_id):
                continue
            if entry.expired():
                del self._connection_cooldowns[(uid, pid, conn)]
                continue
            out.append({"provider_id": pid, "connection_id": conn,
                        "state": "cooldown", **entry.state()})
        for (uid, pid, conn), reason in self._connection_terminals.items():
            if uid == user_id and (not provider_id or pid == provider_id):
                out.append({"provider_id": pid, "connection_id": conn,
                            "state": "terminal", "terminal_reason": reason})
        for (uid, pid, conn, model), lock in list(self._model_lockouts.items()):
            if uid != user_id or (provider_id and pid != provider_id):
                continue
            until = lock.get("until")
            if until is not None and time.monotonic() >= until:
                del self._model_lockouts[(uid, pid, conn, model)]
                continue
            out.append({"provider_id": pid, "connection_id": conn,
                        "state": "model_locked", "model_id": model,
                        "reason": lock.get("reason"),
                        "seconds_remaining": (
                            round(max(0.0, until - time.monotonic()), 1)
                            if until is not None else None),
                        "manual_reenable_required": until is None})
        return out

    def quota_exhausted(
        self, provider_id: str, user_id: str | None = None,
    ) -> bool:
        """Whether ``provider_id`` is cooled down (globally, or for
        ``user_id`` when every connection of theirs is benched)."""
        entry = self._quota_exhaustions.get(provider_id)
        if entry is not None:
            if entry.expired():
                del self._quota_exhaustions[provider_id]
            else:
                return True
        if user_id:
            scoped = self._scoped_provider_cooldowns.get((user_id, provider_id))
            if scoped is not None:
                if scoped.expired():
                    del self._scoped_provider_cooldowns[(user_id, provider_id)]
                else:
                    return True
        return False

    def quota_exhaustion(
        self, provider_id: str, user_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Cooldown state for ``provider_id`` (None when not cooled down)."""
        entry = self._quota_exhaustions.get(provider_id)
        if entry is not None and not entry.expired():
            return entry.state()
        if user_id:
            scoped = self._scoped_provider_cooldowns.get((user_id, provider_id))
            if scoped is not None and not scoped.expired():
                return {**scoped.state(), "scope": "account"}
        return None

    def cooled_down_providers(
        self, user_id: str | None = None,
    ) -> frozenset[str]:
        """Provider ids cooled down globally, plus — for ``user_id``
        — providers exhausted for that account. One account's 429
        never cools a provider for another (P7-5)."""
        cooled = {pid for pid in list(self._quota_exhaustions)
                  if self.quota_exhausted(pid)}
        if user_id:
            cooled |= {pid for (uid, pid) in list(self._scoped_provider_cooldowns)
                       if uid == user_id and self.quota_exhausted(pid, user_id)}
        return frozenset(cooled)

    def configure(self, provider_ids: list[str], quotas: dict[str, int] | None = None):
        """Set provider priority order and quotas."""
        self._order = provider_ids
        for pid in provider_ids:
            if pid not in self.quotas:
                limit = (quotas or {}).get(pid, 1000)
                self.quotas[pid] = ProviderQuota(limit)

    def pin_session(self, session_id: str, provider_id: str) -> None:
        """Pin a conversation to a provider (Smart gateway session pinning):
        it stays there unless it fails or the user switches. Unpin
        with unpin_session; a pin to an unknown provider is refused."""
        if provider_id not in self._order:
            raise ValueError(f"Unknown provider: {provider_id}")
        _bounded_put(self._pins, session_id, provider_id)

    def unpin_session(self, session_id: str) -> None:
        self._pins.pop(session_id, None)

    def pinned_provider(self, session_id: str | None) -> str | None:
        if not session_id:
            return None
        provider = self._pins.pop(session_id, None)
        if provider is not None:
            self._pins[session_id] = provider  # refresh LRU recency
        return provider

    def choose(self, strategy: str = "priority",
               candidates: list[str] | None = None,
               costs: dict[str, float] | None = None,
               billable: set[str] | None = None,
               session_id: str | None = None,
               user_id: str | None = None) -> tuple[str | None, dict[str, Any]]:
        """Strategy choice over live chain state. A pinned session
        wins over the strategy (and is reported as such) unless the
        pinned provider is unhealthy — pinning never forces a dead
        provider."""
        cands = candidates or list(self._order)
        states = self.get_states(user_id=user_id)
        pinned = self.pinned_provider(session_id)
        if pinned and pinned in cands:
            st = states.get(pinned, {})
            circuit = st.get("circuit")
            quota = st.get("quota") or {}
            if (circuit in (None, "closed") and not st.get("quota_exhausted")
                    and (quota.get("remaining") is None or quota["remaining"] > 0)):
                return pinned, {"strategy": strategy, "available": True,
                                "reason": f"session pinned to {pinned}",
                                "pinned": True}
        provider, reasons = choose_provider(cands, strategy, states, costs=costs,
                                            billable=billable,
                                            round_robin_state=self._rr_state)
        reasons["pinned"] = False
        return provider, reasons

    def get_states(
        self, user_id: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Circuit breaker + quota state for all providers.

        ``quota_exhausted`` is the global cooldown, or — with
        ``user_id`` — also that account's scoped exhaustion (P7-5:
        another account's benching never shows up here)."""
        result = {}
        for pid in self._order:
            breaker = self.breakers.get(pid)
            quota = self.quotas.get(pid)
            result[pid] = {
                "circuit": breaker.state.value,
                "failures": breaker.failures,
                "retry_after": breaker.retry_after,
                "quota": quota.usage() if quota else None,
                # P3-26: live quota-exhaustion cooldown (None when the
                # provider is not cooled down). /providers/status gains
                # this key automatically.
                "quota_exhausted": self.quota_exhaustion(pid, user_id),
            }
        return result

    async def execute(
        self,
        fn: Any,
        provider_id: str,
        *args,
        **kwargs,
    ) -> Any:
        """Execute with circuit breaker and quota check for a specific provider."""
        # Quota check
        quota = self.quotas.get(provider_id)
        if quota:
            ok, reason = quota.check()
            if not ok:
                raise RuntimeError(f"Provider {provider_id}: {reason}")

        # Circuit breaker guard
        breaker = self.breakers.get(provider_id)
        await breaker.guard()  # Raises CircuitOpenError if open

        try:
            result = await fn(*args, **kwargs)
            await breaker.record_success()
            if quota:
                quota.record()
            return result
        except asyncio.CancelledError:
            breaker.release_probe_now()  # FIX9-CHAT: never wedge half-open
            raise
        except Exception:
            await breaker.record_failure()
            raise

    async def execute_with_fallback(
        self,
        fns: dict[str, Any],
        *args,
        session_id: str | None = None,
        **kwargs,
    ) -> tuple[str, Any]:
        """Try providers in order until one succeeds. Returns (provider_id, result).

        A pinned session's provider is tried first; on failure the
        chain falls through to the normal order (pinning never forces
        a dead provider).

        P3-26 (D-P326-5): when every provider fails, the FIRST
        provider's original exception is re-raised — never a masked
        ``"All providers failed"`` wrapper. The attempt count is
        attached to the exception as ``fallback_attempts`` (best
        effort) for diagnostics.
        """
        first_error: BaseException | None = None
        attempts = 0
        order = list(self._order)
        pinned = self.pinned_provider(session_id)
        if pinned and pinned in order:
            order = [pinned] + [p for p in order if p != pinned]
        for pid in order:
            if pid not in fns:
                continue
            attempts += 1
            try:
                result = await self.execute(fns[pid], pid, *args, **kwargs)
                return pid, result
            except Exception as e:
                if first_error is None:
                    first_error = e
                continue  # Try next provider

        if first_error is not None:
            with contextlib.suppress(Exception):  # noqa: BLE001 — diagnostics only
                first_error.fallback_attempts = attempts  # type: ignore[attr-defined]
            raise first_error
        raise RuntimeError("No providers configured in the fallback chain")


# Global instance
_fallback_chain: FallbackChain | None = None


def get_fallback_chain() -> FallbackChain:
    global _fallback_chain
    if _fallback_chain is None:
        _fallback_chain = FallbackChain()
        # Phase 7: auto-configure with default provider order.
        # Local first (ollama), then cloud providers.
        _fallback_chain.configure([
            "ollama", "openai", "anthropic", "gemini", "groq",
            "together", "openrouter", "deepseek", "mistral", "nvidia",
            "gateway",
        ])
    return _fallback_chain


