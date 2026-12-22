"""Phase 3 P3-45 tests: declarative setup presets (#16 winutil, ADAPT narrow).

Covers the preset catalogue (valid definitions, every referenced
tool/prompt/setting exists, guardrails), the four routes (list /
preview / apply / undo) via TestClient, and the exact-restore
contract: apply -> undo returns settings, feature overrides, prompts
and agents to exactly their pre-apply state. Non-vacuity: the undo
tests compare full pre/post state (not just "undo returned 200"),
the preview test asserts preview == apply, and the edited-row tests
assert undo keeps a user edit instead of silently wiping it.
"""

from __future__ import annotations

import asyncio
import copy
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------------------
# Catalogue (pure)
# ---------------------------------------------------------------------------


def test_catalogue_validates_clean():
    from backend.setup_presets import validate_presets

    assert validate_presets() == []


def test_three_presets_with_all_change_kinds():
    from backend.setup_presets import change_list, load_presets

    presets = load_presets()
    assert sorted(presets) == ["coder", "researcher", "writer"]
    for name, preset in presets.items():
        kinds = set(preset["changes"])
        assert kinds == {"settings", "features", "default_prompt", "agent_template"}, name
        assert preset["label"] and preset["description"]
        groups = {c["kind"] for c in change_list(preset)}
        assert {
            "features",
            "default_prompt",
            "agent_defaults",
            "settings",
            "agent_template",
        } <= groups, name


def test_preset_change_kinds_reference_existing_state():
    from backend.agent_templates import get_template
    from backend.feature_flags import KNOWN_FLAGS
    from backend.schema_migration import SETTINGS_TABLE
    from backend.setup_presets import load_presets

    for preset in load_presets().values():
        for key in preset["changes"]["settings"]:
            assert key in SETTINGS_TABLE, key
        for flag in preset["changes"]["features"]:
            assert flag in KNOWN_FLAGS, flag
        assert get_template(preset["changes"]["agent_template"]) is not None
        assert preset["changes"]["default_prompt"]["body"].strip()


def test_catalogue_validation_rejects_bad_presets():
    from backend.setup_presets import load_presets, validate_presets

    good = load_presets()
    bad = copy.deepcopy(good["researcher"])
    bad["changes"]["settings"]["no_such_setting"] = True
    assert validate_presets({**good, "researcher": bad})

    bad = copy.deepcopy(good["coder"])
    bad["changes"]["features"]["no_such_flag"] = True
    assert validate_presets({**good, "coder": bad})

    bad = copy.deepcopy(good["writer"])
    bad["changes"]["agent_template"] = "no-such-agent"
    assert validate_presets({**good, "writer": bad})

    bad = copy.deepcopy(good["researcher"])
    bad["changes"]["settings"]["routingRules"] = "[]"
    assert validate_presets({**good, "researcher": bad})

    bad = copy.deepcopy(good["coder"])
    bad["changes"]["default_prompt"]["body"] += " my api_key is hunter2"
    assert validate_presets({**good, "coder": bad})


def test_clear_override_restores_env_default(tmp_path, monkeypatch):
    from backend import feature_flags as ff

    monkeypatch.setattr(ff, "OVERRIDES_PATH", tmp_path / "feature_flags.json")
    ff.reset_for_testing()
    assert ff.is_enabled("voice") is True  # env default
    ff.set_override("voice", False)
    assert ff.is_enabled("voice") is False
    assert ff.get_overrides() == {"voice": False}
    ff.clear_override("voice")
    assert ff.get_overrides() == {}
    assert ff.is_enabled("voice") is True
    ff.reset_for_testing()


