"""P8-CHAT-1: chat perfection — versions/edit, side/multi ask, code-run,
txt/PDF/folder export, sampling defaults, avatar photo, frontend wiring."""
from __future__ import annotations

import asyncio
import io
import os
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MOCK = "mock::smoke-test"
# P51B124-F: a real 1x1 PNG — header-plus-garbage is now
# refused as a damaged avatar, like media import.
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
       b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00"
       b"\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00"
       b"\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82")


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p8chat1.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_user(username):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())


def _seed_chat(username, messages, group_name=None):
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message, User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username))
            chat = Chat(title=messages[0][1][:60], model=MOCK,
                        owner_id=user.id, group_name=group_name)
            db.add(chat)
            await db.flush()
            ids = []
            for role, content in messages:
                msg = Message(chat_id=chat.id, role=role, content=content,
                              model=MOCK if role == "assistant" else None)
                db.add(msg)
                await db.flush()
                ids.append(msg.id)
            await db.commit()
            return chat.id, ids

    return asyncio.run(seed())


# ------------------------------------------------------------- pure units
def test_versions_push_cap_and_dedupe():
    from backend.chat_perfection import MAX_VERSIONS, push_version

    gen = {}
    for i in range(MAX_VERSIONS + 3):
        gen = push_version(gen, content=f"reply {i}", model="m", reason="edited")
    assert len(gen["versions"]) == MAX_VERSIONS
    assert gen["versions"][-1]["content"] == f"reply {MAX_VERSIONS + 2}"
    same = push_version(gen, content=gen["versions"][-1]["content"],
                        model="m", reason="edited")
    assert len(same["versions"]) == MAX_VERSIONS
    assert push_version({}, content="  ", model=None, reason="edited")["versions"] == []


def test_sampling_defaults_only_when_moved():
    from backend.chat_perfection import sampling_defaults

    assert sampling_defaults({}) == {}
    assert sampling_defaults({"defaultTopP": 1, "defaultFrequencyPenalty": 0}) == {}
    assert sampling_defaults({"defaultTopP": 0.8}) == {"top_p": 0.8}
    assert sampling_defaults({"defaultFrequencyPenalty": -0.5}) == {"frequency_penalty": -0.5}
    assert sampling_defaults({"defaultTopP": 9, "defaultFrequencyPenalty": "x"}) == {}
    assert sampling_defaults({"defaultTopP": True}) == {}


def test_code_block_replace_and_languages():
    from backend.chat_perfection import code_block_languages, replace_code_block

    content = "Intro\n```python\nprint(1)\n```\nmid\n```js\nx()\n```\n"
    assert code_block_languages(content) == ["python", "js"]
    assert replace_code_block(content, 0, "print(2)") == \
        "Intro\n```python\nprint(2)\n```\nmid\n```js\nx()\n```\n"
    assert replace_code_block(content, 5, "nope") is None


def test_text_and_pdf_export_rendering():
    from backend.chat_perfection import render_chat_pdf, render_chat_text

    pairs = [("user", "Hello (world) \\ test"), ("assistant", "Hi!\n\nSecond para.")]
    text = render_chat_text("My chat", "m1", "2026-12-12", pairs)
    assert "You:\nHello" in text and "Assistant:\nHi!" in text
    pdf = render_chat_pdf("My chat", "m1", "2026-12-12", pairs)
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    assert b"/Type /Catalog" in pdf and b"Hello \\(world\\)" in pdf
    long_pdf = render_chat_pdf("Long", None, "", [("assistant", "word " * 4000)])
    assert long_pdf.count(b"/Type /Page ") >= 2


def test_avatar_validation(real_pil):
    from backend.chat_perfection import AVATAR_MAX_BYTES, validate_avatar

    assert validate_avatar(PNG) == ("png", "image/png")
    # Damaged pictures (header plus garbage) are refused, not kept.
    assert validate_avatar(b"\xff\xd8\xff\xe0" + b"\x00" * 8) is None
    assert validate_avatar(b"RIFF\x00\x00\x00\x00WEBPxx") is None
    assert validate_avatar(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64) is None
    assert validate_avatar(b"<svg onload=alert(1)>") is None
    assert validate_avatar(b"") is None
    assert validate_avatar(PNG + b"\x00" * AVATAR_MAX_BYTES) is None


