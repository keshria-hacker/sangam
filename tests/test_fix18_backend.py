"""FIX18 hunt — backend correctness/security/reliability.

Defects fixed here (base 8ba9f8bb, FIX17 final). White-box probes:
6,016 wrong-shape writes, 5,789 path-param, 3,000 extreme-value,
852 query-param, plus unauth sweep (clean: only intended public).

1. NUL byte in a path 500'd: code-agent workspace file/tree/
   preview + git status/commit-draft (resolve_contained bare
   ValueError), knowledge packs/code-map (caller resolved before
   the NUL-safe guard), and the SPA fallback GET /a%00b.
2. Unusable model id still answered 502 (keyed) / propagated
   (unkeyed) through run_single_call_once/run_create_once — e.g.
   agents code-review two-axis — and 502 on compare review/
   synthesize. Now plain 422 everywhere, and the idempotency
   intent is released so fixing the model and retrying the same
   key runs for real instead of replaying a stored 502.
3. PAT admin-lite doors: start tool-using agent execution
   (/agent/run incl. execute_code, /agents/{id}/run, /teams/run,
   /crew/runs), resume a workflow via the devqa alias, rewind a
   run via /runs/{id}/restore, and weaken the approval gate via
   settings (empty requireApproval / lower the typed-decision
   threshold). Session-only now.
4. Secret scrub missed Sangam's own chat-share snapshot token
   (32-hex nonce + "." + 64-hex HMAC) in both scrub lists.
5. Email sync/search/triage/reply-draft/send swallowed
   json_body's plain 422 and ran with defaults on a malformed or
   non-object body.
6. Artifact prune days / memory forget older_than_days unbounded:
   timedelta overflow 500 on huge values.

No frontend change. Synthetic data only; no network.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    tmp = tmp_path_factory.mktemp("fix18")
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp}/t.db"
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="module")
def auth(client):
    creds = {"username": "fix18_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code in (200, 201) else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# 1 ------------------------------------------------------------------ NUL
def test_nul_byte_paths_refused_plainly(client, auth):
    cases = [
        ("POST", "/api/code-agent/workspace/file",
         {"path": "a\x00b.py", "content": "x"}),
        ("POST", "/api/knowledge/packs", {"path": "a\x00b"}),
        ("POST", "/api/knowledge/code-map/refresh", {"path": "a\x00b"}),
        ("POST", "/api/knowledge/code-map/analysis", {"path": "a\x00b"}),
        ("POST", "/api/knowledge/code-map/change-impact",
         {"symbol": "f", "path": "a\x00b"}),
    ]
    for method, path, body in cases:
        resp = client.request(method, path, json=body, headers=auth)
        assert resp.status_code in (403, 422), (path, resp.status_code,
                                                resp.text[:200])
    for path in ("/api/code-agent/workspace/tree",
                 "/api/code-agent/workspace/preview",
                 "/api/code-agent/git/status",
                 "/api/code-agent/git/commit-draft"):
        resp = client.get(path, params={"scope": "a\x00b", "path": "a\x00b"},
                          headers=auth)
        assert resp.status_code == 422, (path, resp.status_code)
    resp = client.get("/a%00b")
    assert resp.status_code == 404, resp.status_code


def test_resolve_contained_nul_unit(tmp_path):
    from backend.code_workspace import WorkspaceError, resolve_contained

    with pytest.raises(WorkspaceError):
        resolve_contained(tmp_path, "a\x00b")


# 2 ------------------------------------------------------------ model id
def test_bogus_model_two_axis_keyed_422_and_retry_runs(client, auth):
    body = {"diff": "+x = 1", "spec": "s", "model": "bogus-xyz",
            "idempotency_key": "fix18-two-axis-1"}
    resp = client.post("/api/agents/code-review/two-axis",
                       json=body, headers=auth)
    assert resp.status_code == 422, resp.text[:300]
    assert "not available" in resp.json()["detail"]
    # Same key, fixed model: intent was released, so it runs.
    resp = client.post("/api/agents/code-review/two-axis",
                       json={**body, "model": "mock::smoke-test"},
                       headers=auth)
    assert resp.status_code == 200, resp.text[:300]
    assert resp.json().get("deduplicated") is not True


def test_bogus_model_two_axis_unkeyed_and_compare_422(client, auth):
    resp = client.post("/api/agents/code-review/two-axis",
                       json={"diff": "+x", "spec": "s",
                             "model": "bogus-xyz"}, headers=auth)
    assert resp.status_code == 422, resp.text[:300]
    resp = client.post("/api/compare/review",
                       json={"response": "hi",
                             "reviewer_model": "bogus-xyz"}, headers=auth)
    assert resp.status_code == 422, resp.text[:300]
    assert "not available" in resp.json()["detail"]


# 3 ------------------------------------------------------------------ PAT
def test_pat_admin_lite_execution_doors_closed():
    from backend.account_security import pat_allows

    blocked = [
        ("POST", "/api/agent/run"),
        ("POST", "/api/agents/a1/run"),
        ("POST", "/api/teams/run"),
        ("POST", "/api/teams/run/stream"),
        ("POST", "/api/crew/runs"),
        ("POST", "/api/devqa/workflows/w1/runs/r1/resume"),
        ("POST", "/api/runs/r1/restore"),
        ("POST", "/api/v1/agent/run"),
    ]
    for method, path in blocked:
        assert not pat_allows(["admin-lite"], method, path), (method, path)
    allowed = [
        ("GET", "/api/crew/runs"),
        ("POST", "/api/crew/runs/c1/cancel"),
        ("POST", "/api/chats"),
        ("POST", "/api/runs/r1/cancel"),
        ("GET", "/api/agents"),
    ]
    for method, path in allowed:
        assert pat_allows(["admin-lite"], method, path), (method, path)


def test_pat_cannot_weaken_approval_gate(client, auth):
    resp = client.post("/api/security/api-tokens", headers=auth,
                       json={"name": "fix18", "scopes": ["admin-lite"]})
    assert resp.status_code == 201, resp.text[:300]
    pat = {"Authorization": f"Bearer {resp.json()['token']}"}
    for settings in ({"requireApproval": []},
                     {"decisionConfidenceThreshold": 0.5}):
        resp = client.put("/api/user/settings", headers=pat,
                          json={"settings": settings})
        assert resp.status_code == 403, (settings, resp.text[:200])
    # Unchanged sensitive values still save (full-blob precedent).
    resp = client.put("/api/user/settings", headers=pat,
                      json={"settings": {
                          "requireApproval": ["write_file", "run_bash",
                                              "mcp_write"]}})
    assert resp.status_code == 200, resp.text[:300]


# 4 ---------------------------------------------------------------- scrub
def test_chat_share_token_scrubbed():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    token = "a" * 32 + "." + "b" * 64
    for scrub in (redact_error_message, redact_secrets):
        out = scrub(f"link https://x/api/chats/shared#{token} end")
        assert token not in out and "REDACTED" in out, out
        # Ordinary hex ids survive.
        assert scrub("commit " + "c" * 40) == "commit " + "c" * 40


# 5 ---------------------------------------------------------------- email
def test_email_malformed_body_not_swallowed(client, auth):
    # Unknown account still 404s first; use a real account row via API
    # shape check on triage bulk (no account needed): malformed body
    # must 422, not triage everything with defaults.
    resp = client.post("/api/email/triage", headers={
        **auth, "Content-Type": "application/json"}, content=b"[1,2]")
    assert resp.status_code == 422, resp.text[:300]
    resp = client.post("/api/email/triage", headers={
        **auth, "Content-Type": "application/json"}, content=b"not json")
    assert resp.status_code == 422, resp.text[:300]
    # Empty body keeps the documented default behaviour.
    resp = client.post("/api/email/triage", headers=auth, content=b"")
    assert resp.status_code == 200, resp.text[:300]


# 6 ------------------------------------------------------------- overflow
def test_huge_day_counts_refused_plainly(client, auth):
    resp = client.post("/api/artifacts/retention/prune", headers=auth,
                       json={"days": 10 ** 12})
    assert resp.status_code == 422, resp.text[:300]
    resp = client.post("/api/memory/forget", headers=auth,
                       json={"older_than_days": 10 ** 12, "confirm": True})
    assert resp.status_code == 422, resp.text[:300]
