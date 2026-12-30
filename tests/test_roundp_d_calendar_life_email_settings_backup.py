"""Round P lane D — calendar/life/email/settings/backup journeys.

Real-Chromium journeys (desktop 1280 + phone 390, Asia/Kolkata)
found, each reproduced before fixing:

1. Deleting an email draft was permanent with no Undo, unlike
   calendar/life/habit deletes. It now journals the whole draft
   (attachments included) and Undo restores it exactly, never
   sending anything.
2. Money printed raw (INR 1234.5, net -1234.5): no grouping, no
   paise. Life rows, the month summary, bill split and money
   maths now read grouped with two decimals.
3. Settings search "import chats" landed on a memory toggle, not
   the import place. Export/import-your-data now answer to
   chat/conversation phrases (their honest words still say
   importing restores settings and personalization only).
4. Backup restore guidance never named that public links are
   revoked, embed widgets return switched off, and paired
   phones / personal API tokens are revoked.
5. An all-day event's editor showed Ends as the next midnight
   with no explanation, reading as a two-day event.

Safety floors untouched: email never auto-sends (restore never
sends), automations born off, delete/publish/spend/send approval
never-Always, typed prompt never lost.
"""
from __future__ import annotations

import asyncio
import base64
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
FE = _ROOT / "mainfiles/frontend/js/features"


def _client(tmp_path, monkeypatch, name="rpd.db"):
    import backend.calendar_events  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="rpd_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_deleted_draft_undo_restores_exactly_with_attachments(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    body = b"attachment words that must survive undo " * 4
    resp = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "cc": ["copy@example.com"],
        "subject": "Keep me", "body": "draft body words",
        "attachments": [{
            "filename": "notes.txt", "content_type": "text/plain",
            "content_b64": base64.b64encode(body).decode()}],
    })
    assert resp.status_code == 201, resp.text
    draft = resp.json()

    deleted = client.delete(f"/api/email/drafts/{draft['id']}", headers=h)
    assert deleted.status_code == 200, deleted.text
    undo_id = deleted.json().get("undo_journal_id")
    assert undo_id, deleted.text
    assert client.get("/api/email/drafts", headers=h).json()["total"] == 0

    undone = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    assert "Nothing was sent" in undone.json()["message"]

    back = client.get(f"/api/email/drafts/{draft['id']}", headers=h)
    assert back.status_code == 200, back.text
    restored = back.json()
    assert restored["subject"] == "Keep me"
    assert restored["body"] == "draft body words"
    assert restored["to"] == ["friend@example.com"]
    assert restored["cc"] == ["copy@example.com"]
    assert restored["status"] == "draft"  # restored, never sent
    names = [a["filename"] for a in restored["attachments"]]
    assert names == ["notes.txt"]
    # Size rides along; the bytes survived the journal scrubber
    # (a redacted marker would restore as a tiny broken file).
    assert restored["attachments"][0]["size"] == len(body)


def test_money_reads_grouped_with_two_decimals():
    life = (FE / "calendar/life.js").read_text(encoding="utf-8")
    assert "function plainMoney(value)" in life
    assert "minimumFractionDigits: 2" in life
    # Row, month summary, split and money maths all use it; the
    # raw interpolations that printed 1234.5 are gone.
    assert "plainMoney(entry.amount)" in life
    assert "plainMoney(b.net)" in life
    assert "plainMoney(data.total)" in life
    assert "plainMoney(data.monthly_payment)" in life
    assert "${entry.amount}" not in life
    assert "${b.net}" not in life


def test_settings_search_import_export_chats_land_on_data_place():
    page = (FE / "settings/settings_page.js").read_text(encoding="utf-8")
    assert "import chats import conversations" in page
    assert "export chats export conversations" in page
    # Honest scope words stay: importing does not restore chats.
    assert "Importing restores settings and personalization only" in page


def test_restore_guidance_names_quarantine_truthfully():
    sections = (FE / "settings/sections.js").read_text(encoding="utf-8")
    assert "Restoring is not a button here yet" in sections
    assert "Public links you" in sections
    assert "published are revoked" in sections
    assert "public embed widgets come back switched off" in sections
    assert "paired phones" in sections
    assert "personal API tokens are revoked" in sections


def test_all_day_editor_explains_exclusive_end():
    cal = (FE / "calendar/calendar.js").read_text(encoding="utf-8")
    assert "data-cal-allday-hint" in cal
    assert "morning after the last day" in cal


def test_email_delete_ui_offers_undo_and_never_sends():
    email = (FE / "email/email.js").read_text(encoding="utf-8")
    assert "You can undo straight after deleting. Nothing is sent." in email
    assert "deleted.undo_journal_id" in email
    assert "permanently deleted" not in email
