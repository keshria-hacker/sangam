"""SG-0009 / SG-0010 remaining acceptance (2026-12-03 batch).

Proves the server half of the close-confirm story — what a browser
tab-close cannot cancel — with test-only checks (no backend changes):

- SG-0010, media jobs: a job submitted (202) keeps running server-side
  after the submitting client is gone, is pollable to a terminal state,
  and is readable only by its owner (404 for another account).
- SG-0010, workflow runs: a submitted run completes and persists.
- SG-0010, Teams debate: the stop control ends a running debate with
  a partial transcript and no synthesis.

What this file deliberately does NOT prove (browser half, covered by
tests/e2e/verify_workspace_tabs.py): the close dialog itself, and the
media-job pending marker after submit (frontend, media.js watchJob).
It also documents the batch boundary: there is no media-job cancel
endpoint, and debate jobs are not owner-scoped (see CODEX_PROGRESS.md).
"""
from __future__ import annotations

import asyncio
import os
import secrets
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from unittest.mock import MagicMock, patch


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0009.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="sg0009_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _second_account(client, username="sg0009_reader"):
    """Seed a second account and return its own TestClient.

    Must use the reader's own client: the owner's TestClient jar sends
    the owner's session cookie, and cookie auth wins over the Bearer
    header in get_current_user, so reusing the owner's client would
    authenticate as the owner.
    """
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    credentials = {"username": username, "password": "SecondPass123!"}

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=credentials["username"], password_salt=salt,
                        password_hash=_hash_password(credentials["password"], salt)))
            await db.commit()

    asyncio.run(seed())
    reader = TestClient(client.app)
    login = reader.post("/api/auth/login", json=credentials)
    assert login.status_code == 200, login.text
    reader_headers = {
        "Authorization": f"Bearer {login.json()['access_token']}",
        "X-CSRF-Token": login.json()["csrf_token"],
    }
    return reader, reader_headers


