"""SG-0656 browser access detection (2026-12-03 batch).

Detection-only: a pure function over the existing driver output spots a
login / CAPTCHA / access-denied barrier and the browser route stops the
run and hands off to the user. Nothing here bypasses a barrier, logs
in, stores credentials, or auto-retries — the CAPTCHA test asserts a
stop/handoff, not a bypass.

All tests use a fake driver only — no Chromium, no network, no live
provider, no real login. Detector tests call detect_access_barrier
directly; the run test goes through run_browser_actions with a fake
driver_runner; the route test monkeypatches routes.run_browser_actions
following the test_browser_endpoint_uses_fake_driver pattern in
tests/test_batch2_security.py.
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

import pytest

from backend.browser_agent import BrowserResult, detect_access_barrier, run_browser_actions

SECRET_PASSWORD = "S3cret-Password-Value-9z"
LONG_EXTRACT = (
    "Welcome to the help centre. " * 40
    + "Sign in to your account and enter your password to continue. "
    + "This is a very long help article. " * 40
)


def test_detect_login_from_redirect_url_and_title():
    results = [{"action": "navigate", "ok": True,
                "url": "https://app.example.com/login?next=/dashboard",
                "title": "Sign in - Example App"}]
    barrier = detect_access_barrier(results)
    assert barrier is not None
    assert barrier["kind"] == "login"
    assert "login" in barrier["signal"]
    assert len(barrier["evidence"]) <= 200


def test_detect_login_from_password_prompt_in_extracted_text():
    results = [{"action": "navigate", "ok": True,
                "url": "https://app.example.com/home", "title": "Home"},
               {"action": "extract", "ok": True,
                "text": "Welcome back. Sign in with your email and password to continue."}]
    barrier = detect_access_barrier(results)
    assert barrier is not None
    assert barrier["kind"] == "login"
    # Evidence is the matched signal only, never the page text.
    assert barrier["evidence"] == "sign-in prompt with password"


def test_detect_captcha_challenge_from_extracted_text():
    results = [{"action": "extract", "ok": True,
                "text": "Please verify you are human before continuing to the site."}]
    barrier = detect_access_barrier(results)
    assert barrier is not None
    assert barrier["kind"] == "captcha"
    # Detection stops and hands off; it never bypasses the challenge.
    assert "verify you are human" in barrier["signal"]


def test_detect_access_denied_from_error_or_denied_text():
    from_error = detect_access_barrier(
        [{"action": "navigate", "ok": False, "error": "net::ERR_ABORTED 403 (Forbidden)"}])
    assert from_error is not None
    assert from_error["kind"] == "access_denied"
    from_text = detect_access_barrier(
        [{"action": "extract", "ok": True, "text": "Access denied. You do not have permission."}])
    assert from_text is not None
    assert from_text["kind"] == "access_denied"


def test_detect_ok_when_no_markers_present():
    # A lone "login"/"account" word in ordinary prose must NOT fire:
    # no login URL, no login title, no password prompt, no challenge.
    results = [{"action": "navigate", "ok": True,
                "url": "https://app.example.com/help", "title": "Help centre"},
               {"action": "extract", "ok": True,
                "text": "To log in to your account, see the help article about "
                        "account recovery and login troubleshooting."}]
    assert detect_access_barrier(results) is None
    assert detect_access_barrier([]) is None
    assert detect_access_barrier([{"action": "navigate", "ok": True,
                                   "url": "https://app.example.com/",
                                   "title": "Dashboard"}]) is None


def test_detect_unknown_on_timeout_not_auth():
    results = [{"action": "navigate", "ok": False,
                "error": "Timeout 30000ms exceeded waiting for page load"}]
    assert detect_access_barrier(results) is None
    results = [{"action": "extract", "ok": False,
                "error": "locator.click: Timeout 15000ms exceeded"}]
    assert detect_access_barrier(results) is None


def test_detector_never_returns_credentials_or_full_page_text():
    # A type action carrying a password value must never leak into the
    # detector output, and a long extract must never be echoed whole.
    results = [{"action": "type", "ok": True, "selector": "#password",
                "text": SECRET_PASSWORD},
               {"action": "extract", "ok": True, "text": LONG_EXTRACT}]
    barrier = detect_access_barrier(results)
    assert barrier is not None
    assert barrier["kind"] == "login"
    assert SECRET_PASSWORD not in repr(barrier)
    assert LONG_EXTRACT not in repr(barrier)
    assert len(barrier["evidence"]) <= 200
    # Evidence is a fixed signal label, never the typed value or page text.


def test_browser_run_stops_after_detection_via_fake_driver(tmp_path):
    def fake_runner(payload, driver, timeout):
        assert payload["actions"][0]["action"] == "navigate"
        return {"results": [
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com/auth/login",
             "title": "Sign in - Example App"},
            {"action": "extract", "ok": True, "text": "Sign in to continue."},
        ]}

    result = run_browser_actions(
        "automation", [{"action": "navigate", "url": "https://app.example.com"},
                       {"action": "extract"}],
        tmp_path, driver_runner=fake_runner)
    assert isinstance(result, BrowserResult)
    assert result.barrier is not None
    assert result.barrier["kind"] == "login"
    assert detect_access_barrier(result.results) == result.barrier


# ------------------------------------------------------------ route level

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0656.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "sg0656_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_browser_endpoint_reports_barrier_and_audits_it(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        client.post("/api/security/allowlist", json={"host_pattern": "*.example.com"}, headers=h)
        r = client.post("/api/security/runs",
                        json={"target": "https://app.example.com", "tool_class": "recon",
                              "browser_security_approved": True}, headers=h)
        assert r.status_code == 201, r.text
        run_id = r.json()["id"]
        client.post(f"/api/security/runs/{run_id}/approve", json={}, headers=h)
        import backend.api_routes.security_routes as routes

        def fake_run(mode, actions, profile_dir, **kwargs):
            return BrowserResult(
                mode=mode,
                results=[{"action": "navigate", "ok": True,
                          "url": "https://app.example.com/login",
                          "title": "Sign in - Example App"}],
                screenshot_paths=[])

        monkeypatch.setattr(routes, "run_browser_actions", fake_run)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "security-test",
                              "actions": [{"action": "navigate",
                                           "url": "https://app.example.com"}]},
                        headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["barrier"] is not None
        assert body["barrier"]["kind"] == "login"
        assert body["stopped"] is True
        # The barrier is audited (kind + URL only, no page text).
        audit = client.get(f"/api/security/runs/{run_id}/audit", headers=h).json()["audit"]
        rows = [a for a in audit if a["action"] == "browser.barrier_detected"]
        assert len(rows) == 1
        assert "login" in rows[0]["summary"]
        assert "app.example.com/login" in rows[0]["summary"]
