"""SG-0655 user intervention — pause/resume + bounded steering (2026-12-06 batch, D-BR2-4).

Pause means stop-after-current-action HOLDING state, reusing the
cancel flag/marker machinery: POST .../browser/pause (200 while a run
is in flight, 409 when none) sets an in-process flag + an on-disk
pause.requested marker the driver polls at the top of each action
iteration (cancel wins when both are set); the route stores the
remaining validated actions in an in-process paused session, returns
paused:true + the remaining count, and SKIPS profile cleanup so
resume continues in the same profile dir. Resume is
POST .../browser/resume (409 when no paused session): it runs the
remaining actions in the same profile, with optional body actions
validated and APPENDED after the remaining plan — the bounded
interactive steering at a pause boundary (full live mid-run injection
is out of scope and is recorded as the boundary). A combined resumed
list with a consequential action needs a matching review_id (D-BR-2).
Resume with {"abandon": true} drops the session + cleans the profile.
No new DB column: paused is transient (a restart loses the session);
the durable record is the browser.paused audit row.

All tests use fake drivers / fake fetchers and seeded files only — no
Chromium, no live hosts. The fake runners mirror the driver's loop
exactly (they read the cancelFile/pauseFile the wrapper puts in the
payload and break with a marker result). Fixtures copy
tests/test_sg0655_browser_cancel_downloads.py.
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

import pytest  # noqa: E402

from backend.browser_agent import (  # noqa: E402
    BrowserResult,
    clear_browser_pause,
    clear_browser_paused,
    clear_pause_marker,
    create_pause_marker,
    get_browser_paused,
    is_browser_pause_requested,
    pause_marker_exists,
    pause_marker_path,
    request_browser_pause,
    run_browser_actions,
    store_browser_paused,
)
from backend.security_guardrails import DOWNLOAD_FETCHERS  # noqa: E402

PDF_BYTES = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n"
PDF_URL = "https://app.example.com/files/report.pdf"
PDF2_URL = "https://app.example.com/files/other.pdf"
PDF3_URL = "https://app.example.com/files/third.pdf"
ACTIONS = [
    {"action": "navigate", "url": "https://app.example.com"},
    {"action": "click", "selector": "#menu"},
    {"action": "extract", "selector": "h1"},
]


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


def _auth(client, username="sg0655p_user"):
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


def _pause_url(run_id):
    return f"/api/security/runs/{run_id}/browser/pause"


def _resume_url(run_id):
    return f"/api/security/runs/{run_id}/browser/resume"


def _live_url(run_id):
    return f"/api/security/runs/{run_id}/browser/live"


def _wait_live(poll_client, run_id, headers, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        live = poll_client.get(_live_url(run_id), headers=headers)
        if live.status_code == 200 and live.json()["browser_running"]:
            return live.json()
        time.sleep(0.05)
    raise AssertionError("live poll never saw browser_running=true")


def _pausing_fake(mode, actions, profile_dir, **kwargs):
    """Fake driver mirroring the shipped driver's loop: cancel first,
    then pause (cancel wins), then run the action slowly — so a pause
    posted mid-run lands at the next action boundary. Plants browser
    state, as Chromium would, so the tests can prove cleanup is
    skipped while paused and runs on resume completion."""
    profile = Path(profile_dir)
    state = profile / "Default"
    state.mkdir(parents=True, exist_ok=True)
    (state / "Cookies").write_text("session=abc")
    results = []
    for i, action in enumerate(actions):
        if (profile / "cancel.requested").exists():
            return BrowserResult(mode=mode, results=results,
                                 screenshot_paths=[], cancelled=True)
        if (profile / "pause.requested").exists():
            return BrowserResult(mode=mode, results=results,
                                 screenshot_paths=[], paused=True,
                                 paused_index=i)
        time.sleep(0.6)
        results.append({"action": action["action"], "ok": True})
    return BrowserResult(mode=mode, results=results, screenshot_paths=[])


# ------------------------------------------------------- registry + marker

def test_pause_registry_and_marker_helpers(tmp_path):
    run_id = "pause-unit-run"
    clear_browser_pause(run_id)
    assert is_browser_pause_requested(run_id) is False
    request_browser_pause(run_id)
    assert is_browser_pause_requested(run_id) is True
    request_browser_pause(run_id)  # idempotent
    assert is_browser_pause_requested(run_id) is True
    clear_browser_pause(run_id)
    assert is_browser_pause_requested(run_id) is False
    clear_browser_pause(run_id)  # clearing an absent run is a no-op

    profile = tmp_path / "profiles" / run_id
    assert pause_marker_path(profile).name == "pause.requested"
    assert pause_marker_exists(profile) is False
    create_pause_marker(profile)
    assert pause_marker_exists(profile) is True
    assert pause_marker_path(profile).is_file()
    clear_pause_marker(profile)
    assert pause_marker_exists(profile) is False
    clear_pause_marker(profile)  # no-op when absent


def test_paused_session_registry_helpers():
    run_id = "paused-unit-run"
    clear_browser_paused(run_id)
    assert get_browser_paused(run_id) is None
    session = {"mode": "automation",
               "remaining_actions": [{"action": "click", "selector": "#x"}],
               "patterns": ["*.example.com"], "completed": 1, "total": 3}
    store_browser_paused(run_id, session)
    got = get_browser_paused(run_id)
    assert got == session
    # The stored copy is independent of the caller's dict.
    session["remaining_actions"].append({"action": "navigate"})
    assert len(get_browser_paused(run_id)["remaining_actions"]) == 1
    clear_browser_paused(run_id)
    assert get_browser_paused(run_id) is None
    clear_browser_paused(run_id)  # no-op when absent


# ------------------------------------------------------- wrapper

def test_wrapper_marks_paused_from_driver_marker(tmp_path):
    """The wrapper hands the driver its pauseFile and marks the result
    paused with the driver's index — the contract the real driver
    implements by polling that file at the top of each action
    iteration (cancel checked first)."""
    seen_payloads: list[dict] = []

    def mirroring_runner(payload, driver, timeout):
        seen_payloads.append(payload)
        results = []
        for i, action in enumerate(payload["actions"]):
            if Path(payload["cancelFile"]).exists():
                results.append({"action": action["action"], "ok": False,
                                "cancelled": True})
                break
            if Path(payload["pauseFile"]).exists():
                results.append({"action": "paused", "ok": False,
                                "paused": True, "action_index": i})
                break
            results.append({"action": action["action"], "ok": True})
        return {"results": results,
                "paused": any(r.get("paused") for r in results),
                "paused_index": next(
                    (r["action_index"] for r in results if r.get("paused")),
                    None)}

    profile = tmp_path / "profiles" / "pause-wrapper"
    create_pause_marker(profile)
    result = run_browser_actions("automation", ACTIONS, profile,
                                 driver_runner=mirroring_runner,
                                 patterns=["*.example.com"])
    assert seen_payloads[0]["pauseFile"].endswith("pause.requested")
    assert result.paused is True
    assert result.paused_index == 0
    assert result.cancelled is False
    assert result.results[0]["action"] == "paused"


def test_wrapper_derives_paused_index_when_driver_omits_it(tmp_path):
    """A driver that reports paused without an index still yields a
    paused result — the wrapper derives the index as the count of
    completed (non-marker) results."""

    def sparse_runner(payload, driver, timeout):
        return {"results": [
            {"action": "navigate", "ok": True},
            {"action": "paused", "ok": False, "paused": True}],
                "paused": True}

    result = run_browser_actions("automation", ACTIONS, tmp_path / "derive",
                                 driver_runner=sparse_runner,
                                 patterns=["*.example.com"])
    assert result.paused is True
    assert result.paused_index == 1  # one action completed


def test_wrapper_cancel_wins_over_pause(tmp_path):
    """Cancel wins when a driver reports both (defence in depth — the
    real driver checks cancel first and never reports both)."""

    def both_runner(payload, driver, timeout):
        return {"results": [{"action": "paused", "ok": False,
                             "paused": True, "action_index": 0}],
                "cancelled": True, "paused": True, "paused_index": 0}

    result = run_browser_actions("automation", ACTIONS, tmp_path / "both",
                                 driver_runner=both_runner,
                                 patterns=["*.example.com"])
    assert result.cancelled is True
    assert result.paused is False
    assert result.paused_index is None


# ------------------------------------------------------- route: pause/resume

def test_pause_409_when_nothing_in_flight_and_resume_409_when_nothing_paused(
        tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        assert client.post(_pause_url(run_id), json={}, headers=h).status_code == 409
        assert client.post(_resume_url(run_id), json={}, headers=h).status_code == 409


def test_pause_then_resume_runs_only_remaining_actions(tmp_path, monkeypatch):
    """D-BR2-4: pause stops after the current action, holds the
    remainder, skips profile cleanup; resume runs exactly the
    remaining actions in the same profile, then cleanup runs."""
    from fastapi.testclient import TestClient

    import backend.api_routes.security_routes as routes

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    monkeypatch.setattr(routes, "run_browser_actions", _pausing_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    _browser_url(run_id),
                    json={"mode": "automation", "actions": ACTIONS},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        try:
            _wait_live(poll_client, run_id, h)
            pause = poll_client.post(_pause_url(run_id), json={}, headers=h)
            assert pause.status_code == 200, pause.text
            assert pause.json()["pause_requested"] is True
        finally:
            thread.join(timeout=10)
        assert not thread.is_alive()
        assert len(outcome) == 1 and not isinstance(outcome[0], Exception), outcome
        assert outcome[0].status_code == 200, outcome[0].text
        body = outcome[0].json()
        assert body["paused"] is True
        assert body["cancelled"] is False
        assert body["paused_actions_remaining"] == 2
        assert len(body["results"]) == 1  # partial results kept
        # The durable record is the audit row; the live endpoint
        # surfaces the held plan while paused.
        kinds = [a["action"] for a in
                 client.get(f"/api/security/runs/{run_id}/audit",
                            headers=h).json()["audit"]]
        assert "browser.pause_requested" in kinds
        assert "browser.paused" in kinds
        live = client.get(_live_url(run_id), headers=h).json()
        assert live["browser_paused"] is True
        assert live["browser_paused_remaining"] == 2
        # Cleanup was SKIPPED while paused: the planted browser state
        # is still on disk for resume.
        profile_dir = Path(tmp_path / "profiles" / run_id)
        assert (profile_dir / "Default" / "Cookies").exists()

        received: list = []

        def recording_fake(mode, actions, profile_dir, **kwargs):
            received.extend(actions)
            return BrowserResult(
                mode=mode,
                results=[{"action": a["action"], "ok": True} for a in actions],
                screenshot_paths=[])

        monkeypatch.setattr(routes, "run_browser_actions", recording_fake)
        resumed = client.post(_resume_url(run_id), json={}, headers=h)
        assert resumed.status_code == 200, resumed.text
        resumed_body = resumed.json()
        assert resumed_body["resumed"] is True
        assert resumed_body["paused"] is False
        assert resumed_body["cancelled"] is False
        # Only the remaining actions ran — the completed navigate did
        # not run again.
        assert received == ACTIONS[1:]
        assert [r["action"] for r in resumed_body["results"]] == ["click", "extract"]
        # Cleanup ran on resume completion: the planted state is gone.
        assert not (profile_dir / "Default").exists()
        # The session is consumed: a second resume is a 409.
        assert client.post(_resume_url(run_id), json={},
                           headers=h).status_code == 409


def test_cancel_wins_over_pause(tmp_path, monkeypatch):
    """D-BR2-4: when both pause and cancel are requested mid-run, the
    run is cancelled (not paused) and holds no paused session."""
    from fastapi.testclient import TestClient

    import backend.api_routes.security_routes as routes

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    monkeypatch.setattr(routes, "run_browser_actions", _pausing_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    _browser_url(run_id),
                    json={"mode": "automation", "actions": ACTIONS},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        try:
            _wait_live(poll_client, run_id, h)
            assert poll_client.post(_pause_url(run_id), json={},
                                    headers=h).status_code == 200
            assert poll_client.post(f"/api/security/runs/{run_id}/browser/cancel",
                                    json={}, headers=h).status_code == 200
        finally:
            thread.join(timeout=10)
        assert outcome[0].status_code == 200, outcome[0].text
        assert outcome[0].json()["cancelled"] is True
        assert outcome[0].json()["paused"] is False
        assert client.post(_resume_url(run_id), json={},
                           headers=h).status_code == 409


def _slow_pdf_fetch(monkeypatch, delay=0.5):
    def fake_fetch(url, patterns):
        time.sleep(delay)
        return ({"Content-Type": "application/pdf",
                 "Content-Length": str(len(PDF_BYTES))}, io.BytesIO(PDF_BYTES))

    monkeypatch.setitem(DOWNLOAD_FETCHERS, "download", fake_fetch)


def test_pause_during_downloads_then_resume_fetches_rest(tmp_path, monkeypatch):
    """D-BR2-4: a pause during the download phase stops the fetch loop
    and holds the unfetched downloads; resume fetches exactly those."""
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
            deadline = time.time() + 6.0
            while time.time() < deadline:
                listed = poll_client.get(
                    f"/api/security/runs/{run_id}/downloads", headers=h).json()
                if len(listed["downloads"]) >= 1:
                    break
                time.sleep(0.05)
            else:
                raise AssertionError("no download landed before the deadline")
            pause = poll_client.post(_pause_url(run_id), json={}, headers=h)
            assert pause.status_code == 200, pause.text
        finally:
            thread.join(timeout=10)
        assert not thread.is_alive()
        assert outcome[0].status_code == 200, outcome[0].text
        body = outcome[0].json()
        assert body["paused"] is True
        saved = [d["filename"] for d in body["downloads"]]
        assert 1 <= len(saved) < 3, saved
        assert body["paused_actions_remaining"] == 3 - len(saved)
        resumed = client.post(_resume_url(run_id), json={}, headers=h)
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["paused"] is False
        rest = [d["filename"] for d in resumed.json()["downloads"]]
        assert len(rest) == 3 - len(saved)
        listed = client.get(f"/api/security/runs/{run_id}/downloads",
                            headers=h).json()["downloads"]
        assert len(listed) == 3


def test_resume_abandon_clears_session_and_cleans_profile(tmp_path, monkeypatch):
    """D-BR2-4: abandoning a paused run drops the session, cleans the
    profile, and audits the abandon — the remaining actions never run."""
    from fastapi.testclient import TestClient

    import backend.api_routes.security_routes as routes

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    monkeypatch.setattr(routes, "run_browser_actions", _pausing_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    _browser_url(run_id),
                    json={"mode": "automation", "actions": ACTIONS},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        try:
            _wait_live(poll_client, run_id, h)
            assert poll_client.post(_pause_url(run_id), json={},
                                    headers=h).status_code == 200
        finally:
            thread.join(timeout=10)
        assert outcome[0].json()["paused"] is True
        profile_dir = Path(tmp_path / "profiles" / run_id)
        assert (profile_dir / "Default" / "Cookies").exists()
        abandoned = client.post(_resume_url(run_id),
                                json={"abandon": True}, headers=h)
        assert abandoned.status_code == 200, abandoned.text
        assert abandoned.json()["abandoned"] is True
        assert not (profile_dir / "Default").exists()
        kinds = [a["action"] for a in
                 client.get(f"/api/security/runs/{run_id}/audit",
                            headers=h).json()["audit"]]
        assert "browser.pause_abandoned" in kinds
        assert client.post(_resume_url(run_id), json={},
                           headers=h).status_code == 409


def test_resume_queues_actions_after_remaining(tmp_path, monkeypatch):
    """D-BR2-4 (bounded steering): actions queued on resume run AFTER
    the remaining paused plan, never before it and never mid-run."""
    from fastapi.testclient import TestClient

    import backend.api_routes.security_routes as routes

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    monkeypatch.setattr(routes, "run_browser_actions", _pausing_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    _browser_url(run_id),
                    json={"mode": "automation", "actions": ACTIONS},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        try:
            _wait_live(poll_client, run_id, h)
            assert poll_client.post(_pause_url(run_id), json={},
                                    headers=h).status_code == 200
        finally:
            thread.join(timeout=10)
        assert outcome[0].json()["paused"] is True

        received: list = []

        def recording_fake(mode, actions, profile_dir, **kwargs):
            received.extend(actions)
            return BrowserResult(
                mode=mode,
                results=[{"action": a["action"], "ok": True} for a in actions],
                screenshot_paths=[])

        monkeypatch.setattr(routes, "run_browser_actions", recording_fake)
        queued = {"action": "navigate", "url": "https://app.example.com/next"}
        resumed = client.post(_resume_url(run_id),
                              json={"actions": [queued]}, headers=h)
        assert resumed.status_code == 200, resumed.text
        assert received == ACTIONS[1:] + [queued]


def test_resume_with_consequential_combined_list_needs_review(
        tmp_path, monkeypatch):
    """D-BR2-4: a resumed list containing a consequential action needs
    a matching review for the COMBINED list (remaining + queued),
    else 403 before anything runs."""
    from fastapi.testclient import TestClient

    import backend.api_routes.security_routes as routes

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    monkeypatch.setattr(routes, "run_browser_actions", _pausing_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        actions = [
            {"action": "navigate", "url": "https://app.example.com/form"},
            {"action": "type", "selector": "#name", "text": "Ada"},
            {"action": "submit", "selector": "#go", "purpose": "form"},
        ]
        review = client.post(
            f"/api/security/runs/{run_id}/browser/review",
            json={"mode": "automation", "actions": actions}, headers=h)
        assert review.status_code == 200, review.text
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    _browser_url(run_id),
                    json={"mode": "automation", "actions": actions,
                          "review_id": review.json()["review_id"]},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        try:
            _wait_live(poll_client, run_id, h)
            assert poll_client.post(_pause_url(run_id), json={},
                                    headers=h).status_code == 200
        finally:
            thread.join(timeout=10)
        assert outcome[0].status_code == 200, outcome[0].text
        assert outcome[0].json()["paused"] is True
        assert outcome[0].json()["paused_actions_remaining"] == 2
        # No review for the combined (remaining) list yet: 403.
        assert client.post(_resume_url(run_id), json={},
                           headers=h).status_code == 403
        # Review the remaining list, then resume with its review_id.
        remaining = actions[1:]
        review2 = client.post(
            f"/api/security/runs/{run_id}/browser/review",
            json={"mode": "automation", "actions": remaining}, headers=h)
        assert review2.status_code == 200, review2.text
        resumed = client.post(
            _resume_url(run_id),
            json={"review_id": review2.json()["review_id"]}, headers=h)
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["paused"] is False


def test_fresh_browser_post_supersedes_paused_session(tmp_path, monkeypatch):
    """D-BR2-4: a fresh browser POST on a run with a paused session
    supersedes it (a later POST is a new list, not a resume) and the
    supersede is audited; the old plan can no longer resume."""
    from fastapi.testclient import TestClient

    import backend.api_routes.security_routes as routes

    client, app = _api_client(tmp_path, monkeypatch)
    poll_client = TestClient(app)
    monkeypatch.setattr(routes, "run_browser_actions", _pausing_fake)
    with client, poll_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        outcome: list = []

        def _post():
            try:
                outcome.append(client.post(
                    _browser_url(run_id),
                    json={"mode": "automation", "actions": ACTIONS},
                    headers=h))
            except Exception as exc:  # noqa: BLE001 — surface thread errors
                outcome.append(exc)

        thread = threading.Thread(target=_post, daemon=True)
        thread.start()
        try:
            _wait_live(poll_client, run_id, h)
            assert poll_client.post(_pause_url(run_id), json={},
                                    headers=h).status_code == 200
        finally:
            thread.join(timeout=10)
        assert outcome[0].json()["paused"] is True

        def fast_fake(mode, actions, profile_dir, **kwargs):
            return BrowserResult(
                mode=mode,
                results=[{"action": a["action"], "ok": True} for a in actions],
                screenshot_paths=[])

        monkeypatch.setattr(routes, "run_browser_actions", fast_fake)
        fresh = client.post(
            _browser_url(run_id),
            json={"mode": "automation",
                  "actions": [{"action": "navigate",
                               "url": "https://app.example.com"}]},
            headers=h)
        assert fresh.status_code == 200, fresh.text
        assert fresh.json()["paused"] is False
        kinds = [a["action"] for a in
                 client.get(f"/api/security/runs/{run_id}/audit",
                            headers=h).json()["audit"]]
        assert "browser.pause_abandoned" in kinds
        assert client.post(_resume_url(run_id), json={},
                           headers=h).status_code == 409


def test_pause_and_resume_are_owner_checked(tmp_path, monkeypatch):
    """Pause/resume on another account's run are 404 (via _get_run),
    unauthenticated 401 — like cancel. The second user is created in
    the DB directly and authed on a separate client: a second login
    on the owner's client would lose to its session cookie."""
    import secrets

    from fastapi.testclient import TestClient

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _insert_other():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="sg0655p_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    client, app = _api_client(tmp_path, monkeypatch)
    other_client = TestClient(app)
    anon_client = TestClient(app)  # never logs in: no cookie, no Bearer
    with client, other_client, anon_client:
        h = _auth(client)
        run_id = _make_run(client, h)
        asyncio.run(_insert_other())
        h2 = _auth(other_client, username="sg0655p_other")
        assert other_client.post(_pause_url(run_id), json={}, headers=h2).status_code == 404
        assert other_client.post(_resume_url(run_id), json={}, headers=h2).status_code == 404
        assert anon_client.post(_pause_url(run_id), json={}).status_code == 401
        assert anon_client.post(_resume_url(run_id), json={}).status_code == 401