def _poll_media_job(client, job_id, h, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/media-jobs/{job_id}", headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        if body["status"] in ("succeeded", "failed", "awaiting_approval"):
            return body
        time.sleep(0.2)
    raise AssertionError(f"media job {job_id} did not finish in {timeout}s")


def test_media_job_survives_after_submit_and_is_owner_scoped(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    owner = _auth(client)

    fake_att = MagicMock()
    fake_att.id = "aud123"
    fake_att.url = "/api/media/aud123"
    fake_att.mime_type = "audio/wav"

    with patch("backend.feature_flags.is_enabled", return_value=True), \
         patch("backend.voice.synthesize", return_value=(b"RIFFfake", "audio/wav")), \
         patch("backend.api_routes.media_routes.save_media_file", return_value=fake_att):
        r = client.post("/api/media-jobs", json={"kind": "tts", "text": "Hello world"}, headers=owner)
        assert r.status_code == 202, r.text
        job_id = r.json()["id"]
        # The submitting client is gone after the 202; the job must
        # still run to a terminal state and stay readable by its owner.
        job = _poll_media_job(client, job_id, owner)
        assert job["status"] == "succeeded"
        assert job["result"]["media_id"] == "aud123"
        listed = client.get("/api/media-jobs", headers=owner).json()["jobs"]
        assert any(j["id"] == job_id for j in listed)

    # Cross-account: no leak — 404, not 403, and not in the list.
    reader, reader_headers = _second_account(client)
    assert reader.get(f"/api/media-jobs/{job_id}", headers=reader_headers).status_code == 404
    assert all(j["id"] != job_id for j in reader.get("/api/media-jobs", headers=reader_headers).json()["jobs"])
    assert reader.post(f"/api/media-jobs/{job_id}/approve", json={}, headers=reader_headers).status_code == 404

    # Batch boundary: the P1 resilience batch (SG-0429, 2026-12-05) added
    # a media-job cancel endpoint, so "no cancel endpoint" no longer
    # holds. DELETE is still 405 (route exists for other methods, none
    # is delete); cancel on a finished job is 409, and cancel from
    # another account is 404 (same owner gate as approve above).
    assert client.delete(f"/api/media-jobs/{job_id}", headers=owner).status_code in (404, 405)
    assert client.post(f"/api/media-jobs/{job_id}/cancel", json={}, headers=owner).status_code == 409
    assert reader.post(f"/api/media-jobs/{job_id}/cancel", json={}, headers=reader_headers).status_code == 404


_WORKFLOW = {
    "name": "Greet and shout",
    "definition": {
        "nodes": [
            {"id": "greet", "type": "text", "config": {"template": "Hello {{input.name}}"}},
            {"id": "shout", "type": "transform", "config": {"op": "upper"}},
        ],
        "edges": [{"from": "greet", "to": "shout"}],
    },
    "trigger": "manual",
    # Born-off (SAFE-0): a workflow does not run until switched on;
    # the owner creating it here switches it on explicitly.
    "enabled": True,
}


def test_workflow_run_completes_after_submit(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/workflows", json=_WORKFLOW, headers=h)
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    # The run executes in the background (202) and persists; the tab
    # polls the single-run GET for live status, and the run can be
    # paused/cancelled from any surface (see test_workflow_task_controls.py).
    import time as _time

    r = client.post(f"/api/workflows/{wid}/run", json={"input": {"name": "Ada"}}, headers=h)
    assert r.status_code == 202, r.text
    run = r.json()
    assert run["status"] == "running"
    for _ in range(50):
        run = client.get(f"/api/workflows/{wid}/runs/{run['id']}", headers=h).json()
        if run["status"] in ("succeeded", "failed"):
            break
        _time.sleep(0.2)
    assert run["status"] == "succeeded" and run["output"]["shout"] == "HELLO ADA"
    runs = client.get(f"/api/workflows/{wid}/runs", headers=h).json()["runs"]
    assert any(x["id"] == run["id"] and x["status"] == "succeeded" for x in runs)


@pytest.mark.asyncio
async def test_debate_stop_control_ends_a_running_debate(tmp_path, monkeypatch):
    """Debate stop, over the async client.

    The debate job is an asyncio.create_task detached from its 202
    response; under the sync TestClient that task never progresses
    between requests, so this test drives it on the same event loop
    via httpx ASGITransport (Pattern A, as in test_design_ownership.py).
    """
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from httpx import ASGITransport, AsyncClient

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/sg0009-debate.db"
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            creds = {"username": "sg0009_debater", "password": "StrongPass123!"}
            r = await client.post("/api/auth/register", json=creds)
            assert r.status_code == 201, r.text
            csrf = client.cookies.get("sangam_csrf")
            if csrf:
                client.headers["X-CSRF-Token"] = csrf

            async def slow_completer(db, model, user_id=None):
                async def complete(messages):
                    await asyncio.sleep(0.5)
                    return "reply"
                return complete

            monkeypatch.setattr("backend.api_routes.deep_routes._completer", slow_completer)
            # SG-0139 (D-SN-13): debate_run resolves the model at
            # creation and 422s with none configured, so the stop
            # control test seeds a default the same way other route
            # tests do (the patched completer never calls a provider).
            async def _fake_default(db, user_id=None):
                return "ollama::fixture-model"

            monkeypatch.setattr("backend.llm.default_model_id", _fake_default)
            r = await client.post("/api/teams/debate/run",
                                  json={"topic": "Should we ship?", "persona_ids": ["skeptic", "planner"], "rounds": 3})
            assert r.status_code == 202, r.text
            job_id = r.json()["job_id"]
            assert (await client.get(f"/api/teams/debate/jobs/{job_id}")).json()["status"] == "running"
            assert (await client.get("/api/teams/debate/jobs/deb-doesnotexist")).status_code == 404
            assert (await client.post("/api/teams/debate/jobs/deb-doesnotexist/stop")).status_code == 404

            # Stop mid-debate: the stop response echoes the
            # still-running status at that instant; the job only
            # becomes done when the debate loop notices the flag.
            await asyncio.sleep(0.8)
            stop = await client.post(f"/api/teams/debate/jobs/{job_id}/stop")
            assert stop.status_code == 200, stop.text
            assert stop.json()["stopped"] is True

            deadline = time.time() + 10.0
            final = None
            while time.time() < deadline:
                final = (await client.get(f"/api/teams/debate/jobs/{job_id}")).json()
                if final["status"] == "done":
                    break
                await asyncio.sleep(0.2)
            assert final is not None and final["status"] == "done", final
            result = final["result"]
            assert result["stopped"] is True
            # A full 3-round, 2-persona debate would have 6 transcript
            # turns plus a synthesis; stopping early yields a partial
            # transcript and no synthesis.
            assert len(result["transcript"]) < 6
            assert not result.get("synthesis")
    finally:
        await engine.dispose()
