"""SG-0654 driver progress channel (D-BR-4, 2026-12-05 batch).

The driver writes browser.progress.json into the run profile after
each action (current action/URL + completed/total — never typed text,
extracted text, or field values). The live endpoint exposes the
whitelisted progress while a run is in flight; GET /api/runs/live
enriches the in-flight record with it, and the Runs centre renders
the step count + action kind. A missing/corrupt file is omitted, never
a 500; a stale file is never surfaced for a finished run (the live
endpoint only reads it while in flight, and the route clears it at run
start and removes it at cleanup).

All tests use fake drivers / seeded files only — no Chromium, no live
hosts. Fixtures copy tests/test_sg0654_browser_live_view.py.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest

from backend.browser_agent import (
    BrowserResult,
    browser_progress_path,
    clear_browser_progress,
    read_browser_progress,
    set_browser_live,
    clear_browser_live,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


# ------------------------------------------------------------- unit helpers

def test_read_browser_progress_whitelists_fields(tmp_path):
    profile = tmp_path / "profile"
    profile.mkdir()
    browser_progress_path(profile).write_text(json.dumps({
        "action_index": 2, "action": "click", "selector": "#menu",
        "url": "https://app.example.com/page", "completed": 3, "total": 5,
        "updated_at": "2026-12-05T10:00:00+00:00",
        # Anything else in the file is NEVER echoed into a response —
        # a driver that wrote typed/extracted text here would leak it.
        "text": "typed secret", "fields": {"title": "x"},
        "screenshot_paths": ["/srv/secret.png"],
    }), encoding="utf-8")
    progress = read_browser_progress(profile)
    assert progress == {
        "action_index": 2, "action": "click", "selector": "#menu",
        "url": "https://app.example.com/page", "completed": 3, "total": 5,
        "updated_at": "2026-12-05T10:00:00+00:00"}
    assert "text" not in progress
    assert "fields" not in progress
    assert "screenshot_paths" not in progress


def test_read_browser_progress_tolerates_bad_files(tmp_path):
    profile = tmp_path / "profile"
    profile.mkdir()
    assert read_browser_progress(profile) is None  # missing
    browser_progress_path(profile).write_text("{not json", encoding="utf-8")
    assert read_browser_progress(profile) is None  # corrupt
    browser_progress_path(profile).write_text("[1, 2]", encoding="utf-8")
    assert read_browser_progress(profile) is None  # not an object
    browser_progress_path(profile).write_text(
        json.dumps({"action": "click", "completed": "three", "total": 5,
                    "action_index": True}), encoding="utf-8")
    assert read_browser_progress(profile) == {"action": "click", "total": 5}
    browser_progress_path(profile).write_text("{}", encoding="utf-8")
    assert read_browser_progress(profile) is None  # empty object
    clear_browser_progress(profile)
    assert not browser_progress_path(profile).exists()
    clear_browser_progress(profile)  # no-op when absent


# ------------------------------------------------------------ route fixtures

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0654p.db")
    monkeypatch.setenv("SANGAM_BROWSER_PROFILE_ROOT", str(tmp_path / "profiles"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app), app


def _auth(client, username="sg0654p_user"):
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


def _live_url(run_id):
    return f"/api/security/runs/{run_id}/browser/live"


def _seed_progress(tmp_path, run_id, payload):
    path = tmp_path / "profiles" / run_id / "browser.progress.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload), encoding="utf-8")
    return path


PROGRESS = {"action_index": 1, "action": "click", "selector": "#menu",
            "url": "https://app.example.com/page", "completed": 2, "total": 4,
            "updated_at": "2026-12-05T10:00:00+00:00"}


def test_live_includes_progress_while_running(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        set_browser_live(run_id, "automation")
        try:
            _seed_progress(tmp_path, run_id, PROGRESS)
            r = client.get(_live_url(run_id), headers=h)
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["browser_running"] is True
            assert body["progress"] == PROGRESS
            # The live payload never carries typed/extracted text.
            assert '"text"' not in r.text
            assert '"results"' not in r.text
        finally:
            clear_browser_live(run_id)


def test_live_progress_drops_unwhitelisted_keys(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        set_browser_live(run_id, "automation")
        try:
            _seed_progress(tmp_path, run_id, {
                **PROGRESS, "text": "typed secret",
                "fields": {"title": "extracted"}})
            r = client.get(_live_url(run_id), headers=h)
            assert r.status_code == 200, r.text
            assert r.json()["progress"] == PROGRESS
            assert "typed secret" not in r.text
            assert "extracted" not in r.text
        finally:
            clear_browser_live(run_id)


def test_live_omits_progress_when_not_running_or_corrupt(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        # A valid file with no run in flight is never surfaced (a stale
        # file from a crashed run must not look like live progress).
        _seed_progress(tmp_path, run_id, PROGRESS)
        body = client.get(_live_url(run_id), headers=h).json()
        assert body["browser_running"] is False
        assert "progress" not in body
        # A corrupt file while in flight is omitted, never a 500.
        set_browser_live(run_id, "automation")
        try:
            _seed_progress(tmp_path, run_id, "{not json")
            r = client.get(_live_url(run_id), headers=h)
            assert r.status_code == 200, r.text
            assert "progress" not in r.json()
        finally:
            clear_browser_live(run_id)


def test_progress_file_removed_by_run_end_cleanup(tmp_path, monkeypatch):
    """A progress file seeded before a browser POST is gone after the
    run (profile cleanup removes browser state, keeping only
    screenshots/downloads) — so no later poll can see it."""
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    def instant_fake(mode, actions, profile_dir, **kwargs):
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com", "title": "Home"}],
            screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", instant_fake)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        seeded = _seed_progress(tmp_path, run_id, PROGRESS)
        assert seeded.is_file()
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate",
                             "url": "https://app.example.com"}]},
                        headers=h)
        assert r.status_code == 200, r.text
        assert not seeded.exists()
        assert "progress" not in client.get(_live_url(run_id), headers=h).json()


def test_runs_live_enriches_browser_progress_mid_run(tmp_path, monkeypatch):
    """The Runs centre's /api/runs/live record carries the progress
    while the run is in flight — the poll it already makes."""
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    import backend.api_routes.security_routes as routes

    def slow_fake(mode, actions, profile_dir, **kwargs):
        time.sleep(0.4)
        # Mirror the real driver: write the progress file mid-run.
        path = Path(profile_dir) / "browser.progress.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(PROGRESS), encoding="utf-8")
        time.sleep(0.8)
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com", "title": "Home"}],
            screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", slow_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    f"/api/security/runs/{run_id}/browser",
                    json={"mode": "automation", "actions": [
                        {"action": "navigate", "url": "https://app.example.com"},
                        {"action": "click", "selector": "#menu"}]},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        seen_progress = None
        deadline = time.time() + 6.0
        while time.time() < deadline and thread.is_alive():
            runs_live = poll_client.get("/api/runs/live?active_only=true", headers=h)
            if runs_live.status_code == 200:
                match = [r for r in runs_live.json()["runs"]
                         if r["run_id"] == run_id]
                if match and match[0].get("browser_progress"):
                    seen_progress = match[0]["browser_progress"]
                    break
            time.sleep(0.05)
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert len(outcome) == 1 and outcome[0].status_code == 200, outcome
        assert seen_progress is not None, "runs/live never showed progress"
        assert seen_progress["action"] == "click"
        assert seen_progress["completed"] == 2
        assert seen_progress["total"] == 4
        # After the run, the enrichment is gone with the live flag.
        runs_live = client.get("/api/runs/live?active_only=true", headers=h).json()
        assert all(r["run_id"] != run_id for r in runs_live["runs"])
