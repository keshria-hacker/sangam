"""P7-2 — security foundation: personal API tokens + TOTP 2FA.

Ideas from the peer survey (scoped personal tokens; TOTP enrolment with
recovery codes); implementation is Sangam's own, stdlib TOTP (RFC 4226/
6238), no new dependency. API tests use the sync TestClient pattern from
test_p3_66_gotify.py.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import os
import struct
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

PASSWORD = "StrongPass123!"


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p72.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p72_user"):
    creds = {"username": username, "password": PASSWORD}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _create_pat(client, h, scopes=("read",), name="script", **extra):
    r = client.post(
        "/api/security/api-tokens",
        json={"name": name, "scopes": list(scopes), **extra},
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _totp_code(secret_b32, at=None, offset=0):
    counter = int((at if at is not None else time.time()) // 30) + offset
    key = base64.b32decode(secret_b32)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = digest[-1] & 0x0F
    return f"{(struct.unpack('>I', digest[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def _wrong_code(secret_b32):
    valid = {_totp_code(secret_b32, offset=d) for d in (-1, 0, 1)}
    for candidate in ("000000", "111111", "222222", "333333", "444444", "555555"):
        if candidate not in valid:
            return candidate
    raise AssertionError("unreachable")


def _enroll_and_enable(client, h):
    r = client.post("/api/security/totp/enroll", json={"password": PASSWORD}, headers=h)
    assert r.status_code == 200, r.text
    enroll = r.json()
    verified_code = _totp_code(enroll["secret"])
    r = client.post(
        "/api/security/totp/verify",
        json={"code": verified_code},
        headers=h,
    )
    assert r.status_code == 200, r.text
    return enroll, r.json(), verified_code


# ---------------------------------------------------------------------------
# Personal API tokens
# ---------------------------------------------------------------------------


def test_pat_create_shows_token_once_and_list_never_returns_it(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    created = _create_pat(client, h, scopes=("read", "chat"), expires_in_days=30)
    assert created["token"].startswith("sg_pat_")
    assert created["scopes"] == ["read", "chat"]
    assert created["expires_at"] is not None
    assert created["last_used_at"] is None

    r = client.get("/api/security/api-tokens", headers=h)
    assert r.status_code == 200, r.text
    rows = r.json()["tokens"]
    assert len(rows) == 1
    assert "token" not in rows[0]
    assert created["token"] not in r.text
    assert rows[0]["prefix"] == created["token"][:12]


def test_pat_stored_hashed_only(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    created = _create_pat(client, h)

    async def _row():
        from backend.account_security import PersonalApiToken
        from backend.database import AsyncSessionLocal
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(PersonalApiToken))).scalars().first()

    row = asyncio.run(_row())
    assert row is not None
    assert row.token_hash == hashlib.sha256(created["token"].encode()).hexdigest()
    assert created["token"] not in str(row.__dict__.values())


def test_pat_validation_rejects_bad_scope_and_expiry(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    for payload in (
        {"name": "x", "scopes": []},
        {"name": "x", "scopes": ["root"]},
        {"name": "", "scopes": ["read"]},
        {"name": "x", "scopes": ["read"], "expires_in_days": 0},
        {"name": "x", "scopes": ["read"], "expires_in_days": 99999},
    ):
        r = client.post("/api/security/api-tokens", json=payload, headers=h)
        assert r.status_code == 422, (payload, r.text)


def test_pat_read_scope_allows_get_blocks_writes(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    pat = _create_pat(client, h, scopes=("read",))
    assert client.get("/api/chats", headers=_bearer(pat["token"])).status_code == 200
    r = client.post("/api/chats", json={"title": "nope", "model": "ollama:test-model"}, headers=_bearer(pat["token"]))
    assert r.status_code == 403, r.text


def test_pat_chat_scope_can_create_chat_but_not_settings(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    pat = _create_pat(client, h, scopes=("chat",))
    r = client.post("/api/chats", json={"title": "via pat", "model": "ollama:test-model"}, headers=_bearer(pat["token"]))
    assert r.status_code in (200, 201), r.text
    r = client.put("/api/user/settings", json={}, headers=_bearer(pat["token"]))
    assert r.status_code == 403, r.text


def test_pat_admin_lite_writes_but_never_security_or_provider_keys(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    pat = _create_pat(client, h, scopes=("admin-lite",))
    ph = _bearer(pat["token"])
    # Ordinary write works.
    assert client.post("/api/chats", json={"title": "admin", "model": "ollama:test-model"}, headers=ph).status_code in (200, 201)
    # A PAT must never mint/revoke tokens, touch 2FA, or set provider keys —
    # that would let a leaked token make itself permanent.
    assert client.get("/api/security/api-tokens", headers=ph).status_code == 403
    assert client.post(
        "/api/security/api-tokens", json={"name": "evil", "scopes": ["admin-lite"]}, headers=ph
    ).status_code == 403
    assert client.get("/api/security/totp", headers=ph).status_code == 403
    assert client.put(
        "/api/settings/providers/openai/key", json={"api_key": "sk-x"}, headers=ph
    ).status_code == 403
    assert client.post("/api/devices/pairing/start", json={}, headers=ph).status_code == 403
    assert client.post("/api/auth/logout", headers=ph).status_code == 403
    # Identity check is fine for any scope.
    r = client.get("/api/auth/me", headers=ph)
    assert r.status_code == 200 and r.json()["username"] == "p72_user"


def test_pat_revoke_and_expiry_and_last_used(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    pat = _create_pat(client, h)
    assert client.get("/api/chats", headers=_bearer(pat["token"])).status_code == 200
    rows = client.get("/api/security/api-tokens", headers=h).json()["tokens"]
    assert rows[0]["last_used_at"] is not None

    r = client.delete(f"/api/security/api-tokens/{pat['id']}", headers=h)
    assert r.status_code == 204, r.text
    r = client.get("/api/chats", headers=_bearer(pat["token"]))
    assert r.status_code == 401 and r.json()["detail"] == "token_revoked"

    # Expired token: backdate the row, then it must 401 as expired.
    pat2 = _create_pat(client, h, name="old")

    async def _expire():
        from datetime import UTC, datetime, timedelta

        from backend.account_security import PersonalApiToken
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            row = await db.get(PersonalApiToken, pat2["id"])
            row.expires_at = datetime.now(UTC) - timedelta(days=1)
            await db.commit()

    asyncio.run(_expire())
    r = client.get("/api/chats", headers=_bearer(pat2["token"]))
    assert r.status_code == 401 and r.json()["detail"] == "token_expired"


def test_pat_wrong_owner_revoke_is_404(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    pat = _create_pat(client, h)
    assert client.delete("/api/security/api-tokens/does-not-exist", headers=h).status_code == 404

    # Second account seeded directly (registration is single-account):
    # its session must not see or revoke the first account's token.
    async def _seed_other():
        from datetime import UTC, datetime, timedelta

        from backend.auth import _hash_password, _hash_token
        from backend.database import AsyncSessionLocal
        from backend.models import AuthSession, User

        async with AsyncSessionLocal() as db:
            other = User(
                username="other_user",
                password_salt="ab" * 16,
                password_hash=_hash_password(PASSWORD, "ab" * 16),
            )
            db.add(other)
            await db.flush()
            db.add(AuthSession(
                user_id=other.id,
                token_hash=_hash_token("other-session-token"),
                expires_at=datetime.now(UTC) + timedelta(days=1),
            ))
            await db.commit()

    asyncio.run(_seed_other())
    # Cookie auth outranks a non-PAT bearer token (existing semantics),
    # so drop the first account's cookies before acting as the second.
    client.cookies.clear()
    oh = _bearer("other-session-token")
    assert client.get("/api/security/api-tokens", headers=oh).json()["tokens"] == []
    assert client.delete(f"/api/security/api-tokens/{pat['id']}", headers=oh).status_code == 404
    # Still usable by its owner afterwards.
    assert client.get("/api/chats", headers=_bearer(pat["token"])).status_code == 200


# ---------------------------------------------------------------------------
# TOTP core (RFC 6238 vectors via the module API)
# ---------------------------------------------------------------------------


def test_totp_rfc6238_vectors():
    from backend.account_security import totp_code_at

    # RFC 6238 Appendix B, SHA-1 seed "12345678901234567890", 8-digit
    # values truncated to 6: T=59 -> 94287082, T=1111111109 -> 07081804.
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp_code_at(secret, 59) == "287082"
    assert totp_code_at(secret, 1111111109) == "081804"


# ---------------------------------------------------------------------------
# TOTP enrolment / login / recovery / disable
# ---------------------------------------------------------------------------


def test_totp_enroll_requires_password_and_verify_enables_with_recovery_codes(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    assert client.get("/api/security/totp", headers=h).json()["enabled"] is False

    r = client.post("/api/security/totp/enroll", json={"password": "WrongPass123!"}, headers=h)
    assert r.status_code == 401, r.text

    r = client.post("/api/security/totp/enroll", json={"password": PASSWORD}, headers=h)
    assert r.status_code == 200, r.text
    enroll = r.json()
    assert enroll["otpauth_uri"].startswith("otpauth://totp/")
    assert enroll["secret"] in enroll["otpauth_uri"]
    # Not enabled until verified: login still works without a code.
    assert client.get("/api/security/totp", headers=h).json() == {
        "enabled": False, "pending": True, "recovery_codes_remaining": 0,
    }

    r = client.post(
        "/api/security/totp/verify", json={"code": _wrong_code(enroll["secret"])}, headers=h
    )
    assert r.status_code == 401, r.text
    assert client.get("/api/security/totp", headers=h).json()["enabled"] is False

    r = client.post(
        "/api/security/totp/verify", json={"code": _totp_code(enroll["secret"])}, headers=h
    )
    assert r.status_code == 200, r.text
    codes = r.json()["recovery_codes"]
    assert len(codes) == 8 and len(set(codes)) == 8
    status = client.get("/api/security/totp", headers=h).json()
    assert status == {"enabled": True, "pending": False, "recovery_codes_remaining": 8}

    # Re-enrolling while enabled is refused; recovery codes are hashed at rest.
    r = client.post("/api/security/totp/enroll", json={"password": PASSWORD}, headers=h)
    assert r.status_code == 409, r.text

    async def _stored():
        from backend.account_security import TotpCredential, TotpRecoveryCode
        from backend.database import AsyncSessionLocal
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            cred = (await db.execute(select(TotpCredential))).scalars().first()
            rows = (await db.execute(select(TotpRecoveryCode))).scalars().all()
            return cred, rows

    cred, rows = asyncio.run(_stored())
    assert enroll["secret"].encode() not in bytes(cred.secret_encrypted)
    stored_hashes = {row.code_hash for row in rows}
    for code in codes:
        assert code not in stored_hashes
        normalized = code.replace("-", "").upper()
        assert hashlib.sha256(normalized.encode()).hexdigest() in stored_hashes


def test_login_requires_totp_when_enabled_and_rejects_replay(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    enroll, _, verified_code = _enroll_and_enable(client, h)
    creds = {"username": "p72_user", "password": PASSWORD}

    r = client.post("/api/auth/login", json=creds)
    assert r.status_code == 401 and r.json()["detail"] == "totp_required", r.text

    r = client.post("/api/auth/login", json={**creds, "totp_code": _wrong_code(enroll["secret"])})
    assert r.status_code == 401 and r.json()["detail"] != "totp_required", r.text

    # Replay the exact value used at enrollment even if a 30-second
    # boundary passed during the preceding login attempts.
    r = client.post("/api/auth/login", json={**creds, "totp_code": verified_code})
    assert r.status_code == 401, r.text
    r = client.post(
        "/api/auth/login", json={**creds, "totp_code": _totp_code(enroll["secret"], offset=1)}
    )
    assert r.status_code == 200, r.text
    assert r.json()["access_token"]


def test_recovery_code_logs_in_once_only(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    _, verified, _ = _enroll_and_enable(client, h)
    code = verified["recovery_codes"][0]
    creds = {"username": "p72_user", "password": PASSWORD, "totp_code": code}
    assert client.post("/api/auth/login", json=creds).status_code == 200
    r = client.post("/api/auth/login", json=creds)
    assert r.status_code == 401, r.text
    # Remaining count drops by exactly one (checked via the new session).
    r = client.post(
        "/api/auth/login",
        json={"username": "p72_user", "password": PASSWORD,
              "totp_code": verified["recovery_codes"][1]},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    nh = {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}
    assert client.get("/api/security/totp", headers=nh).json()["recovery_codes_remaining"] == 6


def test_totp_disable_requires_password_and_code(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    enroll, _, _ = _enroll_and_enable(client, h)

    r = client.post(
        "/api/security/totp/disable",
        json={"password": "WrongPass123!", "code": _totp_code(enroll["secret"], offset=1)},
        headers=h,
    )
    assert r.status_code == 401, r.text
    r = client.post(
        "/api/security/totp/disable",
        json={"password": PASSWORD, "code": _wrong_code(enroll["secret"])},
        headers=h,
    )
    assert r.status_code == 401, r.text
    assert client.get("/api/security/totp", headers=h).json()["enabled"] is True

    r = client.post(
        "/api/security/totp/disable",
        json={"password": PASSWORD, "code": _totp_code(enroll["secret"], offset=1)},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert client.get("/api/security/totp", headers=h).json()["enabled"] is False
    # Login is password-only again.
    r = client.post("/api/auth/login", json={"username": "p72_user", "password": PASSWORD})
    assert r.status_code == 200, r.text


def test_totp_verify_attempts_are_rate_limited(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/security/totp/enroll", json={"password": PASSWORD}, headers=h)
    secret = r.json()["secret"]
    statuses = [
        client.post(
            "/api/security/totp/verify", json={"code": _wrong_code(secret)}, headers=h
        ).status_code
        for _ in range(7)
    ]
    assert 429 in statuses, statuses
    assert statuses[0] == 401


def test_password_reset_clears_totp_and_revokes_pats(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    _enroll_and_enable(client, h)
    pat = _create_pat(client, h, scopes=("admin-lite",))

    r = client.post("/api/auth/forgot-password", json={"username": "p72_user"})
    reset_token = r.json()["reset_token"]
    assert reset_token
    r = client.post(
        "/api/auth/reset-password",
        json={"reset_token": reset_token, "new_password": "NewStrongPass456!"},
    )
    assert r.status_code == 200, r.text

    # PAT revoked, TOTP cleared: new password alone logs in.
    assert client.get("/api/chats", headers=_bearer(pat["token"])).status_code == 401
    r = client.post("/api/auth/login", json={"username": "p72_user", "password": "NewStrongPass456!"})
    assert r.status_code == 200, r.text
