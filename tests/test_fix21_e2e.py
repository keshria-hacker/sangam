"""FIX21-E2E pins: customer E2E round 21.

Evidence: tests/e2e/probe_fix21_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model, 25 checks: welcome/account/login,
single-owner refusal, chat/document/workflow/automation lifecycles,
image/audio/voice no-engine honesty, telling reminder, undo, QR
pairing honest states, data export/import restore, no-AI life,
knowledge delete, share snapshot revoke, PAT revoke, file
round-trip, duplicate independence, chat export/import dedupe,
mobile filled, forgot/reset single-use, real-model stream/Thinking)
and docs/planning/fix21/FIX21-E2E.md. No product defect was found
in these journeys; these pins lock the customer invariants the
probe verified so a later round cannot silently break them.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import asyncio

    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/fix21.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="fix21_e2e_user", password="StrongPass123!"):
    creds = {"username": username, "password": password}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code in (200, 201) else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_single_owner_second_register_refused_plainly(tmp_path, monkeypatch):
    """J04: Sangam is single-owner; a second register is a plain
    403 and unauthenticated callers see none of the owner's work."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    doc = client.post("/api/artifacts", headers=headers, json={
        "title": "Private fix21", "type": "doc", "content": "mine"})
    assert doc.status_code == 201, doc.text
    second = client.post("/api/auth/register", json={
        "username": "someone_else", "password": "StrongPass456!"})
    assert second.status_code == 403
    assert "already exists" in second.text
    client.cookies.clear()  # drop the register session cookie
    assert client.get("/api/artifacts").status_code in (401, 403)
    assert "Private fix21" not in client.get("/api/artifacts").text


def test_forgot_reset_token_single_use_and_revokes_session(
        tmp_path, monkeypatch):
    """J15: reset token works once, reuse is refused, the old
    password dies and the pre-reset session is revoked."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    forgot = client.post("/api/auth/forgot-password",
                         json={"username": "fix21_e2e_user"})
    assert forgot.status_code == 200, forgot.text
    token = forgot.json().get("reset_token")
    assert token, forgot.text  # loopback owner recovery
    reset = client.post("/api/auth/reset-password", json={
        "reset_token": token, "new_password": "NewStrongPass789!"})
    assert reset.status_code == 200, reset.text
    reuse = client.post("/api/auth/reset-password", json={
        "reset_token": token, "new_password": "NewStrongPass789!"})
    assert reuse.status_code in (400, 401, 403)
    old = client.post("/api/auth/login", json={
        "username": "fix21_e2e_user", "password": "StrongPass123!"})
    assert old.status_code == 401
    assert client.get("/api/user/settings",
                      headers=headers).status_code in (401, 403)


def test_data_export_import_restores_settings(tmp_path, monkeypatch):
    """J12: export with theme dark, change to light, import the
    export and dark is restored; junk import is a plain 422."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    client.put("/api/user/settings", headers=headers,
               json={"settings": {"theme": "dark", "language": "hi"}})
    exported = client.get("/api/user/data-export", headers=headers)
    assert exported.status_code == 200, exported.text
    client.put("/api/user/settings", headers=headers,
               json={"settings": {"theme": "light", "language": "hi"}})
    imported = client.post("/api/user/data-import", headers=headers,
                           json=exported.json())
    assert imported.status_code == 200, imported.text
    assert "theme" in imported.json()["applied"]
    settings = client.get("/api/user/settings", headers=headers).json()
    assert settings["settings"]["theme"] == "dark"
    junk = client.post("/api/user/data-import", headers=headers,
                       json={"nonsense": [1, 2, 3]})
    assert junk.status_code == 422


def test_shielded_session_close_survives_disconnect_cancel(
        tmp_path, monkeypatch):
    """J19 defect (intermittent): reload/disconnect mid-stream
    cancelled the chat stream's own session close; SQLAlchemy
    terminated the pooled aiosqlite connection and printed a
    traceback in the owner's console. shielded_session (now used
    by stream_db/clarify_db and get_db) closes in the background."""
    import asyncio

    _api_client(tmp_path, monkeypatch)
    from backend.database import shielded_session
    from sqlalchemy import text

    async def run():
        holder = {}

        async def use():
            async with shielded_session() as session:
                holder["session"] = session
                await session.execute(text("SELECT 1"))
                await asyncio.sleep(60)

        task = asyncio.ensure_future(use())
        for _ in range(50):
            if "session" in holder and holder["session"].in_transaction():
                break
            await asyncio.sleep(0.1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        for _ in range(50):
            if not holder["session"].in_transaction():
                break
            await asyncio.sleep(0.1)
        return holder["session"].in_transaction()

    assert asyncio.run(run()) is False


def test_probe_covers_round21_journeys():
    # Suite X stale-pin fix: probe_fix21_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix21_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
