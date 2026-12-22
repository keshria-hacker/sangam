"""In-flight concurrency limits (SG-0558, D-PERF-7).

Rate limiting (``ratelimit.py``) bounds requests *per minute*; it says
nothing about how many expensive operations may run *at the same time*.
This module bounds the in-flight set, so one account (or a burst of
tabs) cannot thrash the local providers, the disk-backed extractors,
or the SQLite writer by starting unbounded parallel work.

Limits (decided by delegation — a single-user desktop app whose UI
issues at most one generation per tab, against local runtimes that
degrade sharply past a handful of parallel generations):

- chat generations: 4 per user, 16 global.
- uploads (write + extract + RAG index + commit): 2 per user, 8 global.

Tool calls run *inside* a generation's provider stream, so they
inherit the generation slot — there is deliberately no separate tool
slot, because a tool call cannot outlive its generation.

Semantics: acquisition is non-blocking and fast. Excess work is
rejected immediately with HTTP 429 + ``Retry-After: 5`` — never queued
silently, so a caller never waits on an unbounded queue it cannot see.
Slots are released in a ``finally`` around the guarded work, so a
client disconnect or stream error cannot leak a slot. The limiter is
plain counters behind one lock (no asyncio primitives), so it is safe
to use from sync tests and from any event loop.
"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field

from fastapi import HTTPException

#: Per-user / global caps, by slot kind.
GENERATION_PER_USER: int = 4
GENERATION_GLOBAL: int = 16
UPLOAD_PER_USER: int = 2
UPLOAD_GLOBAL: int = 8

#: Seconds a rejected caller is asked to wait before retrying.
RETRY_AFTER_SECONDS: int = 5

_LIMITS: dict[str, tuple[int, int]] = {
    "generation": (GENERATION_PER_USER, GENERATION_GLOBAL),
    "upload": (UPLOAD_PER_USER, UPLOAD_GLOBAL),
}


@dataclass(frozen=True)
class Slot:
    """One held concurrency slot; returned by :meth:`try_acquire`."""

    kind: str
    user_id: str
    # FIX15-BACKEND: identity per acquisition. Slots were pure
    # (kind, user) values, so releasing one slot twice decremented
    # a second holder's count — the documented double-release
    # no-op only held when nobody else held a slot.
    slot_id: str = field(default_factory=lambda: uuid.uuid4().hex)


class ConcurrencyLimiter:
    """Non-blocking per-user + global in-flight caps for named slots."""

    def __init__(
        self,
        generation_per_user: int = GENERATION_PER_USER,
        generation_global: int = GENERATION_GLOBAL,
        upload_per_user: int = UPLOAD_PER_USER,
        upload_global: int = UPLOAD_GLOBAL,
    ) -> None:
        self._limits = {
            "generation": (generation_per_user, generation_global),
            "upload": (upload_per_user, upload_global),
        }
        self._lock = threading.Lock()
        self._global: dict[str, int] = {kind: 0 for kind in self._limits}
        self._per_user: dict[str, dict[str, int]] = {kind: {} for kind in self._limits}
        self._held: set[str] = set()

    def try_acquire(self, kind: str, user_id: str) -> Slot | None:
        """Take a slot if both caps allow; return ``None`` otherwise.

        Never blocks. Unknown kinds raise ``KeyError`` — a typo must
        fail loudly, not silently pass unguarded.
        """
        per_user_cap, global_cap = self._limits[kind]
        with self._lock:
            if self._global[kind] >= global_cap:
                return None
            user_count = self._per_user[kind].get(user_id, 0)
            if user_count >= per_user_cap:
                return None
            self._global[kind] += 1
            self._per_user[kind][user_id] = user_count + 1
            slot = Slot(kind=kind, user_id=user_id)
            self._held.add(slot.slot_id)
            return slot

    def release(self, slot: Slot | None) -> None:
        """Return a slot. ``None`` and double releases are no-ops, so
        ``finally: limiter.release(slot)`` is always safe."""
        if slot is None:
            return
        with self._lock:
            if slot.slot_id not in self._held:
                return  # double/foreign release: a true no-op
            self._held.discard(slot.slot_id)
            users = self._per_user[slot.kind]
            user_count = users.get(slot.user_id, 0)
            if user_count <= 0 or self._global[slot.kind] <= 0:
                return
            users[slot.user_id] = user_count - 1
            if users[slot.user_id] == 0:
                del users[slot.user_id]
            self._global[slot.kind] -= 1

    def counts(self, kind: str) -> dict[str, object]:
        """Current occupancy: ``{"global": n, "per_user": {user_id: n}}``."""
        with self._lock:
            return {"global": self._global[kind], "per_user": dict(self._per_user[kind])}

    def reset(self) -> None:
        """Drop all held slots. Tests only — never call in production."""
        with self._lock:
            for kind in self._limits:
                self._global[kind] = 0
                self._per_user[kind] = {}
            self._held = set()


#: Process-wide limiter used by the routes. Tests replace this attribute
#: (``monkeypatch.setattr(concurrency, "limiter", ConcurrencyLimiter(...))``)
#: to prove the 429 path with small caps.
limiter = ConcurrencyLimiter()


def try_acquire_generation(user_id: str) -> Slot | None:
    """Take a chat-generation slot for ``user_id``, or ``None``."""
    return limiter.try_acquire("generation", user_id)


def release(slot: Slot | None) -> None:
    """Return a slot (no-op for ``None`` / double release)."""
    limiter.release(slot)


def limit_exceeded_error(kind: str) -> HTTPException:
    """The 429 raised when a slot kind is exhausted."""
    per_user_cap, global_cap = _LIMITS[kind]
    return HTTPException(
        status_code=429,
        detail=(
            f"Too many concurrent {kind} requests "
            f"(limit {per_user_cap} per user / {global_cap} total); retry shortly"
        ),
        headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
    )


def acquire_or_raise(kind: str, user_id: str) -> Slot:
    """Take a slot or raise 429 with ``Retry-After``.

    ``kind`` is ``"generation"`` or ``"upload"``; anything else is a
    programmer error (``KeyError`` from the limiter).
    """
    slot = limiter.try_acquire(kind, user_id)
    if slot is None:
        raise limit_exceeded_error(kind)
    return slot
