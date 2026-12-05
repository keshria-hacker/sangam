"""SG-0656 driver early-stop on barriers + HTTP status (D-BR-8,
2026-12-05 batch).

After each navigate/click the driver checks the live URL and title for
barrier signals (redirect tokens, CAPTCHA/login title markers) and
stops with a `barrier` marker result — no further actions run. The
existing Python `detect_access_barrier` fires on the marker's
url/title, so the route's audit/response path is unchanged. Navigate
results also carry the HTTP status, and the Python detector treats
401/403 as access-denied directly instead of reading the error string
only. Text markers stay end-of-run only (the Python detector covers
them); the handoff UI stays open.

The driver's barrier logic is a pure function, pinned by node vectors
run against the shipped source (the SG-0659 precedent). The wrapper /
route tests use fake drivers mirroring the driver's loop.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest

from backend.browser_agent import (
    BrowserResult,
    detect_access_barrier,
    run_browser_actions,
)


# ------------------------------------------------- driver function vectors

def _driver_source() -> str:
    return (_ROOT / "mainfiles" / "backend" / "browser_driver.mjs").read_text(
        encoding="utf-8")


def test_driver_barrier_signal_vectors():
    """detectBarrierSignal (shipped driver source, run under node):
    redirect tokens + title markers fire; ordinary prose does not."""
    source = _driver_source()
    match = re.search(
        r"const URL_BARRIER_TOKENS[\s\S]*?"
        r"function detectBarrierSignal\(url, title\) \{[\s\S]*?\n\}\n",
        source)
    assert match, "detectBarrierSignal not found in the driver"
    vectors = [
        ("https://app.example.com/login", "Home", "login"),
        ("https://app.example.com/auth/signin", "Home", "login"),
        ("https://app.example.com/captcha/check", "Home", "captcha"),
        ("https://app.example.com/challenge", "Home", "captcha"),
        ("https://app.example.com/home", "Sign in to continue", "login"),
        ("https://app.example.com/home", "Please verify you are human", "captcha"),
        ("https://app.example.com/home", "Verify you're human", "captcha"),
        ("https://app.example.com/home", "Home", None),
        ("https://app.example.com/author/jane", "Home", None),
        ("https://app.example.com/search?q=authentication", "Home", None),
        ("https://login.example.com/", "Home", None),  # host alone does not fire
        ("https://app.example.com/home", "My login credentials", "login"),
        ("", "", None),
    ]
    cases = json.dumps(vectors)
    script = (
        match.group(0)
        + f"\nconst cases = {cases};\n"
        + "const kindOf = ([u, t]) => { const hit = detectBarrierSignal(u, t); return hit ? hit.kind : null; };\n"
        + "const bad = cases.filter((c) => kindOf(c) !== c[2]);\n"
        + "if (bad.length) { console.error(JSON.stringify(bad)); process.exit(1); }\n"
        + "console.log('driver barrier vectors OK');\n"
    )
    proc = subprocess.run(["node", "--input-type=module", "-e", script],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr or proc.stdout


# ------------------------------------------------------- wrapper / detector

def test_detect_access_barrier_from_http_status():
    assert detect_access_barrier([
        {"action": "navigate", "ok": True,
         "url": "https://app.example.com/private", "title": "Private",
         "status": 403}])["kind"] == "access_denied"
    assert detect_access_barrier([
        {"action": "navigate", "ok": True,
         "url": "https://app.example.com/private", "title": "Private",
         "status": 401}])["kind"] == "access_denied"
    assert detect_access_barrier([
        {"action": "navigate", "ok": True,
         "url": "https://app.example.com/", "title": "Home",
         "status": 200}]) is None
    # A status is not confused with a barrier when the page is fine,
    # and a missing status keeps the old behaviour.
    assert detect_access_barrier([
        {"action": "navigate", "ok": True,
         "url": "https://app.example.com/", "title": "Home"}]) is None


def test_run_browser_actions_barrier_from_driver_marker(tmp_path):
    """The wrapper maps a driver `barrier` marker result to
    BrowserResult.barrier — the contract the real driver implements by
    stopping after the navigate/click that hit the barrier (the fake
    runner below mirrors the driver's loop: it stops iterating, so no
    result exists after the barrier)."""
    seen: list = []

    def early_stop_runner(payload, driver, timeout):
        seen.append(payload)
        results = []
        for action in payload["actions"]:
            if action["action"] == "navigate":
                results.append({"action": "navigate", "ok": True,
                                "url": "https://app.example.com/login",
                                "title": "Sign in", "status": 200})
                results.append({"action": "barrier", "ok": False,
                                "barrier": {"kind": "login",
                                            "signal": "login page title",
                                            "evidence": "Sign in"},
                                "url": "https://app.example.com/login",
                                "title": "Sign in"})
                break
            results.append({"action": action["action"], "ok": True})
        return {"results": results}

    actions = [
        {"action": "navigate", "url": "https://app.example.com/"},
        {"action": "type", "selector": "#name", "text": "Ada"},
        {"action": "submit", "selector": "#go"},
    ]
    result = run_browser_actions("automation", actions, tmp_path / "profile",
                                 driver_runner=early_stop_runner)
    # The fake received the whole list (the driver decides when to
    # stop); the RESULTS stop at the barrier — the type/submit never ran.
    assert [r["action"] for r in result.results] == ["navigate", "barrier"]
    assert result.barrier is not None
    assert result.barrier["kind"] == "login"
    assert result.cancelled is False


# ------------------------------------------------------------ route level

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0656e.db")
    monkeypatch.setenv("SANGAM_BROWSER_PROFILE_ROOT", str(tmp_path / "profiles"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app), app


def _auth(client, username="sg0656e_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make_run(client, headers):
    client.post("/api/security/allowlist", json={"host_pattern": "*.example.com"},
                headers=headers)
    r = client.post("/api/security/runs",
                    json={"target": "https://app.example.com", "tool_class": "recon",
                          "browser_automation_approved": True},
                    headers=headers)
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    client.post(f"/api/security/runs/{run_id}/approve", json={}, headers=headers)
    return run_id


def test_route_barrier_stops_run_and_audits(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    def barrier_fake(mode, actions, profile_dir, **kwargs):
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com/login", "title": "Sign in",
             "status": 200},
            {"action": "barrier", "ok": False,
             "barrier": {"kind": "login", "signal": "login page title",
                         "evidence": "Sign in"},
             "url": "https://app.example.com/login", "title": "Sign in"}],
            screenshot_paths=[],
            barrier={"kind": "login", "signal": "login page title",
                     "evidence": "Sign in"})

    monkeypatch.setattr(routes, "run_browser_actions", barrier_fake)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate",
                             "url": "https://app.example.com/"},
                            {"action": "type", "selector": "#name", "text": "Ada"}]},
                        headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["barrier"] is not None
        assert body["barrier"]["kind"] == "login"
        assert body["stopped"] is True
        # The fake's results stop at the barrier — the type never ran.
        assert [x["action"] for x in body["results"]] == ["navigate", "barrier"]
        audit = client.get(f"/api/security/runs/{run_id}/audit",
                           headers=h).json()["audit"]
        assert [a for a in audit if a["action"] == "browser.barrier_detected"]


def test_route_http_status_barrier_without_error_string(tmp_path, monkeypatch):
    """A 403 navigate status is a barrier even with no error string
    and no barrier wording anywhere (D-BR-8)."""
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    def status_fake(mode, actions, profile_dir, **kwargs):
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com/private", "title": "Private",
             "status": 403}],
            screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", status_fake)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate",
                             "url": "https://app.example.com/private"}]},
                        headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["barrier"] is not None
        assert r.json()["barrier"]["kind"] == "access_denied"
        assert r.json()["stopped"] is True
