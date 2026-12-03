"""SG-0654 snapshot live view of agent browser activity (2026-12-03 batch).

The driver is synchronous with no per-action progress channel, so the
honest live slice is: an in-flight flag + mode + started_at from an
in-process registry, plus the PNG screenshots on disk as they appear.
The live payload never carries extracted/typed text, results, or
server paths, and screenshots are served owner-checked only as
image/png with no-store + nosniff.

All tests use a fake driver and seeded files only — no Chromium, no
live hosts. Fixtures copy tests/test_sg0652_browser_downloads.py
(_api_client with a tmp_path DB, _auth with Bearer + CSRF, second user
for cross-account checks, fresh never-logged-in client for 401s).
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest

from backend.browser_agent import (
    BrowserDriverUnavailable,
    BrowserResult,
    clear_browser_live,
    get_browser_live,
    list_browser_live,
    set_browser_live,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
PNG_BYTES_2 = b"\x89PNG\r\n\x1a\n" + b"\x01" * 48
PDF_URL = "https://app.example.com/files/report.pdf"
PDF_BYTES = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n"


# ------------------------------------------------------- live registry

def test_registry_set_get_list_clear():
    clear_browser_live("reg-run")
    assert get_browser_live("reg-run") is None
    set_browser_live("reg-run", "security-test")
    entry = get_browser_live("reg-run")
    assert entry is not None
    assert entry["mode"] == "security-test"
    # started_at is ISO UTC and parseable.
    assert datetime.fromisoformat(entry["started_at"]).tzinfo is not None
    assert list_browser_live() == {"reg-run": entry}
    # get returns a copy: mutating it does not touch the registry.
    entry["mode"] = "tampered"
    assert get_browser_live("reg-run")["mode"] == "security-test"
    clear_browser_live("reg-run")
    assert get_browser_live("reg-run") is None
    assert list_browser_live() == {}
    clear_browser_live("reg-run")  # clearing an absent run is a no-op


# ------------------------------------------------------------ route level

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0654.db")
    monkeypatch.setenv("SANGAM_BROWSER_PROFILE_ROOT", str(tmp_path / "profiles"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app), app


def _create_second_user():
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _insert():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="sg0654_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_insert())


def _auth(client, username="sg0654_user"):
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


def _seed_shots(tmp_path, run_id, files):
    """files: [(name, bytes, mtime_epoch)] -> screenshots dir."""
    shots = tmp_path / "profiles" / run_id / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    for name, data, mtime in files:
        path = shots / name
        path.write_bytes(data)
        os.utime(path, (mtime, mtime))
    return shots


def _live_url(run_id):
    return f"/api/security/runs/{run_id}/browser/live"


def test_live_lists_seeded_pngs_latest_newest_no_server_paths(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        _seed_shots(tmp_path, run_id, [
            ("a.png", PNG_BYTES, 1700000000),
            ("b.png", PNG_BYTES_2, 1700000100),
        ])
        r = client.get(_live_url(run_id), headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == {"run_id", "status", "browser_running", "mode",
                             "started_at", "screenshots", "latest_screenshot"}
        assert body["run_id"] == run_id
        assert body["browser_running"] is False
        assert body["mode"] is None
        assert body["started_at"] is None
        assert [s["filename"] for s in body["screenshots"]] == ["a.png", "b.png"]
        assert body["screenshots"][0]["size_bytes"] == len(PNG_BYTES)
        assert body["screenshots"][1]["size_bytes"] == len(PNG_BYTES_2)
        for shot in body["screenshots"]:
            datetime.fromisoformat(shot["modified_at"])  # parseable ISO
            assert shot["url"] == (
                f"/api/security/runs/{run_id}/browser/screenshots/{shot['filename']}")
        assert body["latest_screenshot"]["filename"] == "b.png"
        # No server paths leak into the serialised body.
        assert str(tmp_path) not in r.text
        assert "profiles" not in r.text
        # No extracted/typed text, results, or driver paths, ever.
        assert '"text"' not in r.text
        assert '"results"' not in r.text
        assert "screenshot_paths" not in r.text
        assert "typed" not in r.text


def test_live_empty_before_any_screenshot(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.get(_live_url(run_id), headers=h)
        assert r.status_code == 200, r.text
        assert r.json() == {"run_id": run_id, "status": "executed",
                            "browser_running": False, "mode": None,
                            "started_at": None, "screenshots": [],
                            "latest_screenshot": None}


def test_live_other_account_404_unauthenticated_401_unknown_404(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    other_client = TestClient(app)
    anon_client = TestClient(app)  # never logs in: no cookie, no Bearer
    with client, other_client:
        h_owner = _auth(client, "sg0654_owner")
        _create_second_user()
        h_other = _auth(other_client, "sg0654_other")
        run_id = _make_run(client, h_owner)
        _seed_shots(tmp_path, run_id, [("a.png", PNG_BYTES, 1700000000)])
        assert other_client.get(_live_url(run_id), headers=h_other).status_code == 404
        assert other_client.get(
            f"/api/security/runs/{run_id}/browser/screenshots/a.png",
            headers=h_other).status_code == 404
        assert anon_client.get(_live_url(run_id)).status_code == 401
        assert anon_client.get(
            f"/api/security/runs/{run_id}/browser/screenshots/a.png").status_code == 401
        assert client.get(_live_url(run_id), headers=h_owner).status_code == 200
        # Unknown run is a 404 for the owner too.
        assert client.get(_live_url("no-such-run"), headers=h_owner).status_code == 404
        assert client.get("/api/security/runs/no-such-run/browser/screenshots/a.png",
                          headers=h_owner).status_code == 404


def test_screenshot_serve_owner_png_no_store_nosniff(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        _seed_shots(tmp_path, run_id, [("a.png", PNG_BYTES, 1700000000)])
        r = client.get(f"/api/security/runs/{run_id}/browser/screenshots/a.png",
                       headers=h)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("image/png")
        assert r.headers["cache-control"] == "private, no-store"
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.content == PNG_BYTES


def test_screenshot_serve_rejects_traversal_subdir_symlink_non_png(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        shots = _seed_shots(tmp_path, run_id, [
            ("a.png", PNG_BYTES, 1700000000),
            ("notes.txt", b"extracted text must never leak", 1700000200),
        ])
        # A non-PNG file is not listed and cannot be served.
        live = client.get(_live_url(run_id), headers=h).json()
        assert [s["filename"] for s in live["screenshots"]] == ["a.png"]
        base = f"/api/security/runs/{run_id}/browser/screenshots"
        assert client.get(f"{base}/notes.txt", headers=h).status_code == 404
        # Traversal / absolute / subdir names are all 404.
        assert client.get(f"{base}/..%2F..%2Fsecret.png", headers=h).status_code == 404
        assert client.get(f"{base}/..%2Fnotes.txt", headers=h).status_code == 404
        assert client.get(f"{base}/sub%2Fa.png", headers=h).status_code == 404
        assert client.get(f"{base}/%2Fetc%2Fpasswd.png", headers=h).status_code == 404
        # A symlink inside screenshots/ is not listed and not served.
        outside = tmp_path / "outside.png"
        outside.write_bytes(PNG_BYTES)
        (shots / "link.png").symlink_to(outside)
        live = client.get(_live_url(run_id), headers=h).json()
        assert [s["filename"] for s in live["screenshots"]] == ["a.png"]
        assert client.get(f"{base}/link.png", headers=h).status_code == 404
        # A missing screenshot is a 404, not a 500.
        assert client.get(f"{base}/missing.png", headers=h).status_code == 404


def test_browser_running_flag_and_mid_run_screenshot(tmp_path, monkeypatch):
    """A concurrent poll during a slow fake driver run sees
    browser_running true and the mid-run screenshot — this is the
    proof the driver call no longer blocks the event loop."""
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    import backend.api_routes.security_routes as routes

    def slow_fake(mode, actions, profile_dir, **kwargs):
        time.sleep(0.4)
        shots = Path(profile_dir) / "screenshots"
        shots.mkdir(parents=True, exist_ok=True)
        (shots / "mid.png").write_bytes(PNG_BYTES)
        time.sleep(0.8)
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com", "title": "Home"}],
            screenshot_paths=[str(shots / "mid.png")])

    monkeypatch.setattr(routes, "run_browser_actions", slow_fake)
    with client, poll_client:
        h = _auth(client)
        # Do NOT log the poll client in separately: a second login
        # invalidates the first client's session. The poll client
        # carries no cookie, so the same Bearer + CSRF headers
        # authenticate it as the same owner.
        h_poll = h
        run_id = _make_run(client, h, mode="security-test")
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    f"/api/security/runs/{run_id}/browser",
                    json={"mode": "security-test", "actions": [
                        {"action": "navigate", "url": "https://app.example.com"}]},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        seen_running = False
        seen_mid_shot = False
        seen_mode = None
        seen_started = None
        seen_in_runs_live = False
        deadline = time.time() + 6.0
        while time.time() < deadline and thread.is_alive():
            live = poll_client.get(_live_url(run_id), headers=h_poll)
            if live.status_code == 200:
                body = live.json()
                if body["browser_running"]:
                    seen_running = True
                    seen_mode = body["mode"]
                    seen_started = body["started_at"]
                    if [s["filename"] for s in body["screenshots"]] == ["mid.png"]:
                        seen_mid_shot = True
            runs_live = poll_client.get("/api/runs/live?active_only=true",
                                        headers=h_poll)
            if runs_live.status_code == 200:
                match = [r for r in runs_live.json()["runs"]
                         if r["run_id"] == run_id]
                if match and match[0].get("browser_running") is True:
                    seen_in_runs_live = True
            if seen_running and seen_mid_shot and seen_in_runs_live:
                break
            time.sleep(0.05)
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert len(outcome) == 1 and not isinstance(outcome[0], Exception), outcome
        assert outcome[0].status_code == 200, outcome[0].text
        assert seen_running, "live poll never saw browser_running=true"
        assert seen_mode == "security-test"
        assert seen_started is not None
        datetime.fromisoformat(seen_started)
        assert seen_mid_shot, "live poll never saw the mid-run screenshot"
        assert seen_in_runs_live, "runs/live never showed the in-flight run"
        # After the run returns, the flag clears but the screenshot stays.
        after = client.get(_live_url(run_id), headers=h).json()
        assert after["browser_running"] is False
        assert after["mode"] is None
        assert after["started_at"] is None
        assert [s["filename"] for s in after["screenshots"]] == ["mid.png"]
        assert after["latest_screenshot"]["filename"] == "mid.png"
        runs_live = client.get("/api/runs/live?active_only=true", headers=h).json()
        assert all(r["run_id"] != run_id for r in runs_live["runs"])


def test_runs_live_without_browser_flag_omits_terminal_security_run(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h, mode="security-test")
        # Approve mirrors the run to SUCCEEDED in the RunStore, so
        # without an in-flight browser run it is terminal and hidden
        # under active_only=true.
        runs_live = client.get("/api/runs/live?active_only=true", headers=h).json()
        assert all(r["run_id"] != run_id for r in runs_live["runs"])
        # ...but it is still visible without the active filter.
        runs_all = client.get("/api/runs/live", headers=h).json()
        match = [r for r in runs_all["runs"] if r["run_id"] == run_id]
        assert len(match) == 1
        assert match[0]["state"] == "succeeded"
        assert "browser_running" not in match[0]


def test_failed_driver_clears_live_flag(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    def failing_fake(mode, actions, profile_dir, **kwargs):
        raise BrowserDriverUnavailable("fake driver gone")

    monkeypatch.setattr(routes, "run_browser_actions", failing_fake)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h, mode="security-test")
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "security-test", "actions": [
                            {"action": "navigate", "url": "https://app.example.com"}]},
                        headers=h)
        assert r.status_code == 503, r.text
        assert get_browser_live(run_id) is None
        assert client.get(_live_url(run_id), headers=h).json()["browser_running"] is False


def test_browser_post_results_and_downloads_unchanged(tmp_path, monkeypatch):
    """Regression guards: the POST still returns full results +
    screenshot_paths, downloads still save/list/serve, and GET
    /security/runs/{run_id} is unchanged."""
    from backend.security_guardrails import DOWNLOAD_FETCHERS

    client, _app = _api_client(tmp_path, monkeypatch)

    def fake_fetch(url, patterns):
        return ({"content-type": "application/pdf",
                 "content-length": str(len(PDF_BYTES))}, io.BytesIO(PDF_BYTES))

    monkeypatch.setitem(DOWNLOAD_FETCHERS, "download", fake_fetch)
    import backend.api_routes.security_routes as routes

    def fake_run(mode, actions, profile_dir, **kwargs):
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com", "title": "Home"}],
            screenshot_paths=["/tmp/fake.png"])

    monkeypatch.setattr(routes, "run_browser_actions", fake_run)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate", "url": "https://app.example.com"},
                            {"action": "download", "url": PDF_URL}]},
                        headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["results"] == [{"action": "navigate", "ok": True,
                                    "url": "https://app.example.com",
                                    "title": "Home"}]
        assert body["screenshot_paths"] == ["/tmp/fake.png"]
        assert body["downloads"] == [{"filename": "report.pdf",
                                      "size_bytes": len(PDF_BYTES),
                                      "source_url": PDF_URL}]
        listed = client.get(f"/api/security/runs/{run_id}/downloads", headers=h)
        assert listed.status_code == 200, listed.text
        assert listed.json() == {"run_id": run_id, "downloads": [
            {"filename": "report.pdf", "size_bytes": len(PDF_BYTES)}]}
        served = client.get(f"/api/security/runs/{run_id}/downloads/report.pdf",
                            headers=h)
        assert served.status_code == 200
        assert served.headers["content-type"].startswith("application/octet-stream")
        assert served.headers["cache-control"] == "private, no-store"
        assert served.content == PDF_BYTES
        one = client.get(f"/api/security/runs/{run_id}", headers=h)
        assert one.status_code == 200, one.text
        assert one.json()["id"] == run_id
        assert one.json()["status"] == "executed"


def test_live_payload_never_carries_typed_values(tmp_path, monkeypatch):
    """Even while a run is in flight, the live payload has no text,
    results, typed values, or screenshot_paths keys."""
    client, _app = _api_client(tmp_path, monkeypatch)
    set_browser_live("seeded-run", "automation")
    try:
        with client:
            h = _auth(client)
            run_id = _make_run(client, h)
            # Registry is keyed by run id; seed it for this run to
            # prove the in-flight shape carries no sensitive fields.
            set_browser_live(run_id, "automation")
            try:
                body = client.get(_live_url(run_id), headers=h).json()
            finally:
                clear_browser_live(run_id)
            assert body["browser_running"] is True
            assert body["mode"] == "automation"
            assert body["started_at"] is not None
            serialised = json.dumps(body)
            for forbidden in ('"text"', '"results"', '"typed"', '"password"',
                              "screenshot_paths", '"url": "https://'):
                assert forbidden not in serialised, forbidden
    finally:
        clear_browser_live("seeded-run")
