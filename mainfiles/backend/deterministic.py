"""
backend/deterministic.py — time freezing + seeded replay (P8-MISC-1, C28).

Verified gap: cassette replay existed with no time freezing, so a
recorded exchange whose body embeds "now" could never replay
deterministically. This module is the opt-in freeze:

- FrozenClock: a clock that returns a fixed instant, optionally
  advancing by a fixed step per read (so code that polls a deadline
  still terminates deterministically).
- deterministic_replay(frozen_at, seed): context manager seeding
  random + exposing the frozen clock via a contextvar. It does NOT
  monkey-patch the server's global time — freezing a live server's
  clock would break auth expiry, rate limits and scheduling.
  Callers that want determinism ask `now()` here; cassette replay
  stamps/serves the recorded frozen_time.
- deterministic_sampling(seed): the sampling preset (temperature 0,
  top_p 1, seed) with an honest note: providers that ignore seed
  are named, determinism is best-effort there, never guaranteed.
"""
from __future__ import annotations

import contextvars
import random
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

_current: contextvars.ContextVar["FrozenClock | None"] = contextvars.ContextVar(
    "sangam_frozen_clock", default=None)


class FrozenClock:
    """Fixed instant, optional fixed step per read. Thread-safe."""

    def __init__(self, frozen_at: datetime, step: timedelta | None = None):
        if frozen_at.tzinfo is None:
            frozen_at = frozen_at.replace(tzinfo=UTC)
        self._base = frozen_at
        self._step = step or timedelta(0)
        self._reads = 0
        self._lock = threading.Lock()

    def now(self) -> datetime:
        with self._lock:
            instant = self._base + self._step * self._reads
            self._reads += 1
            return instant

    def timestamp(self) -> float:
        return self.now().timestamp()

    @property
    def frozen_at(self) -> datetime:
        return self._base

    def isoformat(self) -> str:
        return self._base.isoformat()


def parse_instant(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@contextmanager
def deterministic_replay(frozen_at: str | datetime, seed: int | None = None,
                         step_seconds: float = 0.0):
    """Freeze time (via now()) and seed random for one replay scope.

    Restores the previous clock and RNG state on exit, even on error.
    """
    clock = FrozenClock(parse_instant(frozen_at),
                        step=timedelta(seconds=step_seconds))
    token = _current.set(clock)
    rng_state = random.getstate()
    if seed is not None:
        random.seed(seed)
    try:
        yield clock
    finally:
        _current.reset(token)
        random.setstate(rng_state)


def now() -> datetime:
    """Frozen instant inside deterministic_replay, else real now."""
    clock = _current.get()
    return clock.now() if clock is not None else datetime.now(UTC)


def is_frozen() -> bool:
    return _current.get() is not None


def deterministic_sampling(seed: int | None = None) -> dict:
    """Deterministic + effort preset shape (C28 sketchvlm row):
    temperature 0, top_p 1, seed when given. Effort stays a separate
    per-provider ladder (already deep in chat); this preset only
    pins sampling. Providers without seed support are named."""
    sampling: dict = {"temperature": 0.0, "top_p": 1.0}
    if seed is not None:
        sampling["seed"] = int(seed)
    return {
        "sampling": sampling,
        "seed_forwarded_to": ["ollama", "openai-compatible", "openrouter",
                              "mistral(random_seed)"],
        "seed_ignored_by": ["anthropic", "gemini"],
        "note": ("Deterministic sampling is best-effort: temperature 0 "
                 "plus a forwarded seed where the provider supports "
                 "it. Anthropic/Gemini expose no seed here, so exact "
                 "replay is not guaranteed on those providers."),
    }
