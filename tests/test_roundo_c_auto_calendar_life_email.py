"""Round O lane C — automation/calendar/life/email journeys.

Real-browser journeys (desktop 1280 + phone 390) found four
defects, each reproduced before fixing:

1. Email draft attachments were invisible: the drafts row, the
   editor and the send confirmation never named them, and
   adding a file while editing silently replaced every stored
   attachment. Approval must name what leaves the device, and
   editing must append/remove by name, never replace-all.
2. A webhook trigger's shown-once secret lived only in an
   auto-dismissing toast with no Copy button (other shown-once
   secrets get one) — easy to lose forever.
3. Calculator/converter printed raw floats
   (0.1+0.2 = 0.30000000000000004).
4. Bill split with every expense line unreadable said "Add at
   least one expense" instead of naming the lines.

Safety floors untouched: email never auto-sends (send still
needs the confirm dialog + {"confirm": true}), automations
and triggers still start switched off.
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


def _client(tmp_path, monkeypatch, name="roc.db"):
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


def _auth(client, username="roc_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _att(name, body=b"words"):
    return {"filename": name, "content_type": "text/plain",
            "content_b64": base64.b64encode(body).decode()}


def _draft(client, h, attachments=None):
    resp = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "With file",
        "body": "see attached",
        **({"attachments": attachments} if attachments else {}),
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_draft_list_names_attachments_without_contents(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    _draft(client, h, [_att("note.txt"), _att("photo.png")])
    rows = client.get("/api/email/drafts", headers=h).json()["drafts"]
    assert rows[0]["attachment_names"] == ["note.txt", "photo.png"]
    # Light row stays light: no contents, no body.
    assert "attachments" not in rows[0]
    assert "body" not in rows[0]


def test_edit_append_keeps_stored_attachments(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft = _draft(client, h, [_att("first.txt")])
    saved = client.put(f"/api/email/drafts/{draft['id']}", headers=h,
                       json={"to": ["friend@example.com"],
                             "subject": "With file", "body": "v2",
                             "attachments": [_att("second.txt")],
                             "attachments_mode": "append",
                             "remove_attachment_indexes": []})
    assert saved.status_code == 200, saved.text
    names = [a["filename"] for a in saved.json()["attachments"]]
    assert names == ["first.txt", "second.txt"]


def test_edit_remove_by_index_and_plain_save_keeps_rest(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft = _draft(client, h, [_att("a.txt"), _att("b.txt")])
    saved = client.put(f"/api/email/drafts/{draft['id']}", headers=h,
                       json={"to": ["friend@example.com"],
                             "subject": "With file", "body": "v2",
                             "attachments_mode": "append",
                             "remove_attachment_indexes": [0]})
    assert saved.status_code == 200, saved.text
    assert [a["filename"] for a in saved.json()["attachments"]] == ["b.txt"]
    # A save that says nothing about attachments keeps them.
    saved = client.put(f"/api/email/drafts/{draft['id']}", headers=h,
                       json={"to": ["friend@example.com"],
                             "subject": "With file", "body": "v3"})
    assert [a["filename"] for a in saved.json()["attachments"]] == ["b.txt"]


def test_edit_remove_bad_index_refused_draft_untouched(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft = _draft(client, h, [_att("a.txt")])
    resp = client.put(f"/api/email/drafts/{draft['id']}", headers=h,
                      json={"to": ["friend@example.com"],
                            "subject": "Changed", "body": "v2",
                            "remove_attachment_indexes": [5]})
    assert resp.status_code == 422, resp.text
    whole = client.get(f"/api/email/drafts/{draft['id']}",
                       headers=h).json()
    assert whole["subject"] == "With file"
    assert [a["filename"] for a in whole["attachments"]] == ["a.txt"]


def test_edit_append_still_caps_total(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    big = _att("big.bin", b"x" * 2_000_000)
    draft = _draft(client, h, [big])
    resp = client.put(f"/api/email/drafts/{draft['id']}", headers=h,
                      json={"to": ["friend@example.com"],
                            "subject": "With file", "body": "v2",
                            "attachments": [_att("big2.bin",
                                                 b"y" * 2_000_000)],
                            "attachments_mode": "append",
                            "remove_attachment_indexes": []})
    assert resp.status_code == 422, resp.text


def test_email_ui_names_attachments_row_editor_and_send_confirm():
    src = (FE / "email/email.js").read_text(encoding="utf-8")
    assert "attached: ${escapeHtml(d.attachment_names.join(', '))}" in src
    assert "Attached: ${attached.join(', ')}" in src
    assert "data-remove-attachment" in src
    assert "Already attached (kept when you save)" in src
    assert "attachments_mode: 'append'" in src
    assert "remove_attachment_indexes" in src


def test_webhook_secret_toast_offers_copy_and_stays_up():
    src = (FE / "automations/ui.js").read_text(encoding="utf-8")
    assert "label: 'Copy code'" in src
    assert "copyTextToClipboard(result.webhook_token)" in src
    assert "duration: 60000" in src
    # Copy failure re-shows the code instead of losing it.
    assert "showSecretToast('Copying did not work" in src


def test_life_numbers_plain_and_split_names_unreadable_lines():
    src = (FE / "calendar/life.js").read_text(encoding="utf-8")
    assert "function plainNumber(value)" in src
    assert "toPrecision(10)" in src
    assert "`= ${plainNumber(data.result)}`" in src
    assert "`= ${plainNumber(data.result)} ${data.to_unit}`" in src
    assert "No expense could be read:" in src