# ------------------------------------------------------------------- API
def test_edit_restore_and_code_block_edit(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8edit")
    _seed_user("p8other")
    other = _auth(client, "p8other")
    headers = _auth(client, "p8edit")  # second login rotates client session
    chat_id, ids = _seed_chat("p8edit", [
        ("user", "show code"),
        ("assistant", "Here:\n```python\nprint(1)\n```\ndone"),
    ])
    url = f"/api/chats/{chat_id}/messages/{ids[1]}"

    edited = client.patch(url, json={"content": "Edited reply"}, headers=headers)
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["content"] == "Edited reply" and body["edited_at"]
    assert body["versions"][-1]["content"].startswith("Here:")
    assert body["versions"][-1]["reason"] == "edited"

    restored = client.post(f"{url}/restore", json={"version_index": 0},
                           headers=headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["content"].startswith("Here:")
    assert restored.json()["versions"][-1]["content"] == "Edited reply"

    code_edit = client.patch(url, json={"code_block_index": 0, "code": "print(2)"},
                             headers=headers)
    assert code_edit.status_code == 200, code_edit.text
    assert "print(2)" in code_edit.json()["content"]
    assert client.patch(url, json={"code_block_index": 9, "code": "x"},
                        headers=headers).status_code == 422
    # Another account: plain 404, nothing leaks. (Fresh login: CSRF is
    # bound to the client's current session cookie.)
    other = _auth(client, "p8other")
    assert client.patch(url, json={"content": "hijack"},
                        headers=other).status_code == 404
    headers = _auth(client, "p8edit")
    # User messages are not editable through this path.
    assert client.patch(f"/api/chats/{chat_id}/messages/{ids[0]}",
                        json={"content": "x"}, headers=headers).status_code == 404


def test_side_multi_and_append_exchange(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8side")
    chat_id, ids = _seed_chat("p8side", [
        ("user", "What is 2+2?"), ("assistant", "4"),
    ])
    side = client.post(f"/api/chats/{chat_id}/side-ask",
                       json={"question": "Why?", "message_id": ids[1]},
                       headers=headers)
    assert side.status_code == 200, side.text
    assert side.json()["answer"] and side.json()["saved"] is False

    multi = client.post(f"/api/chats/{chat_id}/multi-ask",
                        json={"content": "Say hi", "models": [MOCK, MOCK]},
                        headers=headers)
    assert multi.status_code == 422  # duplicates collapse below two
    multi = client.post(f"/api/chats/{chat_id}/multi-ask",
                        json={"content": "Say hi", "models": [MOCK, "mock::other"]},
                        headers=headers)
    # Second mock id may not resolve; either a clean 422 or per-tab results.
    assert multi.status_code in (200, 422), multi.text
    if multi.status_code == 200:
        assert len(multi.json()["results"]) == 2

    kept = client.post(f"/api/chats/{chat_id}/append-exchange",
                       json={"question": "Why?", "answer": "Because math.",
                             "model": MOCK}, headers=headers)
    assert kept.status_code == 200, kept.text
    detail = client.get(f"/api/chats/{chat_id}", headers=headers).json()
    contents = [m["content"] for m in detail["messages"]]
    assert contents[-2:] == ["Why?", "Because math."]


def test_code_run_sandbox(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8run")
    ok = client.post("/api/chat/code-run",
                     json={"language": "python", "code": "print(6 * 7)"},
                     headers=headers)
    assert ok.status_code == 200, ok.text
    assert "42" in ok.json()["output"]
    refused = client.post("/api/chat/code-run",
                          json={"language": "javascript", "code": "1+1"},
                          headers=headers)
    assert refused.status_code == 422
    escape = client.post("/api/chat/code-run",
                         json={"language": "python",
                               "code": "import os\nprint(os.listdir('/'))"},
                         headers=headers)
    assert escape.status_code in (200, 422)
    if escape.status_code == 200:
        assert not escape.json()["ok"] or "etc" not in escape.json()["output"]


def test_export_formats_and_folder_zip(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8export")
    _seed_user("p8export2")
    other = _auth(client, "p8export2")
    headers = _auth(client, "p8export")
    chat_id, _ids = _seed_chat("p8export", [
        ("user", "Hello"), ("assistant", "Hi there"),
    ], group_name="Research")
    _seed_chat("p8export", [("user", "Second"), ("assistant", "Reply")],
               group_name="Research")

    txt = client.get(f"/api/chats/{chat_id}/export?format=txt", headers=headers)
    assert txt.status_code == 200 and "You:\nHello" in txt.text
    pdf = client.get(f"/api/chats/{chat_id}/export?format=pdf", headers=headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    assert client.get(f"/api/chats/{chat_id}/export?format=docx",
                      headers=headers).status_code == 400

    folder = client.get("/api/chat/export-folder?group_name=Research",
                        headers=headers)
    assert folder.status_code == 200, folder.text
    names = zipfile.ZipFile(io.BytesIO(folder.content)).namelist()
    assert len([n for n in names if n.endswith(".md")]) == 2
    assert len([n for n in names if n.endswith(".txt")]) == 2
    # Other account sees no folder chats.
    other = _auth(client, "p8export2")
    assert client.get("/api/chat/export-folder?group_name=Research",
                      headers=other).status_code == 404


def test_avatar_photo_roundtrip(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8avatar")
    assert client.get("/api/user/profile/avatar", headers=headers).status_code == 404
    bad = client.post("/api/user/profile/avatar", headers=headers,
                      files={"file": ("x.svg", b"<svg/>", "image/svg+xml")})
    assert bad.status_code == 422
    up = client.post("/api/user/profile/avatar", headers=headers,
                     files={"file": ("me.png", PNG, "image/png")})
    assert up.status_code == 200, up.text
    assert up.json() == {"profileAvatar": "photo"}
    got = client.get("/api/user/profile/avatar", headers=headers)
    assert got.status_code == 200 and got.content == PNG
    assert got.headers["content-type"].startswith("image/png")
    profile = client.get("/api/user/profile", headers=headers).json()
    assert profile["profileAvatar"] == "photo"
    assert client.delete("/api/user/profile/avatar",
                         headers=headers).status_code == 200
    assert client.get("/api/user/profile/avatar", headers=headers).status_code == 404


def test_frontend_wiring_present():
    js = _ROOT / "mainfiles/frontend/js"
    toolbar = (js / "features/composer/format_toolbar.js").read_text(encoding="utf-8")
    assert "applyFormat" in toolbar and "initFormatToolbar" in toolbar
    panels = (js / "features/chat/chat_panels.js").read_text(encoding="utf-8")
    for needle in ("openSideChat", "openMultiAsk", "openEditAssistant",
                   "side-ask", "multi-ask", "append-exchange"):
        assert needle in panels, needle
    view = (js / "features/chat/message_view.js").read_text(encoding="utf-8")
    for needle in ("msg-version-pager", "edit-reply-btn", "side-chat-btn",
                   "multi-ask-btn", "run-code-btn", "edit-code-btn",
                   "citation-paragraphs-btn", "msg-avatar-photo"):
        assert needle in view, needle
    app = (js / "app.js").read_text(encoding="utf-8")
    assert "urlPrompt" in app and "'send'" in app
    shortcuts = (js / "shared/shortcuts.js").read_text(encoding="utf-8")
    for action in ("toggle-format-bar", "edit-last-prompt", "export-chat", "side-chat"):
        assert action in shortcuts, action
    from backend.schema_migration import _SHORTCUT_ACTION_IDS
    for action in ("toggle-format-bar", "edit-last-prompt", "export-chat", "side-chat"):
        assert action in _SHORTCUT_ACTION_IDS, action
    downloads = (js / "shared/downloads.js").read_text(encoding="utf-8")
    assert "downloadFolderExport" in downloads
