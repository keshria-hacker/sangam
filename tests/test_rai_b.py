"""RAI-B: beginner paste traps beyond RAH-B.

Fresh shapes probed on the RAH seam (a0ecdc424):
- A new password pasted with an invisible character INSIDE it
  (``Pass<ZWSP>w0rd123`` from a web copy) or wrapped in quotes /
  backticks / bold from a chat message registered fine; typing
  the same password later failed "not right" — the RAH-B trap,
  one step further in. A username pasted quoted / with an
  invisible character was refused with a misleading format
  message instead of cleaning the paste wrapping.
- Provider keys pasted as ``key=…`` / ``token=…`` / ``secret: …``
  / ``API key: …``, as a JSON snippet ``{"api_key": "…"}``, as a
  curl header fragment, or with a trailing ``# comment`` saved
  the wrapping as part of the key and failed the connection
  check as if the key itself were wrong.
- A gateway address copied with a query or fragment
  (``…/v1/chat/completions?api-version=…``, ``…/v1#frag``) kept
  them, so Sangam probed a nonsense address (it appends
  ``/models`` itself) and only said "not reachable".
- A folder pasted as a markdown link ``[Docs](/path)``, as a
  PowerShell ``$env:USERPROFILE\\Documents`` path, or with a
  sentence full stop glued on (``/path/Documents.``) was refused
  / not found, although the same shapes clean for keys/gateway.
- Settings search dead-ended on "microphone permission",
  "location permission" and "notification permission" — device
  permissions have no Sangam switch and no honest guide.

Invariants pinned here:
- A new password with an invisible character anywhere, or
  wrapped in matching quotes/backticks/bold, is refused in
  plain words and nothing is created/changed; signing in still
  accepts the exact stored password, and the same paste shapes
  do not lock a normal account out. Wrong passwords refuse.
- Username paste wrapping (quotes, invisible characters, edge
  space) cleans to the username; a real space/@ still refuses
  in the same plain words.
- Key/gateway/folder cleaning only undoes the paste wrapping;
  refusals (unknown $env: shortcut, non-http gateway, whole
  computer) still run on the cleaned value, and a folder whose
  name really ends in a dot keeps its dot.
- Device-permission searches land on an honest guide.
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
PREFS_JS = _read("features/settings/preferences_section.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
SETTINGS_PAGE = _read("features/settings/settings_page.js")
PRIVACY_JS = _read("features/settings/privacy.js")


def _client(tmp_path, monkeypatch, name="rai_b.db"):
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


def test_password_invisible_and_wrapped_paste_trap(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    for paste in ("Pass\u200bw0rd123", "Passw0rd\ufeff123",
                  '"Passw0rd123"', "`Passw0rd123`",
                  "**Passw0rd123**", "\u201cPassw0rd123\u201d"):
        resp = client.post("/api/auth/register", json={
            "username": "raiuser", "password": paste})
        assert resp.status_code == 422, (paste, resp.text)
        detail = resp.json()["detail"].lower()
        assert "invisible" in detail or "wrapped" in detail, resp.text
    # Username paste wrapping cleans; nothing was created above.
    resp = client.post("/api/auth/register", json={
        "username": ' "rai\u200buser" ', "password": "Passw0rd123"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["username"] == "raiuser", resp.text
    # Signing in: exact, invisible-inside paste, quoted paste and
    # quoted username all reach the same account; wrong refuses.
    for username, paste in (
            ("raiuser", "Passw0rd123"),
            ("raiuser", "Pass\u200bw0rd123"),
            ('"raiuser"', '"Passw0rd123"')):
        resp = client.post("/api/auth/login", json={
            "username": username, "password": paste})
        assert resp.status_code == 200, (username, paste, resp.text)
    resp = client.post("/api/auth/login", json={
        "username": "raiuser", "password": '"WrongPass123"'})
    assert resp.status_code == 401, resp.text
    # A real space in the username still refuses plainly.
    resp = client.post("/api/auth/login", json={
        "username": "rai user", "password": "Passw0rd123"})
    assert resp.status_code == 422, resp.text
    # Change-password: invisible-inside new password refused.
    data = client.post("/api/auth/login", json={
        "username": "raiuser", "password": "Passw0rd123"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    resp = client.post("/api/auth/change-password", json={
        "current_password": "Passw0rd123",
        "new_password": "New\u200bPassw0rd123"}, headers=headers)
    assert resp.status_code == 422, resp.text
    resp = client.post("/api/auth/login", json={
        "username": "raiuser", "password": "Passw0rd123"})
    assert resp.status_code == 200, resp.text
    # The pages say it before submitting (register/reset + Settings).
    assert "invisible character in it" in AUTH_JS
    assert "wrapped" in AUTH_JS
    assert "invisible" in PREFS_JS


def test_key_paste_bare_labels_json_and_comment():
    from backend.provider_keys import clean_pasted_api_key as clean

    key = "sk-test1234567890abcd"
    for paste in (key, f"key={key}", f"token={key}",
                  f"secret: {key}", f"API key: {key}",
                  f'{{"api_key": "{key}"}}',
                  f"{{'key': '{key}'}}",
                  f'{{"access_token": "{key}",}}',
                  f'-H "Authorization: Bearer {key}"',
                  f"--header 'x-api-key: {key}'",
                  f"{key} # my key",
                  f"OPENAI_API_KEY={key} # comment"):
        assert clean(paste) == key, paste
    # A bare key containing '=' padding, and a word merely
    # containing "key", are never mistaken for an assignment.
    assert clean("abc123==") == "abc123=="
    assert clean("monkey=abc123") == "monkey=abc123"
    # Arbitrary JSON is not mined for a secret.
    assert clean('{"name": "sk-test1234567890abcd"}') != key


def test_gateway_query_and_fragment_paste():
    from backend.gateway_config import clean_gateway_endpoint as clean

    assert clean("https://api.example.com/v1/chat/completions"
                 "?api-version=2024-02-01") == \
        "https://api.example.com/v1"
    assert clean("https://api.example.com/v1/models?limit=1") == \
        "https://api.example.com/v1"
    assert clean("https://api.example.com/v1#frag") == \
        "https://api.example.com/v1"
    assert clean("https://api.example.com/v1?key=abc") == \
        "https://api.example.com/v1"
    # A non-http(s) address still refuses plainly.
    try:
        clean("ftp://api.example.com/v1?x=1")
    except ValueError as exc:
        assert "http" in str(exc)
    else:
        raise AssertionError("ftp gateway was accepted")


def test_folder_markdown_env_and_sentence_dot(tmp_path, monkeypatch):
    from backend import config
    from backend.folder_grants import FolderGrantError, validate_grant_path

    monkeypatch.setattr(config, "PROJECT_ROOT",
                        tmp_path / "SangamInstall")
    docs = tmp_path / "Documents"
    docs.mkdir()
    assert validate_grant_path(f"[My docs]({docs})") == docs.resolve()
    assert validate_grant_path(f"{docs}.") == docs.resolve()
    assert validate_grant_path(f"{docs},") == docs.resolve()
    # A folder whose name really ends in a dot keeps its dot.
    dotted = tmp_path / "docs."
    dotted.mkdir()
    assert validate_grant_path(str(dotted)) == dotted.resolve()
    # PowerShell $env: shape expands only the known list.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert validate_grant_path(
        "$env:LOCALAPPDATA\\Documents") == docs.resolve()
    try:
        validate_grant_path("$env:RAI_UNKNOWN\\Documents")
    except FolderGrantError as exc:
        assert "RAI_UNKNOWN" in str(exc)
    else:
        raise AssertionError("unknown $env: shortcut was accepted")
    # The page mirrors the server, or the paste never reaches it.
    assert "markdown" in FOLDER_JS.lower()
    assert "$env:" in FOLDER_JS


def test_settings_device_permission_guide():
    assert "data-device-permission-guide" in SETTINGS_PAGE
    assert "data-device-permission-guide" in PRIVACY_JS
    tail = SETTINGS_PAGE.split("Device permissions", 1)[1] \
        .split("],", 1)[0]
    for word in ("microphone", "location", "notification",
                 "permission"):
        assert word in tail.lower(), word
