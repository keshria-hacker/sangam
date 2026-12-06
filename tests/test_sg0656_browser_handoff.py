"""SG-0656 access-barrier handoff UI — barrier endpoint (2026-12-06 batch, D-BR2-5).

Detection itself is proven by tests/test_sg0656_browser_access_detection.py
and tests/test_sg0656_browser_early_stop.py; this file proves the
handoff read path: GET /security/runs/{run_id}/browser/barrier returns
the latest browser.barrier_detected audit row as structured
{kind, url, detected_at} (from the row's poc_reference, written as
JSON by the browser POST / resume), {barrier: null} when no barrier
was ever detected, owner-checked (404 for another account, 401
unauthenticated). The Security page renders that payload as the
handoff block (barrier type + blocked URL + next steps — credentials
via the review flow, never auto-filled, or abandon the terminal run);
the rendering is proven by the browser check
verify_browser_br2_controls in tests/e2e/verify_workspace_tabs.py.

All tests use fake drivers only — no Chromium, no live hosts.
Fixtures copy tests/test_sg0655_browser_cancel_downloads.py.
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

from backend.browser_agent import BrowserResult  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("SANGAM_BROWSER_PROFILE_ROOT", str(tmp_path / "profiles"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app), app


def _auth(client, username="sg0656h_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make_run(client, headers, mode="automation"):
    client.post("/api/security/allowlist", json={"host_pattern": "*.example.com"},
                headers=headers)
    r = client.post("/api/security/runs",
                    json={"target": "https://app.example.com", "tool_class": "recon",
                          "browser_automation_approved": mode == "automation",
                          "browser_security_approved": mode == "security-test"},
                    headers=headers)
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    client.post(f"/api/security/runs/{run_id}/approve", json={}, headers=headers)
    return run_id


def _barrier_url(run_id):
    return f"/api/security/runs/{run_id}/browser/barrier"


def test_barrier_endpoint_returns_null_when_no_barrier(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.get(_barrier_url(run_id), headers=h)
        assert r.status_code == 200, r.text
        assert r.json() == {"run_id": run_id, "barrier": None}


def test_barrier_endpoint_returns_structured_barrier_after_detection(
        tmp_path, monkeypatch):
    """D-BR2-5: after a barrier run, the endpoint returns kind + the
    blocked URL + detected_at, and the audit row carries the same
    structure in poc_reference (no page text, no typed values)."""
    import json

    import backend.api_routes.security_routes as routes

    def barrier_fake(mode, actions, profile_dir, **kwargs):
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com/login", "title": "Sign in",
             "status": 200}], screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", barrier_fake)
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate",
                             "url": "https://app.example.com/login"}]},
                        headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["barrier"]["kind"] == "login"
        got = client.get(_barrier_url(run_id), headers=h)
        assert got.status_code == 200, got.text
        barrier = got.json()["barrier"]
        assert barrier["kind"] == "login"
        assert barrier["url"] == "https://app.example.com/login"
        assert barrier["detected_at"]
        audit = client.get(f"/api/security/runs/{run_id}/audit",
                           headers=h).json()["audit"]
        row = next(a for a in audit if a["action"] == "browser.barrier_detected")
        stored = json.loads(row["poc_reference"])
        assert stored == {"kind": "login",
                          "url": "https://app.example.com/login"}


def test_barrier_endpoint_falls_back_for_legacy_rows(tmp_path, monkeypatch):
    """D-BR2-5: rows written before the structured reference (empty
    poc_reference) still yield kind + URL from the human summary."""
    import backend.api_routes.security_routes as routes
    from backend.database import get_engine

    def barrier_fake(mode, actions, profile_dir, **kwargs):
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com/private", "title": "Private",
             "status": 403}], screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", barrier_fake)
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate",
                             "url": "https://app.example.com/private"}]},
                        headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["barrier"]["kind"] == "access_denied"

        async def _clear_reference():
            from sqlalchemy import text
            engine = get_engine()
            async with engine.begin() as conn:
                await conn.execute(text(
                    "UPDATE security_audit SET poc_reference='' "
                    "WHERE action='browser.barrier_detected'"))

        asyncio.run(_clear_reference())
        got = client.get(_barrier_url(run_id), headers=h)
        assert got.status_code == 200, got.text
        barrier = got.json()["barrier"]
        assert barrier["kind"] == "access_denied"
        assert barrier["url"] == "https://app.example.com/private"


def test_barrier_endpoint_is_owner_checked(tmp_path, monkeypatch):
    """The second user is created in the DB directly and authed on a
    separate client: a second login on the owner's client would lose
    to its session cookie."""
    import secrets

    from fastapi.testclient import TestClient

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _insert_other():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="sg0656h_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    client, app = _api_client(tmp_path, monkeypatch)
    other_client = TestClient(app)
    anon_client = TestClient(app)  # never logs in: no cookie, no Bearer
    with client, other_client, anon_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        asyncio.run(_insert_other())
        h2 = _auth(other_client, username="sg0656h_other")
        assert other_client.get(_barrier_url(run_id), headers=h2).status_code == 404
        assert anon_client.get(_barrier_url(run_id)).status_code == 401
