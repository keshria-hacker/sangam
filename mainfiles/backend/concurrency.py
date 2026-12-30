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
import time as _time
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


# --- SAFE-0 Batch 1: atomic per-chat turn claim ---------------------------
# Two concurrent sends in the SAME chat used to both run the model
# and tools; the history-revision check only fired at persistence,
# after the spend. One turn per (user, chat) may now hold the claim;
# a duplicate client turn id (double-tap / retry replay of the same
# send intent) is refused while in flight and for a short window
# after a completed turn. A failed turn releases fully, so the
# owner's retry with the same intent id is never blocked. Claims
# are process-local like the generation slots above: Sangam is a
# single-backend app (desktop/source/LAN all serve one process);
# a second backend process on the same database is the documented
# remainder, backstopped by the history-revision conflict check.

CHAT_TURN_CLAIM_TTL_SECONDS = 2 * 60 * 60
CHAT_TURN_COMPLETED_TTL_SECONDS = 10 * 60


@dataclass(frozen=True)
class ChatTurnClaim:
    user_id: str
    chat_key: str
    client_turn_id: str | None
    claim_id: str = field(default_factory=lambda: uuid.uuid4().hex)


class ChatTurnClaims:
    """Atomic one-turn-per-chat claim + duplicate-intent refusal."""

    def __init__(self, claim_ttl: float = CHAT_TURN_CLAIM_TTL_SECONDS,
                 completed_ttl: float = CHAT_TURN_COMPLETED_TTL_SECONDS):
        self._claim_ttl = claim_ttl
        self._completed_ttl = completed_ttl
        self._lock = threading.Lock()
        self._active: dict[tuple[str, str], tuple[ChatTurnClaim, float]] = {}
        self._completed: dict[tuple[str, str], float] = {}

    def _prune(self, now: float) -> None:
        self._active = {k: v for k, v in self._active.items()
                        if now - v[1] < self._claim_ttl}
        self._completed = {k: v for k, v in self._completed.items()
                           if now - v < self._completed_ttl}

    def try_claim(self, user_id: str, chat_id: str | None,
                  client_turn_id: str | None) -> ChatTurnClaim | None:
        """Claim the turn, or None when refused (duplicate/concurrent).

        ``chat_id=None`` (new chat) claims only the client intent,
        so two genuinely new chats are never blocked by each other.
        No chat and no intent id: nothing to claim against, allowed
        (legacy callers keep working; the generation cap still holds).
        """
        chat_key = chat_id or (f"new:{client_turn_id}"
                               if client_turn_id else None)
        if chat_key is None:
            return ChatTurnClaim(user_id, "", client_turn_id)
        now = _time.monotonic()
        with self._lock:
            self._prune(now)
            if (user_id, chat_key) in self._active:
                return None
            # Same send intent already in flight under another
            # (newly created) chat id is still a duplicate.
            if client_turn_id and any(
                    claim.client_turn_id == client_turn_id
                    for (uid, _), (claim, _) in self._active.items()
                    if uid == user_id):
                return None
            if client_turn_id and (user_id, client_turn_id) \
                    in self._completed:
                return None
            claim = ChatTurnClaim(user_id, chat_key, client_turn_id)
            self._active[(user_id, chat_key)] = (claim, now)
            return claim

    def release(self, claim: ChatTurnClaim | None, *,
                completed: bool = False) -> None:
        """Release a claim; ``completed`` remembers the intent id so
        an immediate replay of the same send is refused, while a
        failed turn (completed=False) frees the retry completely."""
        if claim is None or not claim.chat_key:
            return
        with self._lock:
            current = self._active.get((claim.user_id, claim.chat_key))
            if current is None or current[0].claim_id != claim.claim_id:
                return  # double/foreign release: no-op
            del self._active[(claim.user_id, claim.chat_key)]
            if completed and claim.client_turn_id:
                self._completed[(claim.user_id,
                                 claim.client_turn_id)] = _time.monotonic()

    def reset(self) -> None:
        """Drop all claims. Tests only."""
        with self._lock:
            self._active.clear()
            self._completed.clear()


chat_turn_claims = ChatTurnClaims()


def try_claim_chat_turn(user_id: str, chat_id: str | None,
                        client_turn_id: str | None) -> ChatTurnClaim | None:
    return chat_turn_claims.try_claim(user_id, chat_id, client_turn_id)


def release_chat_turn(claim: ChatTurnClaim | None, *,
                      completed: bool = False) -> None:
    chat_turn_claims.release(claim, completed=completed)


def chat_turn_busy_error() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail=("Sangam is already answering in this chat, so this "
                "message was not sent twice. Your words are kept "
                "in the message box — wait for the reply, then "
                "send again if you still want to."))
