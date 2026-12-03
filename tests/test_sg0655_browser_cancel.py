"""SG-0655 user intervention / cancel during a browser run (2026-12-03 batch).

Cancel means stop after the current action, keep partial results and
screenshots, and report cancelled:true — the RUN is never cancelled
(run.status stays "executed"; a later browser POST is a new action
list, not a resume). Two homes for the flag: an in-process registry in
browser_agent.py (same lock pattern as the SG-0654 live registry) and
an on-disk marker (<profile_root>/<run.id>/cancel.requested) that the
Node driver polls at the top of each action iteration. No kill path,
no signal handling: killing the driver would lose in-memory results
and risk an orphaned Chromium / locked profile.

Contract, decided for this slice:
- POST /security/runs/{run_id}/browser/cancel returns 200
  {cancelled_requested: true} while a browser run is in flight
  (idempotent on repeat), and 409 when none is in flight (finished
  runs, download-only requests, pending runs). Another account gets
  404, unauthenticated gets 401 (via _get_run, as for live).
- A cancel that arrives after the driver has returned is a 409, not
  a cancelled response for a completed run: the route captures the
  cancel state synchronously after the driver returns, with no await
  before the finally clears the live entry.
- Durable cancelled state is audit rows (browser.cancel_requested /
  browser.cancelled) + the response field; there is no new
  SecurityRun column (recorded gap).

All tests use fake drivers / fake fetchers and seeded files only — no
Chromium, no live hosts. The real driver cannot run in this checkout
(no node_modules / playwright-core installed), so the marker-break
contract is proven at the run_browser_actions level with a fake
runner that mirrors the driver's loop exactly (reads the cancelFile
the wrapper puts in the payload, breaks with a cancelled marker
result), and the driver file itself is syntax-checked with
node --check. Fixtures copy tests/test_sg0654_browser_live_view.py
(_api_client with a tmp_path DB, _auth with Bearer + CSRF, second
user for cross-account checks, fresh never-logged-in client for 401s).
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
    cancel_marker_exists,
    cancel_marker_path,
    clear_browser_cancel,
    clear_browser_live,
    clear_cancel_marker,
    create_cancel_marker,
    get_browser_live,
    is_browser_cancel_requested,
    request_browser_cancel,
    run_browser_actions,
    set_browser_live,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
PDF_URL = "https://app.example.com/files/report.pdf"
PDF2_URL = "https://app.example.com/files/other.pdf"
PDF3_URL = "https://app.example.com/files/third.pdf"
PDF_BYTES = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n"


# ------------------------------------------------------- registry + marker

def test_cancel_registry_and_marker_helpers(tmp_path):
    run_id = "cancel-unit-run"
    clear_browser_cancel(run_id)
    assert is_browser_cancel_requested(run_id) is False
    request_browser_cancel(run_id)
    assert is_browser_cancel_requested(run_id) is True
    # Requesting twice is idempotent.
    request_browser_cancel(run_id)
    assert is_browser_cancel_requested(run_id) is True
    clear_browser_cancel(run_id)
    assert is_browser_cancel_requested(run_id) is False
    clear_browser_cancel(run_id)  # clearing an absent run is a no-op

    profile = tmp_path / "profiles" / run_id
    assert cancel_marker_path(profile).name == "cancel.requested"
    assert cancel_marker_exists(profile) is False
    create_cancel_marker(profile)
    assert cancel_marker_exists(profile) is True
    assert cancel_marker_path(profile).is_file()
    clear_cancel_marker(profile)
    assert cancel_marker_exists(profile) is False
    clear_cancel_marker(profile)  # no-op when absent


def test_run_browser_actions_marks_cancelled_from_marker(tmp_path):
    """The wrapper hands the driver its cancelFile and marks the
    result cancelled when the marker appears — the contract the real
    driver (browser_driver.mjs) implements by polling that file at
    the top of each action iteration. The fake runner below mirrors
    the driver's loop exactly."""
    seen_payloads: list[dict] = []

    def mirroring_runner(payload, driver, timeout):
        seen_payloads.append(payload)
        results = []
        for action in payload["actions"]:
            if Path(payload["cancelFile"]).exists():
                results.append({"action": action["action"], "ok": False,
                                "cancelled": True,
                                "error": "browser run cancelled"})
                break
            results.append({"action": action["action"], "ok": True})
        return {"results": results,
                "cancelled": any(r.get("cancelled") for r in results)}

    profile = tmp_path / "profiles" / "wrapper-run"
    actions = [{"action": "navigate", "url": "https://app.example.com"},
               {"action": "extract"},
               {"action": "screenshot"}]
    # No marker: the whole list runs, cancelled is False.
    result = run_browser_actions("automation", actions, profile,
                                 driver_runner=mirroring_runner)
    assert result.cancelled is False
    assert [r["action"] for r in result.results] == ["navigate", "extract", "screenshot"]
    assert seen_payloads[0]["cancelFile"] == str(profile / "cancel.requested")
    # Marker present before the run: the loop breaks on the first
    # action with a cancelled marker result.
    create_cancel_marker(profile)
    try:
        result = run_browser_actions("automation", actions, profile,
                                     driver_runner=mirroring_runner)
    finally:
        clear_cancel_marker(profile)
    assert result.cancelled is True
    assert len(result.results) == 1
    assert result.results[0]["cancelled"] is True
    assert result.results[0]["ok"] is False


