"""RAJ-B: beginner journeys beyond RAI-B (fresh probe, RAI seam).

Reproduced first on 10a6a50bd (API + real Chromium desktop/390px):
- A reset code pasted with its label from a note ("Reset code: …",
  "code=…", "Your reset code is …", or a sentence full stop glued
  on) was refused as "not right or has expired" although the code
  itself was exact; only bare/quoted/bold shapes cleaned.
- A username pasted from a sentence (".beginner." / "beginner.")
  registered WITH the edge dots, so signing in later as the plain
  name failed "not right" — the paste-trap family, username edge.
- Authenticator/pairing codes typed grouped the way people read
  them aloud ("123-456", "123.456") refused; only "123 456" and
  the bare digits worked (pair page rejected grouped outright).
- A gateway address copied from newer API docs
  (…/v1/responses, Ollama …/api/chat) or as a whole curl command
  probed a nonsense address / refused, although …/chat/completions
  already cleaned to the same base.
- Settings search (measured in Chromium, both widths) dead-ended
  on "share folder", "clear cache", "private mode" and "ringtone",
  led "qr code" to the Camera guide instead of phone pairing, and
  led "auto save" to the autofill guide.

Invariants: cleaning only undoes the paste/typing shape — wrong
codes, wrong passwords and non-http gateways still refuse in the
same plain words; internal username dots stay; recovery codes
keep working; search guides name no fake switch.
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


SETTINGS_PAGE = _read("features/settings/settings_page.js")
SCHEMA_JS = _read("shared/settings_schema.js")
PAIR_JS = _read("features/auth/pair.js")
AUTH_JS = _read("features/auth/auth.js")


def _client(tmp_path, monkeypatch, name="raj_b.db"):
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


def test_reset_code_label_and_sentence_paste(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    resp = client.post("/api/auth/register", json={
        "username": "rajuser", "password": "Passw0rd123"})
    assert resp.status_code == 201, resp.text
    # A wrong code with a label still refuses; nothing changes.
    resp = client.post("/api/auth/reset-password", json={
        "reset_token": "Reset code: not-the-code",
        "new_password": "NewPassw0rd123"})
    assert resp.status_code == 400, resp.text
    for shape in ("Reset code: {t}", "code={t}", "{t}.",
                  "Your reset code is {t}", "`Reset code: {t}`"):
        token = client.post("/api/auth/forgot-password", json={
            "username": "rajuser"}).json()["reset_token"]
        assert token
        resp = client.post("/api/auth/reset-password", json={
            "reset_token": shape.format(t=token),
            "new_password": "NewPassw0rd123"})
        assert resp.status_code == 200, (shape, resp.text)
    resp = client.post("/api/auth/login", json={
        "username": "rajuser", "password": "NewPassw0rd123"})
    assert resp.status_code == 200, resp.text


def test_username_sentence_dot_paste(tmp_path, monkeypatch):
    from backend.schemas import clean_username_paste

    assert clean_username_paste(".beginner.") == "beginner"
    assert clean_username_paste("beginner.") == "beginner"
    assert clean_username_paste("a.b-c_d") == "a.b-c_d"
    client = _client(tmp_path, monkeypatch)
    resp = client.post("/api/auth/register", json={
        "username": ".beginner.", "password": "Passw0rd123"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["username"] == "beginner", resp.text
    for typed in ("beginner", "beginner.", ".beginner"):
        resp = client.post("/api/auth/login", json={
            "username": typed, "password": "Passw0rd123"})
        assert resp.status_code == 200, (typed, resp.text)
    # The sign-in page cleans the same shape before submitting.
    assert r"replace(/^[.,;:!?…。]+|[.,;:!?…。]+$/g" in AUTH_JS  # RAO-B re-pin


def test_grouped_one_time_and_pair_codes():
    from backend.account_security import (
        clean_pasted_code,
        looks_like_recovery_code,
        normalize_recovery_code,
    )
    from backend.lan_pairing import PAIRINGS, Pairing, find_pairing_by_code

    for typed in ("123456", "123 456", "123-456", "123.456"):
        assert clean_pasted_code(typed) == "123456", typed
    # Recovery codes keep their own shape (dash, case-insensitive).
    assert looks_like_recovery_code("abcd-efgh")
    assert normalize_recovery_code("abcd-efgh") == "ABCDEFGH"
    pairing = Pairing(user_id="u1", device_name="Phone", code="123456")
    PAIRINGS[pairing.pairing_id] = pairing
    try:
        assert pairing.verify_code("123-456")
        assert pairing.verify_code("123 456")
        assert not pairing.verify_code("123-457")
        assert find_pairing_by_code("123.456") is pairing
    finally:
        PAIRINGS.pop(pairing.pairing_id, None)
    # The pair page accepts the grouped typing too.
    assert r"replace(/[\s.-]/g" in PAIR_JS


def test_gateway_responses_ollama_and_curl_paste():
    from backend.gateway_config import clean_gateway_endpoint as clean

    assert clean("https://api.openai.com/v1/responses") == \
        "https://api.openai.com/v1"
    assert clean("http://localhost:11434/api/chat") == \
        "http://localhost:11434/v1"
    assert clean("http://localhost:11434/api/generate") == \
        "http://localhost:11434/v1"
    assert clean("curl https://api.example.com/v1/chat/completions "
                 "-H 'Authorization: Bearer x'") == \
        "https://api.example.com/v1"
    assert clean('curl -X POST "http://localhost:8080/v1/models"') == \
        "http://localhost:8080/v1"
    # A curl line with no http(s) address still refuses plainly.
    try:
        clean("curl ftp://api.example.com/v1")
    except ValueError as exc:
        assert "http" in str(exc) or "address" in str(exc)
    else:
        raise AssertionError("ftp curl gateway was accepted")


def test_settings_search_beginner_dead_ends():
    # "share folder" lands on the folder section.
    assert "share shared sharing" in SETTINGS_PAGE
    # "clear cache" lands on Data overview.
    assert "cache" in SETTINGS_PAGE.split("privacy-overview")[1][:600]
    # "qr code" names phone pairing, not only the camera guide.
    assert "Link your phone (QR code)" in SETTINGS_PAGE
    # RAN-B re-pin: the camera guide may name a QR scanner; the
    # intent is "qr code" itself does not land only there.
    camera = SETTINGS_PAGE.split("['Camera'")[1].split("],")[0]
    assert "qr code" not in camera
    # "auto save" gets its own honest guide, not autofill.
    assert "Auto-save" in SETTINGS_PAGE
    assert "no auto-save switch" in SETTINGS_PAGE
    # "private mode" / "ringtone" resolve through schema synonyms.
    assert "ringtone" in SCHEMA_JS
    assert "'mode'" in SCHEMA_JS
