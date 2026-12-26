"""Round N lane A: sent-attachment names + div-modal Back.

Reproduced in real Chromium (desktop 1280 + phone 390, isolated
backend, mock provider) before fixing:

- Sending two files showed buttons "Open attached file 1/2" —
  before reload and after. The message payload carried only
  file_ids, so no button could name its file. Media buttons were
  the same shape ("Open image in tab" though the filename was in
  the payload all along).
- Back with a non-native div modal open left Sangam entirely
  (about:blank): shortcuts help, skill import, prompt-variables,
  search overlay. Nested confirm-over-shortcuts closed the
  confirm, then the second Back left.

Fix: GET /chats/{id} names each message's files (one page query,
scoped exactly like opening the file — a deleted or another
account's file keeps the plain numbered label, never leaks its
name); buttons say "Open quarterly-report.txt" / "Open
pasted.png in tab" in-session and after reload. Every div modal
registers with the shared overlay stack (Round M's one-entry
history): shortcuts, skill import (a dirty draft asks first and
refusing keeps Back armed), search overlay, prompt variables,
slide presenting, chat context menu.
"""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_chat_reload_names_sent_files(tmp_path, monkeypatch):
    import asyncio
    import importlib

    from backend.config import settings
    from backend.database import (AsyncSessionLocal, Base, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod
    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", uploads)
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "rna_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    ids = []
    for name, body in (("quarterly-report.txt", b"sales went up"),
                       ("meeting-notes.md", b"# notes\nhello")):
        resp = client.post("/api/files", headers=headers,
                           files={"file": (name, body, "text/plain")})
        assert resp.status_code in (200, 201), resp.text
        ids.append(resp.json()["file_id"])
    chat_resp = client.post("/api/chats", headers=headers,
                            json={"title": "RN-A names", "model": "mock::smoke-test"})
    assert chat_resp.status_code in (200, 201), chat_resp.text
    chat = chat_resp.json()

    from backend.models import Message, UploadedFile, User
    foreign_id, deleted_id = "f" * 12, "e" * 12

    async def _seed():
        async with AsyncSessionLocal() as db:
            foreign_user = User(username="rna_foreign",
                                password_salt="x", password_hash="x")
            db.add(foreign_user)
            await db.flush()
            foreign_id_owner = foreign_user.id
            # Another account's file referenced by this message: its
            # name must not leak; a deleted file has no row at all.
            db.add(UploadedFile(id=foreign_id, owner_id=foreign_id_owner,
                                filename="secret-plan.txt",
                                stored_path="nowhere", extension="txt"))
            db.add(Message(chat_id=chat["id"], role="user",
                           content="Please read these",
                           file_ids=",".join([*ids, foreign_id, deleted_id])))
            db.add(Message(chat_id=chat["id"], role="assistant",
                           content="Done"))
            await db.commit()
    asyncio.run(_seed())

    detail = client.get(f"/api/chats/{chat['id']}", headers=headers).json()
    user, assistant = detail["messages"]
    assert user["file_ids"] == [*ids, foreign_id, deleted_id]
    assert user["files"] == [
        {"id": ids[0], "filename": "quarterly-report.txt",
         "extension": "txt"},
        {"id": ids[1], "filename": "meeting-notes.md",
         "extension": "md"},
    ]
    assert "secret-plan" not in str(detail)
    # File-less messages keep their exact old shape.
    assert "files" not in assistant


def test_buttons_name_the_file_in_session_and_after_reload():
    view = _read("js/features/chat/message_view.js")
    assert "`Open ${names.get(fileId)}`" in view
    assert "message.files" in view
    # The honest fallback stays for a name Sangam no longer knows.
    assert "`Open attached file ${index + 1}`" in view
    # Media buttons name their file too (comparison already did).
    assert "`Open ${media.filename} in tab`" in view
    chat = _read("js/features/chat/chat.js")
    assert "filename: file.name" in chat  # in-session send path
    comparison = _read("js/features/chat/comparison.js")
    assert "fileNames.get(id)" in comparison


def test_every_div_modal_registers_for_back():
    cases = {
        "js/app.js": ("pushOverlayHistory(closeShortcutsModal)",
                      "popOverlayHistory(closeShortcutsModal)"),
        "js/features/learn/learn.js": ("pushOverlayHistory(backClose)",
                                       "popOverlayHistory(backClose)"),
        "js/features/polish/polish.js": ("pushOverlayHistory(close)",
                                         "popOverlayHistory(close)"),
        "js/shared/prompt_variables.js": ("pushOverlayHistory(backClose)",
                                          "popOverlayHistory(backClose)"),
        "js/features/create/slide_editor.js": ("pushOverlayHistory(stop)",
                                               "popOverlayHistory(stop)"),
        "js/features/sidebar/sidebar.js": (
            "pushOverlayHistory(closeContextMenu)",
            "popOverlayHistory(closeContextMenu)"),
    }
    for rel, (push, pop) in cases.items():
        source = _read(rel)
        assert push in source, rel
        assert pop in source, rel
    # A refused skill-draft discard keeps the modal Back-armed.
    learn = _read("js/features/learn/learn.js")
    assert "if (modal.isConnected) pushOverlayHistory(backClose)" in learn
    # Reopening search closes the old overlay through its own
    # close (unregistering Back), not by removing its element.
    polish = _read("js/features/polish/polish.js")
    assert "closeSearchOverlay?.()" in polish
