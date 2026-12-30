"""P8-AGENT-2: specialist roster, council lenses/dry-route, workspace
shape/share, ask_user/timers/diary, skill graph, per-model bindings,
registry freshness, keyboard breadth, two-axis review."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/a.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, name="p8agent2_user"):
    creds = {"username": name, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_pure_helpers():
    from backend.agent_depth2 import (
        clean_avatar,
        clean_timer_seconds,
        diary_context,
        freshness_report,
        parse_axis_verdict,
        skill_graph,
        two_axis_review,
    )

    shape = clean_avatar("Ada Lovelace", "", "teal", "grid", "en-US-AriaNeural")
    assert shape == {"avatar_initials": "AL", "avatar_color": "teal",
                     "background": "grid", "voice_id": "en-US-AriaNeural"}
    bad = clean_avatar("X", "!!", "neon", "sparkles", "bad voice!")
    assert bad["avatar_color"] == "slate" and bad["background"] == "plain"
    assert bad["voice_id"] is None
    assert clean_timer_seconds(30) == 30
    assert clean_timer_seconds(0) is None
    assert clean_timer_seconds(9999) is None
    assert clean_timer_seconds("soon") is None

    block = diary_context([{"kind": "decision", "title": "Use SQLite",
                            "body": "Single person, local first.",
                            "created_at": None}])
    assert "Use SQLite" in block and "diary" in block
    assert diary_context([]) == ""

    graph = skill_graph(
        skills=[{"id": "a", "name": "A", "dependencies": ["b"]},
                {"id": "b", "name": "B", "dependencies": []}],
        agents=[{"id": "1", "name": "Helper", "skill_names": ["a", "ghost"]}],
        model_bindings=[{"model_id": "m1", "skill_names": ["b"]}],
        packs=[{"name": "pack1", "skills": ["a"], "enabled": True}])
    assert graph["missing_skills"] == ["ghost"]
    assert graph["counts"] == {"skill": 3, "pack": 1, "agent": 1, "model": 1}
    assert {e["kind"] for e in graph["edges"]} == {
        "depends_on", "contains", "binds"}

    report = freshness_report(
        packs=[{"name": "p", "version": "2.0.0", "pinned_version": "1.0.0",
                "enabled": True, "skills": ["a"]}],
        skill_count=3, bound_skill_ids=["a", "ghost"],
        installed_skill_ids={"a", "b", "c"})
    assert report["packs_with_updates"] == ["p"]
    assert report["bound_missing_skills"] == ["ghost"]
    assert report["fresh"] is False

    assert parse_axis_verdict("...\nVERDICT: pass-with-fixes") == "pass-with-fixes"
    assert parse_axis_verdict("looks fine") is None

    calls = []

    async def fake_completer(messages):
        calls.append(messages)
        if "coding standards" in messages[0]["content"]:
            return "Naming is inconsistent.\nVERDICT: pass-with-fixes"
        return "Misses the empty-input case.\nVERDICT: rework"

    result = asyncio.run(two_axis_review(
        fake_completer, diff="+x", spec="Handle empty input."))
    assert len(calls) == 2
    assert result["standards"]["verdict"] == "pass-with-fixes"
    assert result["spec"]["verdict"] == "rework"


def test_catalogues_and_council():
    from backend.agent_templates import (
        AGENT_TEMPLATES,
        SPECIALIST_TEMPLATES,
        get_template,
        list_templates,
        validate_catalogue,
    )
    from backend.council_mode import dry_route_preview, select_panel
    from backend.teams.definitions import (
        COUNCIL_LENSES,
        LENS_LIBRARY,
        get_council_lenses,
    )

    assert len(AGENT_TEMPLATES) == 20  # starter pin untouched
    assert len(SPECIALIST_TEMPLATES) == 12
    assert len(list_templates("specialist")) == 12
    assert get_template("finance-analyst") is not None
    assert get_template("legal-researcher").division == "specialist"
    assert validate_catalogue() == []

    assert len(COUNCIL_LENSES) == 3  # classic panel unchanged
    assert len(LENS_LIBRARY) == 12
    assert all(lens.blind_spot and lens.contract for lens in LENS_LIBRARY)
    panel, name = select_panel(get_council_lenses(), profile="wide")
    assert name == "wide" and len(panel) == 5
    preview = dry_route_preview(
        "Should we ship the risky migration?", panel, profile="wide",
        models=["model-a", "model-b"])
    assert preview["dry_run"] is True
    assert preview["estimated_model_calls"] == 15
    seats = {s["id"]: s["model"] for s in preview["panel"]}
    # Polarity pair skeptic/builder separated across models.
    assert seats["skeptic"] != seats["builder"]
    assert preview["domain_seat"] == "skeptic"
    assert all(s["blind_spot"] and s["contract"] for s in preview["panel"])


def test_shortcut_breadth():
    from backend.schema_migration import validate_custom_shortcuts

    js = (_ROOT / "mainfiles/frontend/js/shared/shortcuts.js").read_text(encoding="utf-8")
    assert js.count("defaultBinding:") == 35
    assert validate_custom_shortcuts(json.dumps({"tab-1": "alt+1"}))
    assert validate_custom_shortcuts(json.dumps({"open-agents": "alt+a"}))
    assert not validate_custom_shortcuts(json.dumps({"nope": "alt+a"}))


def test_agent_depth2_api(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/agents", json={
        "name": "Ada Helper", "description": "Helps with APIs",
        "system_prompt": "SECRET PROMPT", "tool_names": ["ask_user", "web_search"],
        "skill_names": ["api-design"], "tags": ["api"],
        "suggested_prompts": ["Review my API"],
        "avatar_color": "teal", "background": "grid",
        "voice_id": "en-US-AriaNeural"}, headers=h)
    assert r.status_code == 200, r.text
    agent = r.json()
    assert agent["avatar_initials"] == "AH"
    assert agent["avatar_color"] == "teal" and agent["background"] == "grid"
    assert agent["share_visibility"] == "private"
    assert "share_token" not in agent
    aid = agent["id"]

    # Specialist catalogue via API + instantiate.
    specs = client.get("/api/agent-templates?division=specialist",
                       headers=h).json()
    assert len(specs) == 12
    made = client.post("/api/agent-templates/finance-analyst/instantiate",
                       headers=h)
    assert made.status_code == 200 and made.json()["created"] is True

    # Share shape: off by default, card excludes prompt/tools/skills.
    share = client.post(f"/api/agents/{aid}/share",
                        json={"visibility": "link"}, headers=h).json()
    assert share["share_path"].startswith("/api/agents/shared#")  # SB-08
    card = client.post("/api/agents/shared",
                       content=share["share_path"].split("#")[1])
    assert card.status_code == 200, card.text
    body = card.json()
    assert body["name"] == "Ada Helper" and body["shared"] is True
    assert "system_prompt" not in body and "tool_names" not in body
    assert "skill_names" not in body
    assert "SECRET PROMPT" not in card.text
    # Revoke kills the link at once.
    client.post(f"/api/agents/{aid}/share",
                json={"visibility": "private"}, headers=h)
    assert client.post("/api/agents/shared",
                       content=share["share_path"].split("#")[1]).status_code == 404

    # Diary CRUD + ownership.
    entry = client.post(f"/api/agents/{aid}/diary", json={
        "title": "Decided on SQLite", "body": "Local first.",
        "kind": "decision"}, headers=h)
    assert entry.status_code == 201
    entries = client.get(f"/api/agents/{aid}/diary", headers=h).json()
    assert [e["title"] for e in entries["entries"]] == ["Decided on SQLite"]
    # Ownership is via _get_owned (single-user registration); an
    # unknown agent's diary is a 404, never an empty leak.
    assert client.get("/api/agents/nope123456/diary",
                      headers=h).status_code == 404
    assert client.delete(
        f"/api/agents/{aid}/diary/{entry.json()['id']}",
        headers=h).status_code == 200

    # Per-model skill binding + graph + freshness + dry-route.
    put = client.put("/api/agents/model-skills", json={
        "model_id": "test-model", "skill_names": ["debugging", "ghost-skill"]},
        headers=h)
    assert put.json()["skill_names"] == ["debugging", "ghost-skill"]
    listed = client.get("/api/agents/model-skills", headers=h).json()
    assert listed["bindings"][0]["model_id"] == "test-model"
    graph = client.get("/api/agents/skill-graph", headers=h).json()
    assert "ghost-skill" in graph["missing_skills"]
    assert graph["counts"]["model"] == 1 and graph["counts"]["agent"] >= 2
    fresh = client.get("/api/agents/registry-freshness", headers=h).json()
    assert fresh["skills_loaded"] > 0
    assert "ghost-skill" in fresh["bound_missing_skills"]
    assert "local only" in fresh["scope"]
    dry = client.post("/api/agents/route/dry-run",
                      json={"task": "review my api"}, headers=h).json()
    assert dry["dry_run"] is True and dry["would_run"]["agent_id"] == aid
    assert "ask_user" in dry["would_run"]["tools"]
    assert client.delete("/api/agents/model-skills/test-model",
                         headers=h).status_code == 200

    # Council lenses + dry-route endpoints.
    lenses = client.get("/api/teams/council/lenses", headers=h).json()
    assert len(lenses["lenses"]) == 12
    assert all(lens["blind_spot"] and lens["contract"] for lens in lenses["lenses"])
    route = client.post("/api/teams/council/dry-route", json={
        "question": "Ship the risky change?", "profile": "wide",
        "models": ["m-a", "m-b"]}, headers=h).json()
    assert route["dry_run"] is True and len(route["panel"]) == 5
    seats = {s["id"]: s["model"] for s in route["panel"]}
    assert seats["skeptic"] != seats["builder"]


def test_ask_user_timer_diary_loop():
    """The loop intercepts ask_user/wait_timer/diary_write: a fake
    provider calls each, the user answers via the gate."""
    from backend import code_agent
    from backend.code_agent import resolve_approval, run_agent

    diary = []

    async def diary_writer(title, body):
        diary.append((title, body))
        return {"ok": True, "diary_entry_id": "d1"}

    from types import SimpleNamespace

    def _resp(content, calls):
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=content, tool_calls=[
                SimpleNamespace(id=c["id"], function=SimpleNamespace(
                    name=c["function"]["name"],
                    arguments=c["function"]["arguments"]))
                for c in calls]),
            finish_reason="tool_calls" if calls else "stop")])

    class FakeAdapter:
        def __init__(self):
            self.turn = 0

        async def complete_with_tools(self, model_id, messages, tools):  # noqa: ARG002 — fake must keep the real provider signature
            self.turn += 1
            if self.turn == 1:
                calls = [
                    {"id": "c1", "function": {"name": "ask_user", "arguments":
                     json.dumps({"question": "Which colour?",
                                 "options": ["red", "blue"]})}},
                    {"id": "c2", "function": {"name": "wait_timer",
                                              "arguments": '{"seconds": 1}'}},
                    {"id": "c3", "function": {"name": "diary_write",
                     "arguments": '{"title": "Colour chosen", "body": "blue"}'}},
                ]
                return _resp("", calls)
            # The tool results must carry the user's answer.
            tool_text = " ".join(m.get("content", "") for m in messages
                                 if m.get("role") == "tool")
            assert "blue" in tool_text
            return _resp("Done: blue.", [])

    async def drive():
        steps = []
        agen = run_agent(
            "Pick a colour", "fake-model", db=None, user_id="user-1",
            tool_names=["ask_user", "wait_timer", "diary_write"],
            provider_adapter=FakeAdapter(), diary_writer=diary_writer,
            max_tools_per_turn=0)
        async for step in agen:
            steps.append(step)
            if step.kind == "approval_needed" and step.tool_name == "ask_user":
                assert step.tool_args["options"] == ["red", "blue"]
                assert resolve_approval(
                    step.approval_id, True, owner_id="user-1",
                    edited_instruction="blue")
            elif step.kind == "approval_needed" and step.tool_name == "diary_write":
                # P17-AUTO-AGENT: diary_write is ask-tier and now
                # actually gates; approve it like any other write.
                assert resolve_approval(
                    step.approval_id, True, owner_id="user-1")
        return steps

    steps = asyncio.run(drive())
    kinds = [s.kind for s in steps]
    assert "approval_needed" in kinds and "answer" in kinds
    assert diary == [("Colour chosen", "blue")]
    assert code_agent._approval_gates == {}
