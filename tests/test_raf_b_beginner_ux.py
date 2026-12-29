"""RAF-B: beginner paste shapes + Caps Lock (deep journeys).

Reproduced before the fix (backend probes, this file):
- A provider key pasted the way beginners actually copy it —
  ``"sk-…"`` quoted, ``Bearer sk-…`` from API docs,
  ``OPENAI_API_KEY=sk-…`` / ``export …="sk-…"`` from setup
  instructions, or wrapped across lines from an email/PDF — was
  saved verbatim (trim only). The connection check then failed
  and the beginner was told the key was wrong, when only the
  wrapping was.
- The Smart gateway address pasted as ``localhost:8080/v1``
  (no scheme) was refused with jargon, and
  ``https://host/v1/chat/completions`` (copied from docs) was
  saved as-is, so Sangam probed ``…/chat/completions/models``
  and just said "not reachable".
- A folder path copied from a chat/document in backticks
  (``` `D:\\projects\\app` ```) was refused as a "short name",
  and ``%LOCALAPPDATA%\\…`` / ``%APPDATA%\\…`` (where Windows
  docs tell beginners their folders live) got the same wrong
  message instead of expanding or naming the real problem.
- Sign-in had no Caps Lock hint: a beginner typing their
  password with Caps Lock on only got "not right".

Invariants: cleaning never widens access (folder refusals still
run on the cleaned/expanded path; unknown %VAR% is refused in
plain words, never expanded from the environment at large);
a key that is only wrapping cleans to nothing and is refused
as blank; typed words are never lost by the Caps Lock note.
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
AUTH_JS = (_JS / "features/auth/auth.js").read_text(encoding="utf-8")
FOLDER_JS = (_JS / "features/settings/folder_grants.js").read_text(encoding="utf-8")

KEY = "sk-proj-RAFb1234567890abcdWXYZ"


def _client(tmp_path, monkeypatch, name="raf_b.db"):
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
    client = TestClient(create_app(), raise_server_exceptions=False)
    resp = client.post("/api/auth/register", json={
        "username": "rafb", "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


def test_pasted_key_wrapping_is_cleaned_before_saving(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    pastes = [
        f'"{KEY}"',
        f"'{KEY}'",
        f"Bearer {KEY}",
        f"bearer  {KEY}",
        f"OPENAI_API_KEY={KEY}",
        f'export OPENAI_API_KEY="{KEY}"',
        f"{KEY[:12]}\n{KEY[12:]}",          # wrapped copy
        f'  "{KEY}",  ',                     # JSON-ish trailing comma
    ]
    for paste in pastes:
        resp = client.put("/api/settings/providers/openai/key",
                          json={"api_key": paste})
        assert resp.status_code == 200, (paste, resp.text)
        # Masked form proves the stored key is the bare key.
        assert resp.json()["masked_key"] == f"{KEY[:6]}···{KEY[-4:]}", paste
    # Wrapping alone is still blank, refused plainly.
    for paste in ('""', "Bearer ", "OPENAI_API_KEY="):
        resp = client.put("/api/settings/providers/openai/key",
                          json={"api_key": paste})
        assert resp.status_code == 422, (paste, resp.text)
    # A key with '=' padding inside is not an env line: kept whole.
    padded = "abcDEF1234567890=="
    resp = client.put("/api/settings/providers/openai/key",
                      json={"api_key": padded})
    assert resp.status_code == 200, resp.text
    assert resp.json()["masked_key"] == f"{padded[:6]}···{padded[-4:]}"


def test_gateway_address_paste_shapes(tmp_path, monkeypatch):
    from backend import gateway_config

    monkeypatch.setattr(gateway_config, "_CONFIG_PATH",
                        tmp_path / "gateway.json")
    monkeypatch.setattr(gateway_config, "_LEGACY_CONFIG_PATH",
                        tmp_path / "legacy.json")
    cases = {
        "localhost:8080/v1": "http://localhost:8080/v1",
        "127.0.0.1:11434/v1/": "http://127.0.0.1:11434/v1",
        "api.example.com/v1": "https://api.example.com/v1",
        '"https://api.example.com/v1"': "https://api.example.com/v1",
        "https://api.example.com/v1/chat/completions":
            "https://api.example.com/v1",
        "https://api.example.com/v1/models": "https://api.example.com/v1",
        "https://api.example.com/v1/": "https://api.example.com/v1",
    }
    for paste, want in cases.items():
        assert gateway_config.set_endpoint(paste) == want, paste
    # Still refused, in plain words naming the fix.
    for paste in ("", "not an address", "ftp://host/v1"):
        try:
            gateway_config.set_endpoint(paste)
        except ValueError as exc:
            assert "address" in str(exc).lower(), (paste, exc)
        else:  # pragma: no cover
            raise AssertionError(f"{paste!r} accepted")


def test_folder_path_backticks_and_known_percent_folders(tmp_path, monkeypatch):
    from backend.folder_grants import (
        FolderGrantError,
        clean_folder_path_input,
        validate_grant_path,
    )

    # The isolated runner copies the repo into the scratch dir,
    # so tmp_path sits inside the install: point the refusal
    # roots elsewhere (the install refusal itself is correct).
    from backend import config as backend_config
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setattr(backend_config, "PROJECT_ROOT", elsewhere)
    monkeypatch.setattr(backend_config, "DATA_HOME", elsewhere)
    monkeypatch.setattr(backend_config.settings, "WORKSPACE_ROOT",
                        str(elsewhere))
    proj = tmp_path / "my project"
    proj.mkdir()
    # Backticks from a chat/document copy clean like quotes do.
    assert clean_folder_path_input(f"`{proj}`") == str(proj)
    assert validate_grant_path(f"`{proj}`") == proj.resolve()
    # %LOCALAPPDATA% / %APPDATA% expand only when this computer
    # really sets them; every refusal still runs afterwards.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert validate_grant_path("%LOCALAPPDATA%\\my project") == proj.resolve()
    # An unknown %VAR% is refused naming the real problem,
    # never expanded from the environment at large.
    monkeypatch.setenv("RAF_SECRET_DIR", str(tmp_path))
    try:
        validate_grant_path("%RAF_SECRET_DIR%\\my project")
    except FolderGrantError as exc:
        assert "RAF_SECRET_DIR" in str(exc)
        assert "full path" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("unknown %VAR% expanded")
    # Frontend mirrors: backtick pair + %VAR% shape accepted for
    # the server to judge (not the wrong "short name" message).
    assert "'`': '`'" in FOLDER_JS
    assert "%[A-Za-z][A-Za-z0-9_]*%" in FOLDER_JS


def test_signin_caps_lock_hint():
    # Desktop beginner trap: Caps Lock on, password "not right",
    # no hint anywhere. The note appears while typing in any
    # password box (sign-in, confirm, reset) and clears itself.
    # RAU-B re-pin: the hint lives in the shared Show/Hide
    # helper now; sign-in wires every password box through it.
    toggle_js = (_JS / "shared/password_toggle.js").read_text(encoding="utf-8")
    assert "getModifierState" in toggle_js
    assert "Caps Lock is on" in toggle_js
    assert "addPasswordShowHide" in AUTH_JS
    for field in ("authPassword", "authConfirmPassword",
                  "authResetPassword", "authResetConfirm"):
        assert field in AUTH_JS
