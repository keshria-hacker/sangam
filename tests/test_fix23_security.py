"""FIX23-SEC (fix-and-perfect round 23): regression pins.

Defects found by the sweep and fixed here:
1. PAT authority through still-open doors: an admin-lite PAT
   could bind any connected MCP tool to an artifact it made (the
   binding is the consent record) and call it with arbitrary
   arguments, delegate a background run to a saved agent, steer
   a detached background turn, retry a team specialist, and
   grant another account access to a project. Route-level: a
   background turn with tools on and an engineering advance
   into the subagent stage are session-only too. Cancels,
   ordinary detached chat turns and non-subagent pipeline
   stages stay admin-lite.
2. Knowledge search empty state interpolated the typed query
   into innerHTML unescaped (the other three searches use
   textContent) — markup in the query ran in the page.
3. Secret scrub: space-spelled key labels in colon form
   ("private key: 0x…"), seed/mnemonic phrases in "is" or
   "mnemonic phrase:" form, and Laravel/Flask/WordPress/
   express:sess session cookies rode through both lists (only
   digit runs were eaten, by the phone pattern). A labelled
   date of birth rode through PII redaction.

Unauth sweep (recorded in the worker report): 2,716 method+path
routes, 2,670 answered 401 unauthenticated, 18 intended public
200s, rest 404/422, 0 5xx.

SAFETY: synthetic secrets only, built dynamically; no network.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/fix23.db")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app(), raise_server_exceptions=False)
    client.__enter__()
    return client


def _auth(client, username="fix23_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _pat(client, h):
    r = client.post("/api/security/api-tokens",
                    json={"name": "fix23", "scopes": ["admin-lite"]},
                    headers=h)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ---------------------------------------------------------------------------
# 1. PAT doors
# ---------------------------------------------------------------------------

def test_pat_blocked_from_mcp_delegate_steer_retry_grant():
    from backend.account_security import pat_allows

    blocked = [
        ("POST", "/api/artifacts/a1/mcp/bindings"),
        ("POST", "/api/artifacts/a1/mcp/call"),
        ("POST", "/api/agents/a1/delegate"),
        ("POST", "/api/background-turns/t1/steer"),
        ("POST", "/api/teams/retry-agent"),
        # FIX37-D: debate run is multi-persona model spend.
        ("POST", "/api/teams/debate/run"),
        ("POST", "/api/v1/teams/debate/run"),
        ("POST", "/api/projects/p1/members"),
        ("DELETE", "/api/projects/p1/members/u2"),
        # The /api/v1 alias mount is the same door.
        ("POST", "/api/v1/artifacts/a1/mcp/call"),
        ("POST", "/api/v1/agents/a1/delegate"),
        ("POST", "/api/v1/projects/p1/members"),
    ]
    for method, path in blocked:
        assert pat_allows(["admin-lite"], method, path) is False, path
        assert pat_allows(["read"], method, path) is False, path
    # Reads, cancels and ordinary admin-lite writes unchanged.
    allowed = [
        ("GET", "/api/projects/p1/members"),
        ("POST", "/api/background-turns/t1/cancel"),
        ("POST", "/api/chats/c1/background-turns"),
        ("POST", "/api/engineering/p1/advance"),
        ("POST", "/api/engineering/p1/chain/advance"),
        ("POST", "/api/artifacts"),
        # Estimate spends nothing; FIX37-D left it unchanged.
        ("POST", "/api/teams/debate/estimate"),
    ]
    for method, path in allowed:
        assert pat_allows(["admin-lite"], method, path) is True, path


def test_pat_route_guards_background_tools_and_subagent(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    pat = _pat(client, h)
    chat = client.post("/api/chats",
                       json={"title": "fix23",
                             "model": "mock::smoke-test"},
                       headers=h)
    assert chat.status_code in (200, 201), chat.text
    chat_id = chat.json()["id"]
    # Tools on: session-only, refused before any turn is queued.
    r = client.post(f"/api/chats/{chat_id}/background-turns",
                    json={"content": "do things",
                          "model": "mock::smoke-test",
                          "use_tools": True},
                    headers=pat)
    assert r.status_code == 403, r.text
    # No tools: the ordinary detached chat turn still works.
    r = client.post(f"/api/chats/{chat_id}/background-turns",
                    json={"content": "just chat",
                          "model": "mock::smoke-test",
                          "use_tools": False},
                    headers=pat)
    assert r.status_code == 202, r.text
    # Subagent stage: session-only. The guard runs before the
    # pipeline lookup, so a PAT gets 403 where a session (and a
    # PAT recording another stage) gets the plain 404.
    r = client.post("/api/engineering/nope/advance",
                    json={"stage": "subagent", "artifact": ""},
                    headers=pat)
    assert r.status_code == 403, r.text
    r = client.post("/api/engineering/nope/advance",
                    json={"stage": "spec", "artifact": "x"},
                    headers=pat)
    assert r.status_code == 404, r.text
    r = client.post("/api/engineering/nope/advance",
                    json={"stage": "subagent", "artifact": ""},
                    headers=h)
    assert r.status_code == 404, r.text


# ---------------------------------------------------------------------------
# 2. Knowledge search query XSS
# ---------------------------------------------------------------------------

def test_knowledge_search_query_escaped_in_empty_state():
    src = _read("mainfiles/frontend/js/features/knowledge/knowledge.js")
    assert "escapeHtml(searchNoResults(q))" in src
    assert "${searchNoResults(q)}" not in src


# ---------------------------------------------------------------------------
# 3. Secret / PII scrub
# ---------------------------------------------------------------------------

def test_scrub_space_key_seed_phrase_and_framework_cookies():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    eth = "0x" + "4f3edf98" * 8
    phrase = " ".join(["legal", "winner", "thank", "year", "wave",
                       "sausage", "worth", "useful", "legal",
                       "winner", "thank", "yellow"])
    cookie = "eyJpdiI6" + "a" * 24 + "ifQ=="
    cases = [
        (f"private key: {eth}", eth),
        ("secret key: abcdef1234567890abcdef",
         "abcdef1234567890abcdef"),
        (f"seed phrase is {phrase}", phrase),
        (f"mnemonic phrase: {phrase}", phrase),
        (f"laravel_session={cookie}; path=/", cookie),
        (f"flask_session=.{cookie}; path=/", cookie),
        ("wordpress_logged_in_abc123=admin%7C123%7Cabcdef1234567890",
         "abcdef1234567890"),
        (f"express:sess={cookie}", cookie),
    ]
    for text, secret in cases:
        assert secret not in redact_secrets(text), text
        assert secret not in redact_error_message(text), text
    # Prose keepers: no digit-shaped value / no full phrase.
    for text in ("private key: required",
                 "the secret key is missing",
                 "seed phrase is required for recovery"):
        assert redact_secrets(text) == text, text
        assert redact_error_message(text) == text, text


def test_pii_labelled_date_of_birth():
    from backend.response_events import redact_pii

    for text in ("dob: 1990-01-15", "date of birth: 1990-01-15",
                 "birth date: 15 Jan 1990", "born on 15/01/1990",
                 "DOB is January 15, 1990"):
        out = redact_pii(text)
        assert "1990" not in out, text
    # Unlabelled dates and label-only prose survive.
    for text in ("meeting on 15/01/1990 at noon",
                 "released 1990-01-15",
                 "born on a farm",
                 "date of birth field is empty"):
        assert redact_pii(text) == text, text
