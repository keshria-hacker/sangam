"""RAE-B: beginner journeys (chat Back / key paste / sign-in).

Reproduced in real Chromium (phone 390px + desktop 1280) before
the fix:
- First send creates the chat in place ("10 + 5" with no model),
  but the current history entry still names the new-chat home.
  Typing a draft there, tapping New chat, then phone Back landed
  on that entry (new-chat home == current place) and did nothing:
  the chat and its draft stayed hidden behind the list.
- The setup API-key box and the Settings provider/gateway key
  boxes had no Show/Hide, so a beginner pasted a long key blind
  (sign-in and Settings passwords got the toggle in RAC/RAD-B).
- Sign-in was username-case-sensitive with no warning in the
  rules: registering as ProbeB then signing in as probeb failed
  with "That username or password is not right", and rotating
  case also dodged the per-username login lockout bucket.

Invariants pinned here (behaviour proved in Chromium):
- A chat created by the first send renames the current place to
  itself; leaving a chat re-names the entry being left, so Back
  reopens it with its draft (Forward returns to the new home).
- Every beginner key box gets Show/Hide (44px, plain words,
  value and focus kept); the stored key is never shown back.
- Username case does not matter for sign-in/forgot (exact match
  first; a case-insensitive match only when it is unique), and
  the lockout bucket is case-folded too.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_JS = _ROOT / "mainfiles/frontend/js"
CHAT = (_JS / "features/chat/chat.js").read_text(encoding="utf-8")
SIDEBAR = (_JS / "features/sidebar/sidebar.js").read_text(encoding="utf-8")
SETUP = (_JS / "features/setup/setup.js").read_text(encoding="utf-8")
SECTIONS = (_JS / "features/settings/sections.js").read_text(encoding="utf-8")
AUTH_PY = (_ROOT / "mainfiles/backend/auth.py").read_text(encoding="utf-8")


def test_first_send_chat_names_its_place():
    # Creation in place renames the current main entry, so the
    # next move's Back lands on this chat, not the new-chat home.
    assert "function adoptCreatedChat(chatId)" in CHAT
    assert "sangamChat: chatId" in CHAT
    # Every first-send creation path adopts (instant command,
    # saved turn, streamed reply incl. interrupted/clarify).
    assert CHAT.count("adoptCreatedChat(") >= 6  # def + 5 sites
    # Leaving a chat re-names the entry being left (boot/direct
    # opens never named it), before pushing the new place.
    assert "function pushChatPlace(chatId, replace = false, prevId" in SIDEBAR
    assert "sangamChat: prevId" in SIDEBAR
    assert "pushChatPlace(chatId, !wasMain, prevId)" in SIDEBAR
    assert "pushChatPlace(null, !wasMain, prevId)" in SIDEBAR


def test_beginner_key_boxes_show_hide():
    for source in (SETUP, SECTIONS):
        assert "'auth-pw-wrap'" in source
        assert "'auth-pw-toggle'" in source
        assert "'Show key'" in source and "'Hide key'" in source
        assert "aria-pressed" in source
    # Setup key, Settings provider keys and the gateway key.
    assert "addKeyShowHide(keyInput)" in SETUP
    assert SECTIONS.count("addKeyShowHide(") >= 3  # def + 2 uses


def _client(tmp_path, monkeypatch, name="rae_b.db"):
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


def test_signin_username_case_does_not_matter(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    resp = client.post("/api/auth/register", json={
        "username": "ProbeB", "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    # Same person, different case (phone autocapitalise / memory):
    # sign-in succeeds and reports the real stored username.
    resp = client.post("/api/auth/login", json={
        "username": "probeb", "password": "StrongPass123!"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["username"] == "ProbeB"
    # Wrong password still refuses, whatever the case.
    resp = client.post("/api/auth/login", json={
        "username": "PROBEB", "password": "WrongPass123!"})
    assert resp.status_code == 401, resp.text
    # Forgot-password finds the account in any case too (trusted
    # loopback test client gets the token inline).
    resp = client.post("/api/auth/forgot-password", json={
        "username": "pRoBeB"})
    assert resp.status_code == 200, resp.text
    assert resp.json().get("reset_token"), resp.text
    # The lockout bucket is case-folded: rotating case cannot
    # dodge the per-username limit.
    assert "login_fail:{credentials.username.strip().lower()}" in AUTH_PY
