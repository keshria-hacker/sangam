"""Lane H4 (automation builder + design/media journeys).

Defects reproduced in a real browser (desktop + 390px, mock model
and no engines) at base 8786ed3e6:

1. Run buttons looked ready on switched-off automations and
   workflows (list, canvas, app form) and only refused after the
   click; a canvas Run silently left unsaved edits out; server
   validation named the problem in a toast but never marked or
   focused the blamed field in a long form.
2. Deleting a trigger, a result connection, or a media gallery
   job was permanent with no Undo, unlike automation/workflow
   deletes. The gallery also had no Approve/Cancel/Delete, and
   showed raw status codes.
3. The media panels told the user to copy the gallery code
   (a job code, mj-…) to transcribe/edit a result, but the
   engines need the result file's own id — following the
   instruction failed with a generic message. A wrong code
   started a job that then failed instead of refusing plainly.
4. Plain-language slips: raw cron/trigger codes, "0 model",
   design-guide "tokens" and "1 sections", a new result
   connection starting switched on.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FE = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


def _setup_db(tmp_path, monkeypatch):
    async def _create_all():
        from backend.config import settings
        from backend.database import Base, get_engine, reset_engine_for_testing

        monkeypatch.setattr(
            settings, "DATABASE_URL",
            f"sqlite+aiosqlite:///{tmp_path}/h4-test.db")
        reset_engine_for_testing()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    client = TestClient(create_app())
    creds = {"username": "h4_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return client, headers


def test_trigger_delete_undo_restores_off_without_secret(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    auto = client.post("/api/automations", headers=h, json={
        "name": "H4 auto", "trigger": "daily", "action": "chat",
        "config": {"message": "hi"}, "enabled": False}).json()
    created = client.post("/api/run-triggers", headers=h, json={
        "name": "H4 hook", "kind": "webhook", "target_kind": "automation",
        "target_id": auto["id"], "config": {}, "enabled": True})
    assert created.status_code in (200, 201), created.text
    trigger = created.json()
    assert trigger["webhook_token"]  # shown once
    deleted = client.delete(
        f"/api/run-triggers/{trigger['id']}", headers=h).json()
    assert deleted["undo_journal_id"]
    undone = client.post(
        f"/api/undo/{deleted['undo_journal_id']}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    assert "switched off" in undone.json()["message"]
    rows = client.get("/api/run-triggers", headers=h).json()["triggers"]
    restored = [r for r in rows if r["id"] == trigger["id"]]
    assert restored and restored[0]["enabled"] is False
    assert restored[0]["webhook_token_set"] is False


def test_connection_delete_undo_restores_off_without_secret(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    created = client.post("/api/automation-integrations", headers=h, json={
        "type": "slack", "name": "H4 reports", "target": "#reports",
        "secret": "https://hooks.slack.com/services/T0/FAKE/abc",
        "trigger_id": None, "enabled": True})
    assert created.status_code in (200, 201), created.text
    conn = created.json()
    deleted = client.delete(
        f"/api/automation-integrations/{conn['id']}", headers=h).json()
    assert deleted["undo_journal_id"]
    undone = client.post(
        f"/api/undo/{deleted['undo_journal_id']}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    rows = client.get(
        "/api/automation-integrations", headers=h).json()["integrations"]
    restored = [r for r in rows if r["id"] == conn["id"]]
    assert restored and restored[0]["enabled"] is False
    assert restored[0]["secret_set"] is False


def _user_id():
    async def _go():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(
                select(User).where(User.username == "h4_user"))).scalar_one()
            return user.id

    return asyncio.run(_go())


def _insert_job(user_id, job_id, status, result=None):
    async def _go():
        from backend.database import AsyncSessionLocal
        from backend.models import MediaJob

        async with AsyncSessionLocal() as db:
            db.add(MediaJob(
                id=job_id, user_id=user_id, kind="tts", status=status,
                input_json=json.dumps({"kind": "tts", "text": "hi"}),
                result_json=json.dumps(result or {}),
                error="boom" if status == "failed" else None))
            await db.commit()

    asyncio.run(_go())


def test_media_delete_undo_and_unfinished_refusal(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    user_id = _user_id()
    _insert_job(user_id, "mj-h4failed01", "failed")
    _insert_job(user_id, "mj-h4pending1", "pending")
    refused = client.delete("/api/media-jobs/mj-h4pending1", headers=h)
    assert refused.status_code == 409
    assert "Cancel it first" in refused.json()["detail"]
    deleted = client.delete("/api/media-jobs/mj-h4failed01", headers=h).json()
    assert deleted["undo_journal_id"]
    assert client.get(
        "/api/media-jobs/mj-h4failed01", headers=h).status_code == 404
    undone = client.post(
        f"/api/undo/{deleted['undo_journal_id']}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get("/api/media-jobs/mj-h4failed01", headers=h)
    assert back.status_code == 200
    assert back.json()["status"] == "failed"


def test_transcribe_wrong_code_refuses_plainly_no_job(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    r = client.post("/api/media-jobs", headers=h, json={
        "kind": "transcribe", "media_id": "mj-notreal123"})
    assert r.status_code == 422, r.text
    assert "does not match a recording" in r.json()["detail"]
    assert "Nothing was started" in r.json()["detail"]
    jobs = client.get("/api/media-jobs", headers=h).json()["jobs"]
    assert jobs == []


def test_gallery_job_code_translates_to_result_file(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    from backend.api_routes.media_routes import save_media_file

    att = save_media_file(b"RIFFfake-wav-bytes", "clip.wav", "audio/wav",
                          owner_id=_user_id())
    _insert_job(_user_id(), "mj-h4voice001", "succeeded",
                result={"media_id": att.id, "url": att.url,
                        "mime_type": "audio/wav"})
    # The user copies the gallery code (the job code) exactly as
    # the panel instructs; create must resolve it to the file.
    r = client.post("/api/media-jobs", headers=h, json={
        "kind": "transcribe", "media_id": "mj-h4voice001"})
    assert r.status_code == 202, r.text
    assert r.json()["input"]["media_id"] == att.id


def test_run_buttons_disabled_when_off_and_canvas_unsaved():
    auto = _read("features/automations/ui.js")
    assert 'data-stay-disabled="1" title="Switch it on first, then run it."' in auto
    assert "scheduleLabel(a.trigger, a.config?.timezone)" in auto
    assert "plural(a.model_runs || 0, 'model run')" in auto
    assert 'id="autoForm" novalidate' in auto
    assert "deletedToast('Trigger deleted'" in auto
    assert "deletedToast('Connection deleted'" in auto
    assert "isEdit && it.enabled" in auto  # new connection starts off
    wf = _read("features/workflows/workflows.js")
    assert "triggerLabel(w.trigger, w.timezone)" in wf
    assert "row.dataset.enabled !== '1'" in wf
    assert "Save the canvas first" in wf
    assert "data-stay-disabled" in wf


def test_media_gallery_actions_and_plain_status():
    media = _read("features/media/media.js")
    assert "Waiting for your approval" in media
    assert "mj-delete-btn" in media and "mj-cancel-btn" in media
    assert "mj-approve-btn" in media
    assert "statusLabel(j.status)" in media


def test_design_guide_plain_words():
    design = _read("features/design/design-studio.js")
    assert "style values" in design
    assert "Tokens downloaded" not in design
    assert "1 sections" not in design
