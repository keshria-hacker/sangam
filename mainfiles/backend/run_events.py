"""run_events.py — live run-event fan-out (Phase F P3-76, D-P3-76-4).

Idea-level adaptation of the REST→WebSocket fan-out pattern (#83,
MIT per README — pattern only, no code copied): Sangam's own live
run-event stream is pushed to the owner's browser over a WebSocket
so the Runs UI and approval strip update live instead of polling.
This is NOT a Gotify-compatible server and accepts no external
clients: subscribers are authenticated Sangam accounts, events are
owner-scoped, and publishing is in-process only.

Threading: publishers may run on any thread (RunRecord.transition is
called from sync and async code alike). Each subscriber queue is
bound to the event loop that created it; publish hops onto that loop
with call_soon_threadsafe. A slow/dead subscriber's queue is bounded
— overflow drops the oldest event for that subscriber only, never
blocks the publisher.
"""
from __future__ import annotations

import asyncio
import contextlib
import threading
from datetime import UTC, datetime
from typing import Any

MAX_QUEUE = 100


class _Subscriber:
    __slots__ = ("user_id", "queue", "loop")

    def __init__(self, user_id: str, queue: asyncio.Queue, loop) -> None:
        self.user_id = user_id
        self.queue = queue
        self.loop = loop


class RunEventHub:
    """Per-owner pub/sub for live run/approval events."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: list[_Subscriber] = []

    def subscribe(self, user_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=MAX_QUEUE)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        with self._lock:
            self._subscribers.append(_Subscriber(user_id, queue, loop))
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        with self._lock:
            self._subscribers = [s for s in self._subscribers if s.queue is not queue]

    def subscriber_count(self, user_id: str | None = None) -> int:
        with self._lock:
            if user_id is None:
                return len(self._subscribers)
            return sum(1 for s in self._subscribers if s.user_id == user_id)

    def publish(self, user_id: str, event: dict[str, Any]) -> int:
        """Fan one event out to the owner's subscribers. Returns the
        number of subscribers it was queued for. Never raises."""
        if not user_id:
            return 0
        payload = dict(event)
        payload.setdefault("at", datetime.now(UTC).isoformat())
        with self._lock:
            targets = [s for s in self._subscribers if s.user_id == user_id]
        delivered = 0
        for sub in targets:
            try:
                if sub.loop is not None and sub.loop.is_running():
                    sub.loop.call_soon_threadsafe(_offer, sub.queue, payload)
                else:
                    _offer(sub.queue, payload)
                delivered += 1
            except Exception:  # noqa: BLE001 — a dead subscriber never blocks publish
                continue
        return delivered


def _offer(queue: asyncio.Queue, payload: dict) -> None:
    try:
        queue.put_nowait(payload)
    except asyncio.QueueFull:
        with contextlib.suppress(asyncio.QueueEmpty):
            queue.get_nowait()  # drop oldest for this subscriber only
        with contextlib.suppress(asyncio.QueueFull):
            queue.put_nowait(payload)


#: Process-wide hub (single-process app, like _BLIND_RUNS / _PULLS).
hub = RunEventHub()


def publish_run_event(user_id: str, event_type: str, **fields: Any) -> int:
    return hub.publish(user_id, {"type": event_type, **fields})