# ---------------------------------------------------------------------------
# API (TestClient)
# ---------------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch):
    from backend import feature_flags as ff
    from backend import setup_presets as sp
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()
    monkeypatch.setattr(sp, "STORE_PATH", tmp_path / "setup_presets.json")
    monkeypatch.setattr(ff, "OVERRIDES_PATH", tmp_path / "feature_flags.json")
    ff.reset_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth(client):
    creds = {"username": "p345_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _state(client, h):
    """Full observable state a preset can touch (settings, flags, prompts, agents)."""
    settings = client.get("/api/user/settings", headers=h).json()["settings"]
    features = client.get("/api/features", headers=h).json()
    prompts = client.get("/api/prompts", headers=h).json()["prompts"]
    agents = client.get("/api/agents", headers=h).json()
    if isinstance(agents, dict):
        agents = agents.get("agents", [])
    return {
        "settings": settings,
        "overrides": features.get("overrides", {}),
        "effective": features.get("features", {}),
        "prompts": prompts,
        "agents": agents,
    }


def test_list_presets(client):
    h = _auth(client)
    r = client.get("/api/presets", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["applied_preset"] is None
    assert [p["name"] for p in body["presets"]] == ["coder", "researcher", "writer"]
    for preset in body["presets"]:
        assert preset["change_list"], preset["name"]
        assert preset["changes"]["default_prompt"]["body"]


def test_unknown_preset_is_404(client):
    h = _auth(client)
    assert client.post("/api/presets/nope/preview", headers=h).status_code == 404
    assert client.post("/api/presets/nope/apply", headers=h).status_code == 404
    assert client.post("/api/presets/nope/undo", headers=h).status_code == 404


def test_preview_diff_matches_apply(client):
    h = _auth(client)
    preview = client.post("/api/presets/researcher/preview", headers=h).json()
    changed_keys = {(c["kind"], c["key"]) for c in preview["changes"] if c["changed"]}
    assert changed_keys, "fresh user: researcher must change something"
    # Preview is a real diff: every changed entry names a value that
    # differs from live state right now.
    for entry in preview["changes"]:
        if entry["changed"]:
            assert entry["previous"] != entry["next"]
        else:
            assert entry["previous"] == entry["next"]
    applied = client.post("/api/presets/researcher/apply", headers=h).json()
    applied_keys = {(c["kind"], c["key"]) for c in applied["changed"]}
    assert applied_keys == changed_keys
    # After apply, the same preview reports nothing left to change.
    preview2 = client.post("/api/presets/researcher/preview", headers=h).json()
    assert preview2["changed_count"] == 0


def test_apply_researcher_effects(client):
    h = _auth(client)
    r = client.post("/api/presets/researcher/apply", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["applied"] is True
    state = _state(client, h)
    assert state["settings"]["defaultMode"] == "research"
    assert state["settings"]["webSearchMaxResults"] == 10
    assert state["settings"]["outputStyle"] == "verbose"
    assert state["settings"]["agentMaxSteps"] == 10
    assert state["effective"]["web_search"] is True
    assert state["effective"]["multi_agent"] is True
    titles = [p["title"] for p in state["prompts"]]
    assert "Researcher — default prompt" in titles
    prompt = next(p for p in state["prompts"] if p["title"] == "Researcher — default prompt")
    assert "Cite every substantive claim" in prompt["body"]
    assert "setup-preset" in prompt["tags"]
    names = [a["name"] for a in state["agents"]]
    assert "Research Analyst" in names
    assert client.get("/api/presets", headers=h).json()["applied_preset"] == "researcher"


def test_apply_idempotent(client):
    h = _auth(client)
    first = client.post("/api/presets/coder/apply", headers=h).json()
    assert first["changed"]
    state_after_first = _state(client, h)
    second = client.post("/api/presets/coder/apply", headers=h).json()
    assert second["changed"] == []
    assert second["unchanged"]
    assert _state(client, h) == state_after_first
    assert client.get("/api/presets", headers=h).json()["applied_preset"] == "coder"


def test_apply_undo_restores_state_exactly(client):
    h = _auth(client)
    before = _state(client, h)
    assert before["prompts"] == [] and before["agents"] == []
    client.post("/api/presets/writer/apply", headers=h)
    mid = _state(client, h)
    assert mid != before
    assert mid["settings"]["noSlop"] is True
    assert mid["effective"]["voice"] is True
    undone = client.post("/api/presets/writer/undo", headers=h)
    assert undone.status_code == 200
    assert undone.json()["already_undone"] is False
    assert undone.json()["retained_modified"] == []
    after = _state(client, h)
    assert after == before, "undo must restore settings, overrides, prompts and agents exactly"
    assert client.get("/api/presets", headers=h).json()["applied_preset"] is None
    # Undo is idempotent: a second undo changes nothing.
    again = client.post("/api/presets/writer/undo", headers=h).json()
    assert again["already_undone"] is True
    assert again["restored"] == []
    assert _state(client, h) == before


def test_undo_conflict_when_other_preset_applied(client):
    h = _auth(client)
    client.post("/api/presets/researcher/apply", headers=h)
    r = client.post("/api/presets/coder/undo", headers=h)
    assert r.status_code == 409
    assert client.get("/api/presets", headers=h).json()["applied_preset"] == "researcher"


def test_apply_second_preset_then_undo_restores_first(client):
    h = _auth(client)
    client.post("/api/presets/researcher/apply", headers=h)
    after_researcher = _state(client, h)
    assert after_researcher["settings"]["defaultMode"] == "research"
    client.post("/api/presets/coder/apply", headers=h)
    assert _state(client, h)["settings"]["defaultMode"] == "think"
    client.post("/api/presets/coder/undo", headers=h)
    assert _state(client, h) == after_researcher


def test_undo_keeps_user_edited_prompt(client):
    h = _auth(client)
    client.post("/api/presets/researcher/apply", headers=h)
    prompt = next(
        p
        for p in client.get("/api/prompts", headers=h).json()["prompts"]
        if p["title"] == "Researcher — default prompt"
    )
    edited = "My own edited research prompt."
    r = client.put(
        f"/api/prompts/{prompt['id']}",
        headers=h,
        json={
            "title": prompt["title"],
            "body": edited,
            "category": "general",
            "tags": ["setup-preset"],
        },
    )
    assert r.status_code == 200
    undone = client.post("/api/presets/researcher/undo", headers=h).json()
    assert undone["retained_modified"], "a user-edited prompt must be reported, not wiped"
    assert undone["retained_modified"][0]["kind"] == "default_prompt"
    kept = client.get(f"/api/prompts/{prompt['id']}", headers=h).json()
    assert kept["body"] == edited
    # Everything else still restored.
    assert client.get("/api/agents", headers=h).json() == []
    assert (
        client.get("/api/user/settings", headers=h).json()["settings"].get("defaultMode")
        != "research"
    )


def test_undo_keeps_user_edited_agent(client):
    h = _auth(client)
    client.post("/api/presets/coder/apply", headers=h)
    agent = next(
        a for a in client.get("/api/agents", headers=h).json() if a["name"] == "Backend Engineer"
    )
    edited_prompt = "My own edited agent instructions."
    r = client.put(
        f"/api/agents/{agent['id']}",
        headers=h,
        json={
            "name": agent["name"],
            "description": agent["description"],
            "system_prompt": edited_prompt,
            "tool_names": agent["tool_names"],
            "max_steps": agent["max_steps"],
            "approval_policy": agent["approval_policy"],
        },
    )
    assert r.status_code == 200
    undone = client.post("/api/presets/coder/undo", headers=h).json()
    assert undone["retained_modified"], "a user-edited agent must be reported, not deleted"
    assert undone["retained_modified"][0]["kind"] == "agent_template"
    kept = client.get(f"/api/agents/{agent['id']}", headers=h).json()
    assert kept["system_prompt"] == edited_prompt


def test_apply_never_touches_provider_keys_or_foreign_state(client):
    h = _auth(client)
    for name in ("researcher", "coder", "writer"):
        client.post(f"/api/presets/{name}/apply", headers=h)
        client.post(f"/api/presets/{name}/undo", headers=h)
    # Only the preset's own settings keys were ever written: every
    # stored key is a known schema key.
    from backend.schema_migration import SETTINGS_TABLE

    stored = client.get("/api/user/settings", headers=h).json()["settings"]
    assert set(stored) <= set(SETTINGS_TABLE) | {"settingsVersion"}
    # No provider-key rows exist (the test DB starts empty; a preset
    # that touched provider keys would have to create one).
    from backend.database import get_engine
    from backend.models import ProviderKey
    from sqlalchemy import select

    async def _count_keys():
        engine = get_engine()
        async with engine.connect() as conn:
            result = await conn.execute(select(ProviderKey))
            return len(result.scalars().all())

    assert asyncio.run(_count_keys()) == 0
