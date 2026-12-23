"""Tests for Phase 6.4a: Teams SSE streaming."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest


def test_streaming_module_exists():
    """Streaming module can be imported."""
    from backend.teams.streaming import format_sse, stream_team_run
    assert callable(stream_team_run)
    assert callable(format_sse)


def test_sse_format():
    """Events are formatted as valid SSE."""
    from backend.teams.streaming import format_sse
    event = {"type": "specialist_start", "agent_id": "researcher"}
    sse = format_sse(event)
    assert sse.startswith("data: ")
    assert sse.endswith("\n\n")
    import json
    parsed = json.loads(sse[6:-2])
    assert parsed["type"] == "specialist_start"


def test_teams_stream_endpoint_registered():
    """SSE streaming endpoint is registered."""
    from backend.main import app
    from fastapi.testclient import TestClient
    paths = TestClient(app).get("/openapi.json").json()["paths"].keys()
    assert "/api/teams/run/stream" in paths
    assert "/api/teams/retry-agent" in paths


@pytest.mark.asyncio
async def test_stream_team_run_disabled():
    """Streaming returns error when teams are disabled."""
    from unittest.mock import patch

    from backend.teams.streaming import stream_team_run

    with patch('backend.teams.streaming.is_enabled', return_value=False):
        events = []
        async for event in stream_team_run("test", "task", "model", None):
            events.append(event)
        assert len(events) == 1
        assert events[0]["type"] == "error"
        # Plain-message law: user-facing refusal, no jargon.
        assert events[0]["error"] == "Team runs are not turned on here."


@pytest.mark.asyncio
async def test_only_run_owner_can_stop_specialist_and_closing_stream_cleans_up(monkeypatch):
    import asyncio
    from contextlib import aclosing
    from types import SimpleNamespace

    from backend.api_routes import teams_routes
    from backend.teams import streaming

    finished = set()

    async def specialist(spec, task, model_id, db, user_id=None):
        try:
            yield {"type": "specialist_start", "agent_id": spec.id}
            await asyncio.Future()
        except asyncio.CancelledError:
            yield {"type": "specialist_stopped", "agent_id": spec.id}
            raise
        finally:
            finished.add(spec.id)

    monkeypatch.setattr(streaming, "is_enabled", lambda _feature: True)
    monkeypatch.setattr(teams_routes, "is_enabled", lambda _feature: True)
    monkeypatch.setattr(streaming, "_stream_specialist", specialist)
    monkeypatch.setattr(streaming, "_LIVE_TASKS", {})
    stream = streaming.stream_team_run("research", "Review two sources", "fixture", None,
                                       run_id="fixture", user_id="owner")
    async with aclosing(stream) as events:
        assert (await anext(events))["type"] == "team_start"
        started = [await asyncio.wait_for(anext(events), timeout=3) for _ in range(2)]
        agent_ids = {event["agent_id"] for event in started}
        assert agent_ids == {"researcher", "fact-checker"}
        payload = teams_routes.TeamStopIn(run_id="fixture", agent_id="researcher")
        assert not (await teams_routes.stop_agent_endpoint(payload, SimpleNamespace(id="other")))["stopped"]
        assert finished == set()
        assert (await teams_routes.stop_agent_endpoint(payload, SimpleNamespace(id="owner")))["stopped"]
        assert await asyncio.wait_for(anext(events), timeout=3) == {
            "type": "specialist_stopped", "agent_id": "researcher",
        }
        assert finished == {"researcher"}
    assert finished == agent_ids
    assert streaming._LIVE_TASKS == {}
