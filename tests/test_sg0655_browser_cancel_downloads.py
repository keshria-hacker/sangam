"""SG-0655 download-only cancel + queryable cancelled state (D-BR-5 /
D-BR-6, 2026-12-05 batch).

- Download-only requests now set the live flag, so POST .../browser/cancel
  returns 200 while their fetches run and the fetch loop stops at the
  next boundary with already-saved files kept. After the downloads
  finish the cancel endpoint still 409s.
- A cancelled invocation sets SecurityRun.browser_cancelled, visible on
  run list/detail — the queryable cancelled state the SG-0655 slice
  recorded as needing a column.

All tests use fake drivers / fake fetchers only — no Chromium, no live
hosts. Fixtures copy tests/test_sg0655_browser_cancel.py.
"""
from __future__ import annotations

import asyncio
import io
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

from backend.browser_agent import BrowserResult
from backend.security_guardrails import DOWNLOAD_FETCHERS

PDF_BYTES = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n"
PDF_URL = "https://app.example.com/files/report.pdf"
PDF2_URL = "https://app.example.com/files/other.pdf"
PDF3_URL = "https://app.example.com/files/third.pdf"


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0655d.db")
    monkeypatch.setenv("SANGAM_BROWSER_PROFILE_ROOT", str(tmp_path / "profiles"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app), app


def _auth(client, username="sg0655d_user"):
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


def _browser_url(run_id):
    return f"/api/security/runs/{run_id}/browser"


def _cancel_url(run_id):
    return f"/api/security/runs/{run_id}/browser/cancel"


def _live_url(run_id):
    return f"/api/security/runs/{run_id}/browser/live"


def _slow_pdf_fetch(monkeypatch, delay=0.5):
    """Fake fetcher: each download takes `delay` so a cancel posted
    mid-run lands between fetches."""
    def fake_fetch(url, patterns):
        time.sleep(delay)
        return ({"Content-Type": "application/pdf",
                 "Content-Length": str(len(PDF_BYTES))}, io.BytesIO(PDF_BYTES))

    monkeypatch.setitem(DOWNLOAD_FETCHERS, "download", fake_fetch)


def _wait_live(poll_client, run_id, headers, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        live = poll_client.get(_live_url(run_id), headers=headers)
        if live.status_code == 200 and live.json()["browser_running"]:
            return live.json()
        time.sleep(0.05)
    raise AssertionError("live poll never saw browser_running=true")


def test_download_only_cancel_stops_remaining_downloads(tmp_path, monkeypatch):
    """D-BR-5: a download-only run is in flight (live flag set) and
    cancellable — the fetch loop stops at the next boundary, saved
    files stay saved, the response reports cancelled:true, and the run
    row records browser_cancelled."""
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    _slow_pdf_fetch(monkeypatch, delay=0.5)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    _browser_url(run_id),
                    json={"mode": "automation", "actions": [
                        {"action": "download", "url": PDF_URL},
                        {"action": "download", "url": PDF2_URL},
                        {"action": "download", "url": PDF3_URL}]},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        try:
            _wait_live(poll_client, run_id, h)
            # Wait until the first download lands on disk, then cancel:
            # the loop must stop at the next boundary with the saved
            # file(s) kept and the last download never saved.
            deadline = time.time() + 6.0
            while time.time() < deadline:
                listed = poll_client.get(
                    f"/api/security/runs/{run_id}/downloads", headers=h).json()
                if len(listed["downloads"]) >= 1:
                    break
                time.sleep(0.05)
            else:
                raise AssertionError("no download landed before the deadline")
            # A download-only run is cancellable while in flight now.
            cancel = poll_client.post(_cancel_url(run_id), json={}, headers=h)
            assert cancel.status_code == 200, cancel.text
            assert cancel.json()["cancelled_requested"] is True
        finally:
            thread.join(timeout=10)
        assert not thread.is_alive()
        assert len(outcome) == 1 and not isinstance(outcome[0], Exception), outcome
        assert outcome[0].status_code == 200, outcome[0].text
        body = outcome[0].json()
        assert body["cancelled"] is True
        # A non-empty prefix was saved; the last download never was.
        saved = [d["filename"] for d in body["downloads"]]
        assert 1 <= len(saved) < 3, saved
        assert "third.pdf" not in saved
        # The downloads list agrees with the response (sorted by name).
        listed = client.get(f"/api/security/runs/{run_id}/downloads",
                            headers=h).json()["downloads"]
        assert sorted(d["filename"] for d in listed) == sorted(saved)
        # Durable cancelled state: audit rows + the run column.
        audit = client.get(f"/api/security/runs/{run_id}/audit",
                           headers=h).json()["audit"]
        kinds = [a["action"] for a in audit]
        assert "browser.cancel_requested" in kinds
        assert "browser.cancelled" in kinds
        detail = client.get(f"/api/security/runs/{run_id}", headers=h).json()
        assert detail["browser_cancelled"] is True
        assert detail["status"] == "executed"  # the RUN is never cancelled
        # After the run, cancel is a 409 again.
        assert client.post(_cancel_url(run_id), json={},
                           headers=h).status_code == 409


def test_download_only_without_cancel_saves_all_and_not_cancelled(
        tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    _slow_pdf_fetch(monkeypatch, delay=0.05)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": [
                            {"action": "download", "url": PDF_URL},
                            {"action": "download", "url": PDF2_URL}]},
                        headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["cancelled"] is False
        assert len(r.json()["downloads"]) == 2
        detail = client.get(f"/api/security/runs/{run_id}", headers=h).json()
        assert detail["browser_cancelled"] is False


def test_driver_run_cancel_sets_browser_cancelled_column(tmp_path, monkeypatch):
    """D-BR-6 on the driver branch: a mid-run cancel marks the run row,
    and a completed run leaves it False."""
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    import backend.api_routes.security_routes as routes

    def slow_fake(mode, actions, profile_dir, **kwargs):
        time.sleep(1.0)
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com", "title": "Home"}],
            screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", slow_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        # A fresh run has browser_cancelled False.
        assert client.get(f"/api/security/runs/{run_id}",
                          headers=h).json()["browser_cancelled"] is False
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    _browser_url(run_id),
                    json={"mode": "automation", "actions": [
                        {"action": "navigate", "url": "https://app.example.com"}]},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        try:
            _wait_live(poll_client, run_id, h)
            assert poll_client.post(_cancel_url(run_id), json={},
                                    headers=h).status_code == 200
        finally:
            thread.join(timeout=10)
        assert not thread.is_alive()
        assert outcome[0].status_code == 200, outcome[0].text
        # The fake driver ignores the marker, so the wrapper marks the
        # result cancelled from the flag/marker it reads on return.
        assert outcome[0].json()["cancelled"] is True
        detail = client.get(f"/api/security/runs/{run_id}", headers=h).json()
        assert detail["browser_cancelled"] is True
        # ...and it is visible on the run list too.
        listed = client.get("/api/security/runs", headers=h).json()["runs"]
        match = [r for r in listed if r["id"] == run_id]
        assert match and match[0]["browser_cancelled"] is True