def test_run_browser_actions_cancelled_from_marker_file_alone(tmp_path):
    """A driver that ignores the file still yields a cancelled result
    when the marker appears while it runs — the wrapper checks the
    file itself after the runner returns."""
    def oblivious_runner(payload, driver, timeout):
        time.sleep(0.05)
        return {"results": [{"action": "navigate", "ok": True},
                            {"action": "extract", "ok": True}]}

    profile = tmp_path / "profiles" / "oblivious-run"
    create_cancel_marker(profile)
    try:
        result = run_browser_actions(
            "automation",
            [{"action": "navigate", "url": "https://app.example.com"},
             {"action": "extract"}],
            profile, driver_runner=oblivious_runner)
    finally:
        clear_cancel_marker(profile)
    assert result.cancelled is True
    assert len(result.results) == 2  # partial results are kept


# ------------------------------------------------------------ route level

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0655.db")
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
            db.add(User(username="sg0655_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_insert())


def _auth(client, username="sg0655_user"):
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


def _cancel_url(run_id):
    return f"/api/security/runs/{run_id}/browser/cancel"


def _live_url(run_id):
    return f"/api/security/runs/{run_id}/browser/live"


def _cancelling_fake(mode, actions, profile_dir, **kwargs):
    """Fake driver mirroring the real driver's cancel contract: poll
    the on-disk marker before each action, break with a cancelled
    marker result when it appears, keep earlier results, and write a
    screenshot to disk for screenshot actions already done."""
    profile = Path(profile_dir)
    results = []
    screenshots = []
    for action in actions:
        if (profile / "cancel.requested").exists():
            results.append({"action": action["action"], "ok": False,
                            "cancelled": True,
                            "error": "browser run cancelled"})
            break
        # The sleep is long on purpose: the cancel POST + live
        # polls in the concurrent tests must land while the fake
        # is still mid-run, with margin for a slow test loop.
        time.sleep(0.5)
        if action["action"] == "screenshot":
            shots = profile / "screenshots"
            shots.mkdir(parents=True, exist_ok=True)
            shot = shots / "mid.png"
            shot.write_bytes(PNG_BYTES)
            screenshots.append(str(shot))
            results.append({"action": "screenshot", "ok": True,
                            "screenshot": str(shot)})
        else:
            results.append({"action": action["action"], "ok": True,
                            "url": "https://app.example.com",
                            "title": "Home"} if action["action"] == "navigate"
                           else {"action": action["action"], "ok": True})
    return BrowserResult(mode=mode, results=results,
                         screenshot_paths=screenshots,
                         cancelled=any(r.get("cancelled") for r in results))


def _post_browser_in_thread(client, run_id, headers, actions, mode="automation"):
    outcome: list = []

    def _post():
        try:
            outcome.append(client.post(
                f"/api/security/runs/{run_id}/browser",
                json={"mode": mode, "actions": actions}, headers=headers))
        except Exception as exc:  # noqa: BLE001 — surface thread errors
            outcome.append(exc)

    thread = threading.Thread(target=_post, daemon=True)
    thread.start()
    return thread, outcome


def _wait_live(poll_client, run_id, headers, timeout=6.0):
    """Wait until the live endpoint reports the run in flight."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        live = poll_client.get(_live_url(run_id), headers=headers)
        if live.status_code == 200 and live.json()["browser_running"]:
            return live.json()
        time.sleep(0.05)
    raise AssertionError("live poll never saw browser_running=true")


def test_owner_can_cancel_live_run_mid_run(tmp_path, monkeypatch):
    """Mid-run cancel stops further actions, keeps partial results
    and the mid-run screenshot, and reports cancelled:true — while
    the run itself stays executed."""
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    import backend.api_routes.security_routes as routes

    monkeypatch.setattr(routes, "run_browser_actions", _cancelling_fake)
    actions = [{"action": "screenshot"},
               {"action": "navigate", "url": "https://app.example.com"},
               {"action": "extract"},
               {"action": "screenshot"}]
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h, mode="security-test")
        # Do NOT log the poll client in separately: a second login
        # invalidates the first client's session (the SG-0654 lesson).
        thread, outcome = _post_browser_in_thread(
            client, run_id, h, actions, mode="security-test")
        try:
            _wait_live(poll_client, run_id, h)
            # Live endpoint: no cancel requested yet.
            assert poll_client.get(_live_url(run_id), headers=h).json()["cancel_requested"] is False
            r = poll_client.post(_cancel_url(run_id), headers=h)
            assert r.status_code == 200, r.text
            assert r.json() == {"run_id": run_id, "cancelled_requested": True,
                                "browser_running": True}
            # Idempotent on repeat cancel while still in flight.
            again = poll_client.post(_cancel_url(run_id), headers=h)
            assert again.status_code == 200, again.text
            assert again.json()["cancelled_requested"] is True
            # The live endpoint and runs/live now expose the request
            # while the driver finishes its current action.
            live = poll_client.get(_live_url(run_id), headers=h).json()
            assert live["browser_running"] is True
            assert live["cancel_requested"] is True
            runs_live = poll_client.get("/api/runs/live?active_only=true",
                                        headers=h).json()
            match = [x for x in runs_live["runs"] if x["run_id"] == run_id]
            assert len(match) == 1
            assert match[0]["browser_running"] is True
            assert match[0]["browser_cancel_requested"] is True
        finally:
            thread.join(timeout=10)
        assert not thread.is_alive()
        assert len(outcome) == 1 and not isinstance(outcome[0], Exception), outcome
        assert outcome[0].status_code == 200, outcome[0].text
        body = outcome[0].json()
        assert body["cancelled"] is True
        # Fewer results than actions: later actions never ran.
        assert 1 <= len(body["results"]) < len(actions)
        assert all(r.get("ok") for r in body["results"][:-1])
        assert body["results"][-1]["cancelled"] is True
        assert body["results"][-1]["ok"] is False
        # The mid-run screenshot survived.
        assert len(body["screenshot_paths"]) == 1
        assert body["screenshot_paths"][0].endswith("mid.png")
        assert (tmp_path / "profiles" / run_id / "screenshots" / "mid.png").is_file()
        assert body["downloads"] == []
        assert body["barrier"] is None
        assert body["stopped"] is False
        # The run itself is NOT cancelled: still executed.
        assert client.get(f"/api/security/runs/{run_id}", headers=h).json()["status"] == "executed"
        # After the run returns, the flag clears and the live
        # endpoint drops cancel_requested entirely.
        after = client.get(_live_url(run_id), headers=h).json()
        assert after["browser_running"] is False
        assert "cancel_requested" not in after
        assert [s["filename"] for s in after["screenshots"]] == ["mid.png"]
        # Durable cancelled state: the audit trail.
        audit = client.get(f"/api/security/runs/{run_id}/audit", headers=h).json()["audit"]
        kinds = [row["action"] for row in audit]
        assert "browser.cancel_requested" in kinds
        assert "browser.cancelled" in kinds
        # The cancel flag / marker are cleared for the next run.
        assert is_browser_cancel_requested(run_id) is False
        assert get_browser_live(run_id) is None
        assert cancel_marker_exists(tmp_path / "profiles" / run_id) is False


def test_cancel_other_account_404_unauthenticated_401(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    other_client = TestClient(app)
    anon_client = TestClient(app)  # never logs in: no cookie, no Bearer
    # Poll with a third, never-logged-in client carrying the owner's
    # Bearer headers: other_client's session cookie would win over
    # the Bearer token and its live poll would 404 (SG-0652 lesson).
    poll_client = TestClient(app)
    import backend.api_routes.security_routes as routes

    monkeypatch.setattr(routes, "run_browser_actions", _cancelling_fake)
    with client, other_client, poll_client:
        h_owner = _auth(client, "sg0655_owner")
        _create_second_user()
        h_other = _auth(other_client, "sg0655_other")
        run_id = _make_run(client, h_owner, mode="security-test")
        actions = [{"action": "navigate", "url": "https://app.example.com"},
                   {"action": "extract"},
                   {"action": "extract"}]
        thread, outcome = _post_browser_in_thread(
            client, run_id, h_owner, actions, mode="security-test")
        try:
            _wait_live(poll_client, run_id, h_owner)
            assert other_client.post(_cancel_url(run_id), headers=h_other).status_code == 404
            assert anon_client.post(_cancel_url(run_id)).status_code == 401
            # The owner can still cancel afterwards.
            assert client.post(_cancel_url(run_id), headers=h_owner).status_code == 200
        finally:
            thread.join(timeout=10)
        assert not thread.is_alive()
        assert outcome[0].status_code == 200
        assert outcome[0].json()["cancelled"] is True


def test_cancel_when_nothing_running_409(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        # Executed run, no browser run in flight: 409, not a silent no-op.
        r = client.post(_cancel_url(run_id), headers=h)
        assert r.status_code == 409, r.text
        # Unknown run: 404 (via _get_run, as for live).
        assert client.post(_cancel_url("no-such-run"), headers=h).status_code == 404
        # Pending (unapproved) run: also 409 — nothing is in flight.
        client.post("/api/security/allowlist", json={"host_pattern": "*.example.com"},
                    headers=h)
        pending = client.post("/api/security/runs",
                              json={"target": "https://app.example.com",
                                    "tool_class": "recon",
                                    "browser_automation_approved": True},
                              headers=h)
        assert pending.status_code == 201, pending.text
        pending_id = pending.json()["id"]
        assert client.post(_cancel_url(pending_id), headers=h).status_code == 409


def test_cancel_after_driver_returns_is_409(tmp_path, monkeypatch):
    """A cancel that arrives after the driver has returned is a 409,
    not a cancelled response for a completed run."""
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    def fast_fake(mode, actions, profile_dir, **kwargs):
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com", "title": "Home"}],
            screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", fast_fake)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate", "url": "https://app.example.com"}]},
                        headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["cancelled"] is False
        assert client.post(_cancel_url(run_id), headers=h).status_code == 409


def test_cancel_during_downloads_skips_driver_keeps_saved(tmp_path, monkeypatch):
    """Cancel during the download phase stops later downloads and
    skips the driver entirely (pre-start cancel); files already
    saved stay saved."""
    from backend.security_guardrails import DOWNLOAD_FETCHERS

    client, app = _api_client(tmp_path, monkeypatch)
    from fastapi.testclient import TestClient

    poll_client = TestClient(app)

    def slow_fetch(url, patterns):
        time.sleep(0.5)
        return ({"content-type": "application/pdf",
                 "content-length": str(len(PDF_BYTES))}, io.BytesIO(PDF_BYTES))

    monkeypatch.setitem(DOWNLOAD_FETCHERS, "download", slow_fetch)
    import backend.api_routes.security_routes as routes

    driver_calls: list = []

    def recording_fake(mode, actions, profile_dir, **kwargs):
        driver_calls.append(actions)
        return BrowserResult(mode=mode, results=[], screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", recording_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        actions = [{"action": "download", "url": PDF_URL},
                   {"action": "download", "url": PDF2_URL},
                   {"action": "download", "url": PDF3_URL},
                   {"action": "navigate", "url": "https://app.example.com"}]
        thread, outcome = _post_browser_in_thread(client, run_id, h, actions)
        try:
            _wait_live(poll_client, run_id, h)
            r = poll_client.post(_cancel_url(run_id), headers=h)
            assert r.status_code == 200, r.text
            assert r.json()["cancelled_requested"] is True
        finally:
            thread.join(timeout=10)
        assert not thread.is_alive()
        assert len(outcome) == 1 and not isinstance(outcome[0], Exception), outcome
        assert outcome[0].status_code == 200, outcome[0].text
        body = outcome[0].json()
        assert body["cancelled"] is True
        # The driver never ran. How many downloads were saved before
        # the cancel was observed depends on which fetch boundary the
        # cancel landed on (the poll timing), so assert the
        # deterministic properties: a non-empty prefix was saved, the
        # last download never was, and saved files stay saved.
        assert driver_calls == []
        assert body["results"] == []
        saved = [d["filename"] for d in body["downloads"]]
        assert saved == ["report.pdf", "other.pdf"][:len(saved)]
        assert len(saved) >= 1
        assert "third.pdf" not in saved
        listed = client.get(f"/api/security/runs/{run_id}/downloads", headers=h)
        assert [d["filename"] for d in listed.json()["downloads"]] == saved
        audit = client.get(f"/api/security/runs/{run_id}/audit", headers=h).json()["audit"]
        kinds = [row["action"] for row in audit]
        assert "browser.download_saved" in kinds
        assert "browser.cancelled" in kinds


def test_cancelled_run_cannot_resume_fresh_post_is_new_list(tmp_path, monkeypatch):
    """A cancelled invocation cannot resume: a second browser POST
    after the cancel runs its own action list only, with the cancel
    flag cleared, and reports cancelled:false."""
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    import backend.api_routes.security_routes as routes

    monkeypatch.setattr(routes, "run_browser_actions", _cancelling_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h, mode="security-test")
        actions = [{"action": "navigate", "url": "https://app.example.com"},
                   {"action": "extract"},
                   {"action": "extract"}]
        thread, outcome = _post_browser_in_thread(
            client, run_id, h, actions, mode="security-test")
        try:
            _wait_live(poll_client, run_id, h)
            assert poll_client.post(_cancel_url(run_id), headers=h).status_code == 200
        finally:
            thread.join(timeout=10)
        assert outcome[0].status_code == 200
        assert outcome[0].json()["cancelled"] is True
        # A fresh POST is a NEW action list, not a resume: it runs
        # its own actions only, with no cancel state leaking over.
        fresh_actions = [{"action": "extract"},
                         {"action": "screenshot"}]
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "security-test", "actions": fresh_actions},
                        headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["cancelled"] is False
        assert [x["action"] for x in body["results"]] == ["extract", "screenshot"]
        assert body["results"][0].get("ok") is True
        # And a cancel now that nothing is running is a 409.
        assert client.post(_cancel_url(run_id), headers=h).status_code == 409


def test_no_cancel_completes_normally(tmp_path, monkeypatch):
    """Regression guard: without a cancel request the run completes
    normally and reports cancelled:false; the response shape gains
    only the new "cancelled" key."""
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    def full_fake(mode, actions, profile_dir, **kwargs):
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com", "title": "Home"},
            {"action": "extract", "ok": True, "text": "hello"}],
            screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", full_fake)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate", "url": "https://app.example.com"},
                            {"action": "extract"}]},
                        headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["cancelled"] is False
        assert len(body["results"]) == 2
        assert body["barrier"] is None
        assert body["stopped"] is False
        audit = client.get(f"/api/security/runs/{run_id}/audit", headers=h).json()["audit"]
        kinds = [row["action"] for row in audit]
        assert "browser.cancelled" not in kinds
        assert "browser.cancel_requested" not in kinds


def test_live_cancel_requested_flag_only_while_in_flight(tmp_path, monkeypatch):
    """cancel_requested appears on the live payload only while a run
    is in flight (the not-running shape is asserted exactly by the
    SG-0654 tests and must not change)."""
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        # Not running: no cancel_requested key at all.
        body = client.get(_live_url(run_id), headers=h).json()
        assert "cancel_requested" not in body
        assert body["browser_running"] is False
        # In flight, no cancel: False. After requesting: True.
        set_browser_live(run_id, "automation")
        try:
            body = client.get(_live_url(run_id), headers=h).json()
            assert body["browser_running"] is True
            assert body["cancel_requested"] is False
            request_browser_cancel(run_id)
            body = client.get(_live_url(run_id), headers=h).json()
            assert body["cancel_requested"] is True
        finally:
            clear_browser_live(run_id)
            clear_browser_cancel(run_id)
        # Marker alone (no in-process flag) also reports True while
        # in flight — the driver's view of the flag.
        set_browser_live(run_id, "automation")
        try:
            create_cancel_marker(tmp_path / "profiles" / run_id)
            try:
                body = client.get(_live_url(run_id), headers=h).json()
                assert body["cancel_requested"] is True
            finally:
                clear_cancel_marker(tmp_path / "profiles" / run_id)
        finally:
            clear_browser_live(run_id)


def test_runs_live_enriches_cancel_requested(tmp_path, monkeypatch):
    """GET /api/runs/live?active_only=true carries
    browser_cancel_requested for an in-flight run."""
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h, mode="security-test")
        set_browser_live(run_id, "security-test")
        try:
            runs_live = client.get("/api/runs/live?active_only=true",
                                   headers=h).json()
            match = [x for x in runs_live["runs"] if x["run_id"] == run_id]
            assert len(match) == 1
            assert match[0]["browser_running"] is True
            assert match[0]["browser_cancel_requested"] is False
            request_browser_cancel(run_id)
            runs_live = client.get("/api/runs/live?active_only=true",
                                   headers=h).json()
            match = [x for x in runs_live["runs"] if x["run_id"] == run_id]
            assert match[0]["browser_cancel_requested"] is True
        finally:
            clear_browser_live(run_id)
            clear_browser_cancel(run_id)


def test_failed_driver_clears_live_and_cancel_state(tmp_path, monkeypatch):
    """A failing driver still clears the live flag and any cancel
    state, so a later run starts clean."""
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
        assert is_browser_cancel_requested(run_id) is False
        assert cancel_marker_exists(tmp_path / "profiles" / run_id) is False
        assert client.get(_live_url(run_id), headers=h).json()["browser_running"] is False
