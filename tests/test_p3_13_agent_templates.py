"""Phase 3 P3-13 tests: agent persona templates + team rosters.

Covers the static catalogue (schema completeness, division counts,
system-prompt composition), the team templates (members resolve), the
roster validation / classification / preview-token round-trip, and the
9 new API routes via TestClient (instantiate idempotency, export,
two-step import, import-without-dry-run failure, unknown-slug failure).

Non-vacuity: the import tests assert the failure modes, not just the
happy path — an import that skipped the dry-run check or accepted an
unknown slug fails here.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --------------------------------------------------------------------------
# Catalogue (pure)
# --------------------------------------------------------------------------


def test_catalogue_validates_clean():
    from backend.agent_templates import validate_catalogue

    assert validate_catalogue() == []


def test_catalogue_counts_and_divisions():
    from backend.agent_templates import AGENT_TEMPLATES, DIVISIONS, list_templates

    assert len(AGENT_TEMPLATES) == 20
    for division in DIVISIONS:
        assert len(list_templates(division)) == 5
    assert len(list_templates("nope")) == 0
    slugs = {t.slug for t in AGENT_TEMPLATES}
    assert slugs == {t.slug for t in list_templates()}


def test_every_template_has_full_persona_shape():
    from backend.agent_templates import AGENT_TEMPLATES, build_system_prompt

    for template in AGENT_TEMPLATES:
        assert template.identity and template.personality
        assert template.mission and template.tagline
        assert len(template.workflows) >= 3
        assert len(template.deliverables) >= 3
        assert len(template.success_metrics) >= 3
        assert template.communication_style
        # The composed prompt carries the persona: a bypass that
        # returned a canned prompt would fail these.
        prompt = build_system_prompt(template)
        assert template.identity in prompt
        assert template.mission in prompt
        assert template.workflows[0] in prompt
        assert template.deliverables[0] in prompt
        assert template.name in prompt


def test_team_templates_resolve_to_catalogue():
    from backend.agent_templates import (
        TEAM_TEMPLATES,
        get_team_template,
        get_template,
        team_template_to_dict,
    )

    assert len(TEAM_TEMPLATES) == 6
    assert {t.slug for t in TEAM_TEMPLATES} == {
        "startup-mvp",
        "marketing-campaign",
        "enterprise-feature",
        "product-discovery",
        # P3-14: PoC-validated security review role graph.
        "security-review",
        # P3-67: multi-agent pentest orchestration hunt campaign.
        "hunt-campaign",
    }
    for team in TEAM_TEMPLATES:
        assert len(team.members) >= 4
        assert team.coordinator_prompt
        d = team_template_to_dict(team)
        assert [m["slug"] for m in d["members"]] == list(team.members)
        for slug in team.members:
            assert get_template(slug) is not None
    assert get_team_template("nope") is None


# --------------------------------------------------------------------------
# Roster validation / classification / token (pure)
# --------------------------------------------------------------------------


def _roster(**overrides):
    roster = {
        "format": "sangam-team-roster",
        "version": 1,
        "name": "Test team",
        "agents": [
            {"slug": "backend-engineer", "name": "Backend Engineer"},
            {"slug": None, "name": "Backend Engineer"},
        ],
    }
    roster.update(overrides)
    return roster


def test_roster_validation_rejects_bad_shapes():
    from backend.agent_templates import validate_roster

    assert validate_roster("nope")[0] is None
    assert validate_roster({**_roster(), "format": "other"})[0] is None
    assert validate_roster({**_roster(), "version": 2})[0] is None
    assert validate_roster({**_roster(), "name": "  "})[0] is None
    assert validate_roster({**_roster(), "agents": []})[0] is None
    roster, errors = validate_roster(_roster())
    assert roster is not None and errors == []
    assert roster["agents"][1]["slug"] is None


def test_roster_classification():
    from backend.agent_templates import classify_roster, validate_roster

    roster, _ = validate_roster(
        {
            "format": "sangam-team-roster",
            "version": 1,
            "name": "T",
            "agents": [
                {"slug": "backend-engineer", "name": "Backend Engineer"},
                {"slug": "no-such-slug", "name": "Ghost"},
                {"slug": None, "name": "Somebody Else"},
                {"slug": None, "name": "Backend Engineer"},
            ],
        }
    )
    result = classify_roster(roster, {"Backend Engineer"})
    assert result["would_create"] == []
    assert result["already_exists"] == [
        {"slug": "backend-engineer", "name": "Backend Engineer"},
        {"slug": None, "name": "Backend Engineer"},
    ]
    assert [u["name"] for u in result["unknown"]] == ["Ghost", "Somebody Else"]
    result = classify_roster(roster, set())
    assert result["would_create"] == [{"slug": "backend-engineer", "name": "Backend Engineer"}]
    assert result["already_exists"] == []
    # The name-only "Backend Engineer" entry is unknown here: no slug to
    # resolve it by, and no agent with that name exists yet.
    assert [u["name"] for u in result["unknown"]] == ["Ghost", "Somebody Else", "Backend Engineer"]


def test_preview_token_round_trip_and_binding():
    from backend.agent_templates import preview_token

    roster = _roster()
    token = preview_token(roster, "user-1")
    assert preview_token(roster, "user-1") == token
    # A different roster or a different user must not validate.
    assert preview_token({**roster, "name": "Other"}, "user-1") != token
    assert preview_token(roster, "user-2") != token


# --------------------------------------------------------------------------
# API (TestClient)
# --------------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/p313.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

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
    creds = {"username": "p313_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_list_templates_and_division_filter(client):
    h = _auth(client)
    r = client.get("/api/agent-templates", headers=h)
    assert r.status_code == 200
    assert len(r.json()) == 20
    first = r.json()[0]
    assert {
        "slug",
        "name",
        "division",
        "identity",
        "personality",
        "mission",
        "workflows",
        "deliverables",
        "success_metrics",
        "communication_style",
        "system_prompt",
        "suggested_tools",
        "suggested_max_steps",
        "suggested_approval_policy",
    } <= set(first)
    r = client.get("/api/agent-templates?division=security", headers=h)
    assert r.status_code == 200
    assert len(r.json()) == 5
    assert all(t["division"] == "security" for t in r.json())
    assert client.get("/api/agent-templates?division=nope", headers=h).status_code == 422
    assert client.get("/api/agent-templates/nope", headers=h).status_code == 404
    r = client.get("/api/agent-templates/security-reviewer", headers=h)
    assert r.status_code == 200
    assert r.json()["slug"] == "security-reviewer"
    assert r.json()["mission"] in r.json()["system_prompt"]


def test_instantiate_template_creates_agent_and_is_idempotent(client):
    h = _auth(client)
    r = client.post("/api/agent-templates/test-engineer/instantiate", headers=h)
    assert r.status_code == 200
    assert r.json()["created"] is True
    agent = r.json()["agent"]
    assert agent["name"] == "Test Engineer"
    assert agent["description"]
    assert "Test Engineer" in (agent["system_prompt"] or "")
    assert agent["tool_names"]
    # Second call: same agent, not a duplicate.
    r2 = client.post("/api/agent-templates/test-engineer/instantiate", headers=h)
    assert r2.status_code == 200
    assert r2.json()["created"] is False
    assert r2.json()["agent"]["id"] == agent["id"]
    agents = client.get("/api/agents", headers=h).json()
    assert [a["name"] for a in agents].count("Test Engineer") == 1
    assert client.post("/api/agent-templates/nope/instantiate", headers=h).status_code == 404


def test_team_templates_list_and_instantiate(client):
    h = _auth(client)
    r = client.get("/api/team-templates", headers=h)
    assert r.status_code == 200
    assert len(r.json()) == 6  # P3-14 adds the security-review team; P3-67 the hunt-campaign team.
    assert client.get("/api/team-templates/nope", headers=h).status_code == 404
    r = client.get("/api/team-templates/startup-mvp", headers=h)
    assert r.status_code == 200
    assert len(r.json()["members"]) == 5
    r = client.post("/api/team-templates/startup-mvp/instantiate", headers=h)
    assert r.status_code == 200
    assert len(r.json()["created"]) == 5
    assert r.json()["already_existed"] == []
    # Re-instantiate: nothing new is created.
    r = client.post("/api/team-templates/startup-mvp/instantiate", headers=h)
    assert r.status_code == 200
    assert r.json()["created"] == []
    assert len(r.json()["already_existed"]) == 5
    assert client.post("/api/team-templates/nope/instantiate", headers=h).status_code == 404


def test_export_import_round_trip(client):
    h = _auth(client)
    client.post("/api/agent-templates/backend-engineer/instantiate", headers=h)
    client.post("/api/agent-templates/frontend-engineer/instantiate", headers=h)
    r = client.post("/api/teams/export", json={"agent_ids": []}, headers=h)
    assert r.status_code == 200
    roster = r.json()
    assert roster["format"] == "sangam-team-roster" and roster["version"] == 1
    assert {a["slug"] for a in roster["agents"]} == {"backend-engineer", "frontend-engineer"}
    # Both already exist: dry-run says so, import creates nothing.
    r = client.post("/api/teams/import/dry-run", json={"roster": roster}, headers=h)
    assert r.status_code == 200
    assert r.json()["would_create"] == []
    assert len(r.json()["already_exists"]) == 2
    assert r.json()["unknown"] == []
    token = r.json()["preview_token"]
    r = client.post("/api/teams/import", json={"roster": roster, "preview_token": token}, headers=h)
    assert r.status_code == 200
    assert r.json()["created"] == []
    assert len(r.json()["already_existed"]) == 2


def test_import_without_dry_run_fails(client):
    """Non-vacuity: the two-step flow is enforced server-side — an
    import with no token, or a token for a different roster, is 422,
    so a client that skips the preview cannot write anything."""
    h = _auth(client)
    roster = {
        "format": "sangam-team-roster",
        "version": 1,
        "name": "T",
        "agents": [{"slug": "backend-engineer", "name": "Backend Engineer"}],
    }
    assert client.post("/api/teams/import", json={"roster": roster}, headers=h).status_code == 422
    assert (
        client.post(
            "/api/teams/import", json={"roster": roster, "preview_token": "bogus"}, headers=h
        ).status_code
        == 422
    )
    # A token minted for a different roster does not validate either.
    other = {**roster, "name": "Other"}
    token = client.post("/api/teams/import/dry-run", json={"roster": other}, headers=h).json()[
        "preview_token"
    ]
    assert (
        client.post(
            "/api/teams/import", json={"roster": roster, "preview_token": token}, headers=h
        ).status_code
        == 422
    )
    # Nothing was created by any of the failed imports.
    assert client.get("/api/agents", headers=h).json() == []


def test_import_creates_would_create_and_refuses_unknown(client):
    h = _auth(client)
    roster = {
        "format": "sangam-team-roster",
        "version": 1,
        "name": "Fresh",
        "agents": [
            {"slug": "data-analyst", "name": "Data Analyst"},
            {"slug": "no-such-slug", "name": "Ghost"},
        ],
    }
    preview = client.post("/api/teams/import/dry-run", json={"roster": roster}, headers=h).json()
    assert preview["would_create"] == [{"slug": "data-analyst", "name": "Data Analyst"}]
    assert [u["name"] for u in preview["unknown"]] == ["Ghost"]
    # Import refuses while unknowns remain — even with a valid token.
    r = client.post(
        "/api/teams/import",
        json={"roster": roster, "preview_token": preview["preview_token"]},
        headers=h,
    )
    assert r.status_code == 422
    assert client.get("/api/agents", headers=h).json() == []
    # Drop the unknown entry: dry-run again, import succeeds.
    roster["agents"] = roster["agents"][:1]
    preview = client.post("/api/teams/import/dry-run", json={"roster": roster}, headers=h).json()
    assert preview["unknown"] == []
    r = client.post(
        "/api/teams/import",
        json={"roster": roster, "preview_token": preview["preview_token"]},
        headers=h,
    )
    assert r.status_code == 200
    assert [a["name"] for a in r.json()["created"]] == ["Data Analyst"]
    agents = client.get("/api/agents", headers=h).json()
    assert len(agents) == 1
    # FIX36-D: the light list omits system_prompt; detail returns it.
    assert "system_prompt" not in agents[0]
    detail = client.get(f"/api/agents/{agents[0]['id']}", headers=h).json()
    assert detail["system_prompt"] and "Data Analyst" in detail["system_prompt"]


def test_export_rejects_unknown_agent_ids(client):
    h = _auth(client)
    r = client.post("/api/teams/export", json={"agent_ids": ["does-not-exist"]}, headers=h)
    assert r.status_code == 404
    r = client.post("/api/teams/export", json={"agent_ids": []}, headers=h)
    assert r.status_code == 200
    assert r.json()["agents"] == []
