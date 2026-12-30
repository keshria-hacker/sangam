"""Per-request stage timing (SG-0560, D-PERF-10).

A tiny monotonic-clock recorder for the important execution stages of
one request: retrieval, context build, generation, tool execution,
persistence (backend) and rendering (frontend, via
``response_controller.js`` ``getRenderStats()``).

Design: no global state, no I/O. One ``StageTimer`` is created per chat
stream in ``api_routes/chat_stream_routes.py``; stages are recorded as
they finish and the finished dict is attached to
``generation_details.stage_timings_ms`` on the streamed
``generation_details`` event and summarised in one
``Stage timings | …`` log line. Stages that did not run on a turn are
absent from the dict rather than zero — a missing ``retrieval_ms``
means "no retrieval ran on this turn" (file-less turns never retrieve),
not "retrieval took 0 ms".

Timings are rounded to 0.1 ms. A negative or missing measurement is
never recorded: :meth:`record` clamps negatives to 0 and :meth:`stop`
on a never-started stage is a no-op returning ``None``.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator


class StageTimer:
    """Record named stage durations for a single request."""

    def __init__(self) -> None:
        self._started: dict[str, float] = {}
        self._ms: dict[str, float] = {}

    def start(self, name: str) -> None:
        """Start (or restart) the clock for ``name``."""
        self._started[name] = time.monotonic()

    def stop(self, name: str) -> float | None:
        """Stop the clock for ``name`` and record the elapsed ms.

        Returns the recorded value, or ``None`` if the stage was never
        started (nothing is recorded in that case).
        """
        started = self._started.pop(name, None)
        if started is None:
            return None
        value = round((time.monotonic() - started) * 1000, 1)
        self._ms[name] = max(0.0, value)
        return self._ms[name]

    def record(self, name: str, ms: float) -> float:
        """Record an externally measured duration (e.g. first-token time
        measured by the stream loop). Negatives clamp to 0."""
        value = max(0.0, round(float(ms), 1))
        self._ms[name] = value
        return value

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        """Time a ``with`` block as stage ``name``."""
        self.start(name)
        try:
            yield
        finally:
            self.stop(name)

    def as_dict(self) -> dict[str, float]:
        """Finished stage durations in ms, in recording order."""
        return dict(self._ms)

    def log_line(self) -> str:
        """One-line summary for the request log, e.g.
        ``context_build=12.3ms, generation_total=842.0ms``."""
        if not self._ms:
            return "no stages recorded"
        return ", ".join(f"{name}={value}ms" for name, value in self._ms.items())
