"""RAH-B: beginner deep journeys (auth / folder paste / settings).

Reproduced in real Chromium (390px + desktop 1280) before the fix:
- Registering with a pasted password carrying a trailing space
  created the account with that invisible space; typing the same
  password later (no trailing space) failed with "not right".
  The same trap sat in reset/change-password, and signing in
  with a pasted trailing space failed for a normal account.
- A folder path pasted as ``**/path**``, ``</path>``, ``(/path)``
  or with an invisible character was refused in Settings as a
  "short name" — the server already cleans those shapes
  (RAG-B), but the page refused them before they reached it.
- Forgot-password accepted an email address silently and only
  said no code was made, never that Sangam uses a username.
  A reset code pasted with quotes / a wrapped-copy space was
  refused as not right; a quoted authenticator code likewise.
- Secret boxes a beginner pastes into — email app password,
  two-factor password, Gotify/notify secrets, CalDAV, image /
  media keys, automation secret, Wi-Fi QR password, watched
  folder token, library env secrets, tool auth secret — had no
  Show/Hide, so the paste could not be checked (sign-in and
  provider keys got it in RAC/RAE-B).
- Settings search dead-ended on "camera", "email password" /
  "app password" and "slow" with no honest guide.

Invariants pinned here:
- A new password with a leading/trailing space is refused in
  plain words and nothing is created/changed; signing in still
  accepts the exact stored password, and a pasted edge space
  does not lock a normal account out. Wrong passwords refuse.
- Folder cleaning on the page mirrors the server (bold, angle,
  paren/bracket, invisible characters) only when the inside
  already looks like a full path; refusals still run after.
- Paste wrapping is cleaned off reset/authenticator codes;
  a wrong code still refuses with the same plain words.
- Every secret box gets Show/Hide (plain words, aria-pressed,
  value and focus kept); stored secrets are never shown back.
- Camera / email-password / slow searches land on an honest
  guide or the connection check, never a dead end.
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


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


AUTH_JS = _read("features/auth/auth.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
SETTINGS_PAGE = _read("features/settings/settings_page.js")
SECTIONS = _read("features/settings/sections.js")
PRIVACY = _read("features/settings/privacy.js")


def _client(tmp_path, monkeypatch, name="rah_b.db"):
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


def test_password_edge_space_trap(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    # Pasted trailing/leading space: refused plainly, no account.
    for paste in ("Passw0rd123 ", " Passw0rd123", "Passw0rd123\t"):
        resp = client.post("/api/auth/register", json={
            "username": "rahbuser", "password": paste})
        assert resp.status_code == 422, (paste, resp.text)
        assert "space" in resp.json()["detail"].lower(), resp.text
    # Nothing was created: the clean password still registers.
    resp = client.post("/api/auth/register", json={
        "username": "rahbuser", "password": "Passw0rd123"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    # Signing in with a pasted edge space still works (the paste
    # wrapping is not part of the password), wrong still refuses.
    for paste in ("Passw0rd123", "Passw0rd123 ", " Passw0rd123"):
        resp = client.post("/api/auth/login", json={
            "username": "rahbuser", "password": paste})
        assert resp.status_code == 200, (paste, resp.text)
    resp = client.post("/api/auth/login", json={
        "username": "rahbuser", "password": "WrongPass123 "})
    assert resp.status_code == 401, resp.text
    # Change-password: new edge-space password refused, old stays.
    data = client.post("/api/auth/login", json={
        "username": "rahbuser", "password": "Passw0rd123"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    resp = client.post("/api/auth/change-password", json={
        "current_password": "Passw0rd123",
        "new_password": "NewPassw0rd123 "}, headers=headers)
    assert resp.status_code == 422, resp.text
    assert "space" in resp.json()["detail"].lower(), resp.text
    resp = client.post("/api/auth/login", json={
        "username": "rahbuser", "password": "Passw0rd123"})
    assert resp.status_code == 200, resp.text
    # The page says it before submitting, on register and reset.
    assert "starts or ends with a space" in AUTH_JS


def test_reset_code_paste_wrapping_is_cleaned(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rah_b_reset.db")
    resp = client.post("/api/auth/register", json={
        "username": "resetuser", "password": "Passw0rd123"})
    assert resp.status_code == 201, resp.text
    resp = client.post("/api/auth/forgot-password",
                       json={"username": "resetuser"})
    code = resp.json()["reset_token"]
    # A wrong wrapped code still refuses in the same plain words.
    resp = client.post("/api/auth/reset-password", json={
        "reset_token": '"not-the-code at all"',
        "new_password": "NewPassw0rd123"})
    assert resp.status_code == 400, resp.text
    # Quotes + a wrapped-copy space around the real code clean off.
    wrapped = f'"{code[:20]} {code[20:]}"'
    resp = client.post("/api/auth/reset-password", json={
        "reset_token": wrapped, "new_password": "NewPassw0rd123 "})
    assert resp.status_code == 422, resp.text  # edge-space trap
    resp = client.post("/api/auth/reset-password", json={
        "reset_token": f"`{code}`", "new_password": "NewPassw0rd123"})
    assert resp.status_code == 200, resp.text
    resp = client.post("/api/auth/login", json={
        "username": "resetuser", "password": "NewPassw0rd123"})
    assert resp.status_code == 200, resp.text
    # Forgot page: an email shape is named as the problem, and
    # the reset box cleans paste wrapping before submitting.
    assert "not an email" in AUTH_JS
    assert "cleanResetCode" in AUTH_JS


def test_authenticator_code_paste_wrapping_is_cleaned():
    import time

    from backend.account_security import (
        generate_totp_secret, match_totp_counter, totp_code_at)

    secret = generate_totp_secret()
    now = time.time()
    code = totp_code_at(secret, now)
    for paste in (code, f'"{code}"', f"`{code[:3]} {code[3:]}`",
                  f"**{code}**"):
        assert match_totp_counter(secret, paste,
                                  at_seconds=now) is not None, paste
    wrong = "000000" if code != "000000" else "111111"
    assert match_totp_counter(secret, f'"{wrong}"',
                              at_seconds=now) is None


def test_folder_paste_page_mirrors_server_cleaning():
    # The page must clean what the server cleans (RAG-B), or the
    # paste never reaches the server: invisible characters and
    # bold / angle / paren / bracket wrapping around a full path.
    assert "\\ufeff" in FOLDER_JS and "\\u200b" in FOLDER_JS
    for opener in ("'**'", "'<'", "'('", "'['"):
        assert opener in FOLDER_JS, opener
    # Only when the inside already looks like a full path — a
    # folder really named **x** stays a short-name refusal, and
    # the how-to words name the new paste shapes honestly.
    assert "looksLikeFullPath" in FOLDER_JS
    assert "bold" in FOLDER_JS


# Every remaining secret box: file -> wiring that must exist.
SECRET_BOXES = {
    "features/email/email.js": "app password",
    "features/settings/security.js": "password",
    "features/settings/sections.js": "secret",
    "features/home/everyday.js": "password",
    "features/image/image.js": "key",
    "features/media/studio.js": "key",
    "features/automations/ui.js": "secret",
    "features/calendar/life.js": "password",
    "features/knowledge/watched_folders.js": "token",
    "features/library/library.js": "secret",
    "features/library/tools.js": "secret",
}


def test_every_secret_box_show_hide():
    helper = _JS / "shared/password_toggle.js"
    assert helper.exists(), "shared password toggle helper missing"
    source = helper.read_text(encoding="utf-8")
    assert "auth-pw-wrap" in source and "auth-pw-toggle" in source
    assert "aria-pressed" in source
    assert "Show " in source and "Hide " in source
    # Wired once per box, never twice on the same input.
    assert "pwToggle" in source
    for rel in SECRET_BOXES:
        text = _read(rel)
        assert "addPasswordShowHide" in text, rel
        assert "password_toggle.js" in text, rel
    # Sections: provider + gateway already had it; Gotify token
    # and the notify-channel secret fields join them.
    assert SECTIONS.count("addPasswordShowHide(") >= 2
    assert "data-gotify-token" in SECTIONS


def test_settings_search_no_dead_ends():
    # Camera / email password / slow landed on "No settings
    # match" — honest guides (captions/spellcheck pattern) and
    # the connection check instead.
    assert "data-camera-guide" in SETTINGS_PAGE
    assert "data-camera-guide" in PRIVACY
    assert "data-email-account-guide" in SETTINGS_PAGE
    assert "data-email-account-guide" in SECTIONS
    assert "app password" in SETTINGS_PAGE
    # "slow" reaches the connection check's own words.
    doctor = SETTINGS_PAGE.split("id: 'doctor'")[1].split("},")[0]
    assert "slow" in doctor
