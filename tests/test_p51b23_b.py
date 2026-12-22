"""P51 batch23 agent B: deeper customer journeys.

Probed agents (create/approval/diary/route/share/knowledge),
compare/arena voting and crew start/decompose end to end on a
fresh account. Defects fixed:

- Arena votes saved nonsense leaderboard rows: blank prompt,
  blank/repeated compared models, the same model winning and
  losing, and picks that were never compared all returned 201.
  Each is refused plainly now; a real vote still saves.
- Agent approval policy refused plain words ("ask me first")
  with the jargon list. Plain words map to the stored policy
  on create (update shares the same cleaner); junk refuses
  naming the choices in plain words. The PAT guard reads the
  same cleaner, so "never ask" cannot slip past it.
- A whitespace diary title stored an empty entry; the body
  kept its padding. Blank title is named; body is trimmed.
- Agent route / dry-run of a blank task returned empty
  suggestions as if it had been checked. Blank is named.
- Crew start/decompose whitespace task/repo slipped past
  min_length and surfaced as "Repo not found:    " / a
  no-model error. The blank is named at the door.

Deliberate conventions probed and left alone: duplicate agent
with a blank name becomes "<name> copy", share "Link" case
already stored canonical, tags already trimmed/de-duplicated,
compare duplicate/blank models already refused, crew list
junk status filter returns an empty list (no filter param
exists), chat create needs a real model (unknown named).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_customer_journey_agents_arena_crew(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base, _register_models, get_engine,
        reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b23b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    client = TestClient(create_app(), raise_server_exceptions=False)
    created = client.post("/api/auth/register", json={
        "username": "journey23b", "password": "StrongPass123!"})
    assert created.status_code in (200, 201), created.text
    login = client.post("/api/auth/login", json={
        "username": "journey23b", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    client.cookies.clear()

    # Approval policy: plain words stored canonical, junk plain.
    for word, stored in (("ask me first", "always_ask"),
                         ("Always-Ask", "always_ask"),
                         ("never ask", "automatic"),
                         ("read only", "read_only"),
                         ("normal", "default")):
        made = client.post("/api/agents", headers=headers, json={
            "name": f"Agent {word}", "system_prompt": "help",
            "approval_policy": word})
        assert made.status_code == 200, (word, made.text)
        assert made.json()["approval_policy"] == stored
    junk = client.post("/api/agents", headers=headers, json={
        "name": "Junk", "system_prompt": "help",
        "approval_policy": "banana"})
    assert junk.status_code == 422
    assert "always ask" in junk.text and "read only" in junk.text

    agent = client.post("/api/agents", headers=headers, json={
        "name": "Helper", "system_prompt": "help"})
    assert agent.status_code == 200, agent.text
    aid = agent.json()["id"]

    # Diary: blank title named, padded entry trimmed.
    blank = client.post(f"/api/agents/{aid}/diary", headers=headers,
                        json={"title": "  ", "body": "  "})
    assert blank.status_code == 422
    assert "title" in blank.text
    entry = client.post(f"/api/agents/{aid}/diary", headers=headers,
                        json={"title": "  Day 1 ",
                              "body": "  noted  "})
    assert entry.status_code == 201, entry.text
    assert entry.json()["title"] == "Day 1"
    assert entry.json()["body"] == "noted"

    # Route: blank task named on both shapes, real task answers.
    for path in ("/api/agents/route", "/api/agents/route/dry-run"):
        blank = client.post(path, headers=headers,
                            json={"task": "   "})
        assert blank.status_code == 422, (path, blank.text)
        assert "Describe the task" in blank.text
    routed = client.post("/api/agents/route", headers=headers,
                         json={"task": "help me plan"})
    assert routed.status_code == 200, routed.text
    assert "suggestions" in routed.json()

    # Arena: nonsense votes refused, a real vote saves once.
    base = {"prompt": "Explain tides", "winner_model": "m1",
            "loser_model": "m2", "models_compared": ["m1", "m2"]}
    for patch in ({"prompt": "  "},
                  {"models_compared": [" ", "  "]},
                  {"models_compared": ["m1", "m1"]},
                  {"winner_model": "m1", "loser_model": "m1"},
                  {"winner_model": "m9"},
                  {"loser_model": " "}):
        bad = client.post("/api/arena/vote", headers=headers,
                          json={**base, **patch})
        assert bad.status_code == 422, (patch, bad.text)
    vote = client.post("/api/arena/vote", headers=headers, json=base)
    assert vote.status_code == 201, vote.text
    board = client.get("/api/arena/leaderboard", headers=headers)
    assert board.status_code == 200, board.text
    assert board.json()["total_votes"] == 1

    # Crew: blank task/repo named at the door, before any
    # model or repo lookup.
    blank = client.post("/api/crew/decompose", headers=headers,
                        json={"task": "   "})
    assert blank.status_code == 422
    assert "Describe the crew task" in blank.text
    for payload, needle in (
            ({"task": "  ", "repo": "x"}, "Describe the crew task"),
            ({"task": "build", "repo": "  "}, "project folder")):
        bad = client.post("/api/crew/runs", headers=headers,
                          json=payload)
        assert bad.status_code == 422, bad.text
        assert needle in bad.text
