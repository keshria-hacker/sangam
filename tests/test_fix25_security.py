"""FIX25-SEC (fix-and-perfect round 25): regression pins.

Defects found by the sweep and fixed here:
1. PAT scope fail-open: the notify scope is documented/labelled
   "post notifications into your Sangam inbox; nothing else", yet
   a notify-only token (and any unknown/empty scope list) could
   read every GET in the API, list /v1 models and call
   /auth/me. A corrupt scopes blob also degraded to ["read"].
2. PAT owner-verdict doors: a PAT could confirm/correct typed
   decisions and record abstention outcomes — the user's own
   judgement the calibration record is measured against.
3. Saved-prompt search treated %/_ as LIKE wildcards.
4. Secret scrub: Wi-Fi/network/WPA/PSK keys, bare OTP/2FA/
   authenticator/ATM-pin codes, pwd/passcode space form,
   secret/security answers, plural backup/recovery code lists,
   space-spelled key labels, ATCTT/EAAG/KGAT_ prefixes; PII:
   labelled passport/driving-licence/voter/IFSC numbers kept
   their letter prefix.

SAFETY: synthetic secrets only, built dynamically; no network.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/fix25.db")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app(), raise_server_exceptions=False)
    client.__enter__()
    return client


def _auth(client, username="fix25_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _pat(client, h, scopes):
    r = client.post("/api/security/api-tokens",
                    json={"name": "fix25", "scopes": list(scopes)},
                    headers=h)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ---------------------------------------------------------------------------
# 1. PAT scope fail-open
# ---------------------------------------------------------------------------

def test_notify_only_pat_has_no_read():
    from backend.account_security import pat_allows

    for scopes in (["notify"], [], ["bogus"]):
        for path in ("/api/chats", "/api/files", "/api/memory",
                     "/api/settings", "/api/auth/me", "/v1/models",
                     "/api/tags", "/mcp/analytics"):
            assert pat_allows(scopes, "GET", path) is False, (scopes, path)
        assert pat_allows(scopes, "POST", "/api/chats") is False
    # The one thing notify may do still works.
    assert pat_allows(["notify"], "POST", "/api/notify") is True
    # Read-bearing scopes keep their read, alone and combined.
    for scopes in (["read"], ["chat"], ["admin-lite"],
                   ["notify", "read"]):
        assert pat_allows(scopes, "GET", "/api/chats") is True, scopes
        assert pat_allows(scopes, "GET", "/api/auth/me") is True, scopes
        assert pat_allows(scopes, "GET", "/v1/models") is True, scopes
    # Read/chat still cannot post notifications (unchanged).
    assert pat_allows(["read"], "POST", "/api/notify") is False
    assert pat_allows(["chat"], "POST", "/api/notify") is False


def test_notify_pat_api_read_denied_notify_allowed(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    pat = _pat(client, h, ("notify",))
    for path in ("/api/chats", "/api/auth/me", "/api/memory"):
        r = client.get(path, headers=pat)
        assert r.status_code == 403, (path, r.text)
    r = client.post("/api/notify",
                    json={"title": "hello", "message": "from fix25"},
                    headers=pat)
    assert r.status_code == 201, r.text
    # A read PAT still reads.
    read_pat = _pat(client, h, ("read",))
    r = client.get("/api/chats", headers=read_pat)
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------------------
# 2. PAT owner-verdict doors
# ---------------------------------------------------------------------------

def test_pat_cannot_confirm_or_verdict():
    from backend.account_security import pat_allows

    for scopes in (["read"], ["chat"], ["notify"], ["admin-lite"]):
        assert pat_allows(
            scopes, "POST", "/api/decisions/d1/confirm") is False
        assert pat_allows(
            scopes, "POST",
            "/api/v1/ledgers/abstention/d1/verdict") is False
    # Asking/reading decisions stays ordinary admin-lite.
    assert pat_allows(["admin-lite"], "POST", "/api/decisions/ask") is True
    assert pat_allows(["admin-lite"], "GET", "/api/decisions") is True


# ---------------------------------------------------------------------------
# 3. Saved-prompt search LIKE wildcards
# ---------------------------------------------------------------------------

def test_prompt_search_like_wildcards_are_literal(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    for title in ("100% coverage", "plain prompt", "under_score"):
        r = client.post("/api/prompts",
                        json={"title": title, "body": "body"},
                        headers=h)
        assert r.status_code == 201, r.text
    r = client.get("/api/prompts", params={"q": "%"}, headers=h)
    assert r.status_code == 200, r.text
    titles = [p["title"] for p in r.json()["prompts"]]
    assert titles == ["100% coverage"], titles
    r = client.get("/api/prompts", params={"q": "_"}, headers=h)
    titles = [p["title"] for p in r.json()["prompts"]]
    assert titles == ["under_score"], titles
    r = client.get("/api/prompts", params={"q": "plain"}, headers=h)
    titles = [p["title"] for p in r.json()["prompts"]]
    assert titles == ["plain prompt"], titles


# ---------------------------------------------------------------------------
# 4. Secret scrub + labelled PII
# ---------------------------------------------------------------------------

def test_scrub_new_shapes_both_lists():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    leaks = [
        "network key is abc12345",
        "WPA key: abc12345xyz",
        "preshared key abc12345xyz",
        "PSK=abc12345xyz",
        "wifi key abc12345",
        "otp 123456",
        "2fa 123456",
        "authenticator code 123456",
        "atm pin 1234",
        "pwd abc12345",
        "passcode abc12345",
        "secret answer abc12345",
        "security answer: fluffy123",
        "backup codes: 1234-5678 9012-3456",
        "recovery codes 12345678 87654321",
        "private key 0x" + "a1" * 32,
        "bitbucket ATCTT3xFfGN0" + "A" * 40,
        "whatsapp EAAG" + "A" * 50,
        "kaggle KGAT_" + "a" * 32,
    ]
    for text in leaks:
        assert "abc12345" not in redact_error_message(text), text
        assert "123456" not in redact_error_message(text), text
        assert "REDACTED" in redact_error_message(text), text
        assert "REDACTED" in redact_secrets(text), text
    # The plural code list loses every code, not just the first.
    out = redact_error_message("backup codes: 1234-5678 9012-3456")
    assert "9012" not in out, out
    survivors = [
        "network key is required",
        "otp is required",
        "private key file is missing",
        "wifi is down",
        "2fa is enabled",
        "passcode is required",
        "security answer is required",
        "backup codes are shown once",
        "access key rotation policy",
        "wpa3 is supported",
    ]
    for text in survivors:
        assert redact_error_message(text) == text, text
        assert redact_secrets(text) == text, text


def test_labelled_identity_numbers_fully_redacted():
    from backend.response_events import redact_secrets_and_pii

    for text, fragment in [
        ("passport number X1234567", "X1234567"),
        ("passport: A12345678", "A12345678"),
        ("driving licence DL1234567890123", "DL1234567890123"),
        ("voter id ABC1234567", "ABC1234567"),
        ("ifsc HDFC0001234", "HDFC0001234"),
        ("ifsc code is HDFC0001234", "HDFC0001234"),
    ]:
        out = redact_secrets_and_pii(text)
        assert fragment not in out, (text, out)
        assert fragment[:2] not in out, (text, out)
    for text in ("passport is required",
                 "driving licence is required",
                 "the voter id card office"):
        assert redact_secrets_and_pii(text) == text, text
