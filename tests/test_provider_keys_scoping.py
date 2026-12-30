"""Provider-keys scoping batch (SG-0094 / SG-0147).

Provider keys used to be global: one ``ProviderKey`` row per provider,
no owner column, readable (masked), overwritable and deletable by any
authenticated account, and resolved for every account's LLM calls.
This batch proves the per-account scoping:

* a key stored by Alice is stored/used/deleted only by Alice; Bob
  cannot read (his list shows no masked fragment of it), use,
  overwrite, or delete it;
* a legacy (ownerless, pre-scoping) row is never resolved, is listed
  as legacy-only with no masked fragment, is deletable by any
  authenticated account, and a re-PUT creates an owned row for the
  putter (the legacy row stays in place);
* resolution is own DB key -> operator env key -> no key; the env
  fallback fires only when the caller has no own key;
* the OAuth callback stores the user id from the verified state token
  (it used to discard it) and disconnect deletes only the caller's row;
* gateway status/config/sync resolve through the user-scoped resolver;
* key set/delete writes a ``provider_key.set`` / ``provider_key.delete``
  audit row; refusals write nothing;
* unauthenticated requests are 401.

All keys in this file are fake test values. No live data, no public
internet (the refresh endpoint is only exercised for the 400 path,
which returns before any network call).

SAFETY: same pattern as test_legacy_phase2_chats_claim.py — per-test
tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1 before
backend imports.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import secrets
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.connectors_routes  # noqa: E402,F401 — registers connector routes
import backend.api_routes.gateway_routes  # noqa: E402,F401 — registers gateway routes
import backend.api_routes.providers_routes  # noqa: E402,F401 — registers provider-key routes
import backend.security_guardrails  # noqa: E402,F401 — registers security_audit table
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"

ALICE_KEY = ('sk-fake-' + 'a' * 17)
BOB_KEY = ('sk-fake-' + 'b' * 15)
LEGACY_KEY = ('sk-fake-' + 'c' * 18)
ENV_KEY = ('sk-fake-' + 'd' * 15)


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        "sqlite+aiosqlite:" + "//" + f"/{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    # OPT-3 (found by the neighbour run): the module-level
    # os.environ.setdefault("MASTER_KEY", ...) above only helps if no
    # earlier-collected file imported backend.config first — settings
    # is constructed once at import, so a later setdefault leaves
    # settings.MASTER_KEY None and every key write 503s. Apply the key
    # to the settings object too, like DATABASE_URL/UPLOAD_DIR.
    monkeypatch.setattr(settings, "MASTER_KEY", os.environ["MASTER_KEY"])
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_client(client, username):
    from backend.auth import _hash_password
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other = TestClient(client.app)
    other.__enter__()
    r = other.post("/api/auth/login",
                   json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    return other, {"Authorization": f"Bearer {data['access_token']}",
                   "X-CSRF-Token": data["csrf_token"]}


def _user_id(username):
    from backend.models import User
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username))
            return user.id

    return asyncio.run(_run())


def _key_rows(provider_id):
    from backend.models import ProviderKey
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(
                select(ProviderKey).where(ProviderKey.provider_id == provider_id)
            )).scalars().all()
            return [(row.provider_id, row.user_id) for row in rows]

    return asyncio.run(_run())


def _seed_key(provider_id, user_id, api_key):
    from backend.models import ProviderKey

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(ProviderKey(provider_id=provider_id, user_id=user_id, api_key=api_key))
            await db.commit()

    asyncio.run(_run())


def _resolve(provider_id, user_id):
    from backend import llm

    async def _run():
        async with AsyncSessionLocal() as db:
            return await llm.resolve_api_key(provider_id, db, user_id=user_id)

    return asyncio.run(_run())


def _audit_rows(provider_id, action):
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(
                select(SecurityAudit).where(
                    SecurityAudit.run_id == provider_id,
                    SecurityAudit.action == action,
                )
            )).scalars().all()
            return [(row.user_id, row.action, row.summary) for row in rows]

    return asyncio.run(_run())


def _list_entry(client, headers, provider_id):
    r = client.get("/api/settings/providers", headers=headers)
    assert r.status_code == 200, r.text
    return next(e for e in r.json() if e["provider_id"] == provider_id)


# ---------------------------------------------------------------------------
# Own key: stored / listed / used / deleted only by its owner
# ---------------------------------------------------------------------------

def test_own_key_only_visible_to_owner(client):
    alice = _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")
    r = client.put("/api/settings/providers/openai/key", headers=alice,
                   json={"api_key": ALICE_KEY})
    assert r.status_code == 200, r.text
    assert r.json()["masked_key"] == f"{ALICE_KEY[:6]}···{ALICE_KEY[-4:]}"
    assert r.json()["legacy"] is False

    entry = _list_entry(client, alice, "openai")
    assert entry["linked"] is True and entry["masked_key"] == f"{ALICE_KEY[:6]}···{ALICE_KEY[-4:]}"
    assert entry["legacy"] is False

    # Bob's list shows no masked fragment of Alice's key at all.
    bob_entry = _list_entry(bob_client, bob, "openai")
    assert bob_entry["linked"] is False
    assert bob_entry["masked_key"] is None
    assert bob_entry["legacy"] is False
    assert ALICE_KEY[:6] not in json.dumps(bob_client.get(
        "/api/settings/providers", headers=bob).json())


def test_other_account_cannot_use_or_overwrite(client):
    alice = _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")
    client.put("/api/settings/providers/openai/key", headers=alice,
               json={"api_key": ALICE_KEY})
    assert _resolve("openai", _user_id("alice")) == ALICE_KEY
    assert _resolve("openai", _user_id("bob")) is None

    # Bob's PUT creates Bob's own row; Alice's key still resolves for her.
    r = bob_client.put("/api/settings/providers/openai/key", headers=bob,
                       json={"api_key": BOB_KEY})
    assert r.status_code == 200, r.text
    assert _resolve("openai", _user_id("alice")) == ALICE_KEY
    assert _resolve("openai", _user_id("bob")) == BOB_KEY
    assert sorted(_key_rows("openai"), key=lambda r: (r[0], r[1] or "")) == sorted(
        [("openai", _user_id("alice")), ("openai", _user_id("bob"))],
        key=lambda r: (r[0], r[1] or ""))

    # Refresh (the live model-listing path) refuses Bob's use of Alice's
    # key only when he has none of his own: with his own key it would
    # call out, so instead prove the no-key 400 on a fresh provider.
    r = bob_client.get("/api/settings/providers/anthropic/models/refresh", headers=bob)
    assert r.status_code == 400, r.text
    assert "No API key linked" in r.text


def test_other_account_cannot_delete_owners_key(client):
    alice = _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")
    client.put("/api/settings/providers/openai/key", headers=alice,
               json={"api_key": ALICE_KEY})
    assert len(_audit_rows("openai", "provider_key.set")) == 1

    # Bob's DELETE is a 204 no-op for Alice's row: it survives, still
    # resolves for Alice, and writes no audit row.
    r = bob_client.delete("/api/settings/providers/openai/key", headers=bob)
    assert r.status_code == 204, r.text
    assert _resolve("openai", _user_id("alice")) == ALICE_KEY
    assert _key_rows("openai") == [("openai", _user_id("alice"))]
    assert _audit_rows("openai", "provider_key.delete") == []

    # Alice's own DELETE removes it, audited once.
    r = client.delete("/api/settings/providers/openai/key", headers=alice)
    assert r.status_code == 204, r.text
    assert _resolve("openai", _user_id("alice")) is None
    assert _key_rows("openai") == []
    rows = _audit_rows("openai", "provider_key.delete")
    assert len(rows) == 1 and rows[0][0] == _user_id("alice")
    assert ALICE_KEY not in rows[0][2]


def test_put_replaces_own_key_only(client):
    alice = _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")
    client.put("/api/settings/providers/openai/key", headers=alice,
               json={"api_key": ALICE_KEY})
    bob_client.put("/api/settings/providers/openai/key", headers=bob,
                   json={"api_key": BOB_KEY})
    r = client.put("/api/settings/providers/openai/key", headers=alice,
                   json={"api_key": ('sk-fake-' + 'e' * 17)})
    assert r.status_code == 200, r.text
    assert _resolve("openai", _user_id("alice")) == ('sk-fake-' + 'e' * 17)
    assert _resolve("openai", _user_id("bob")) == BOB_KEY


# ---------------------------------------------------------------------------
# Legacy rows: never resolved, legacy-only listing, deletable, re-enterable
# ---------------------------------------------------------------------------

def test_legacy_row_never_resolved_and_listed_legacy_only(client):
    alice = _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")
    _seed_key("openai", None, LEGACY_KEY)
    assert _resolve("openai", _user_id("alice")) is None
    assert _resolve("openai", _user_id("bob")) is None

    for c, h in ((client, alice), (bob_client, bob)):
        entry = _list_entry(c, h, "openai")
        assert entry["linked"] is True
        assert entry["legacy"] is True
        # No masked fragment of a key the viewer does not own — not
        # even the 6+4 chars the old global list used to show.
        assert entry["masked_key"] is None
        assert LEGACY_KEY[:6] not in json.dumps(c.get("/api/settings/providers", headers=h).json())
        assert LEGACY_KEY[-4:] not in json.dumps(c.get("/api/settings/providers", headers=h).json())


def test_legacy_row_deletable_by_any_account(client):
    _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")
    _seed_key("openai", None, LEGACY_KEY)
    r = bob_client.delete("/api/settings/providers/openai/key", headers=bob)
    assert r.status_code == 204, r.text
    assert _key_rows("openai") == []
    rows = _audit_rows("openai", "provider_key.delete")
    assert len(rows) == 1 and rows[0][0] == _user_id("bob")


def test_reput_after_legacy_creates_owned_row(client):
    alice = _auth_headers(client, "alice")
    _seed_key("openai", None, LEGACY_KEY)
    r = client.put("/api/settings/providers/openai/key", headers=alice,
                   json={"api_key": ALICE_KEY})
    assert r.status_code == 200, r.text
    # Re-entry, not silent re-assignment: the legacy row stays in
    # place next to the new owned row, and resolution uses the owned one.
    assert sorted(_key_rows("openai"), key=lambda r: (r[0], r[1] or "")) == sorted(
        [("openai", None), ("openai", _user_id("alice"))],
        key=lambda r: (r[0], r[1] or ""))
    assert _resolve("openai", _user_id("alice")) == ALICE_KEY
    entry = _list_entry(client, alice, "openai")
    assert entry["legacy"] is False
    assert entry["masked_key"] == f"{ALICE_KEY[:6]}···{ALICE_KEY[-4:]}"


# ---------------------------------------------------------------------------
# Env fallback: operator key only when the caller has no own key
# ---------------------------------------------------------------------------

def test_env_fallback_only_without_own_key(client, monkeypatch):
    alice = _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", ENV_KEY)
    client.put("/api/settings/providers/openai/key", headers=alice,
               json={"api_key": ALICE_KEY})
    assert _resolve("openai", _user_id("alice")) == ALICE_KEY
    assert _resolve("openai", _user_id("bob")) == ENV_KEY
    # With no user context at all (background work), env only.
    assert _resolve("openai", None) == ENV_KEY


def test_no_key_no_env_resolves_to_none(client):
    alice = _auth_headers(client, "alice")
    assert _resolve("openai", _user_id("alice")) is None
    r = client.get("/api/settings/providers/openai/models/refresh", headers=alice)
    assert r.status_code == 400, r.text


# ---------------------------------------------------------------------------
# Gateway: user-scoped resolution (was a direct DB read, no env fallback)
# ---------------------------------------------------------------------------

def test_gateway_status_is_user_scoped(client):
    alice = _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")
    r = client.post("/api/gateway/config", headers=alice,
                    json={"api_key": ('sk-fake-' + 'f' * 18)})
    assert r.status_code == 200, r.text
    assert r.json()["has_key"] is True
    r = bob_client.get("/api/gateway/status", headers=bob)
    assert r.status_code == 200, r.text
    assert r.json()["has_key"] is False
    r = bob_client.post("/api/gateway/sync", headers=bob)
    assert r.status_code == 400, r.text


def test_gateway_config_stores_owned_row(client):
    alice = _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")
    _seed_key("gateway", None, ('sk-fake-' + 'g' * 19))
    client.post("/api/gateway/config", headers=alice,
                json={"api_key": ('sk-fake-' + 'f' * 18)})
    assert sorted(_key_rows("gateway"), key=lambda r: (r[0], r[1] or "")) == sorted(
        [("gateway", None), ("gateway", _user_id("alice"))],
        key=lambda r: (r[0], r[1] or ""))
    assert _resolve("gateway", _user_id("alice")) == ('sk-fake-' + 'f' * 18)
    assert _resolve("gateway", _user_id("bob")) is None


def test_startup_migrates_owned_omniroute_keys_to_gateway(tmp_path, monkeypatch):
    from backend.auth import _hash_password
    from backend.models import ProviderKey, User
    from backend.provider_keys import list_pool_rows
    from sqlalchemy import select

    client = _api_client(tmp_path, monkeypatch)

    async def _seed():
        async with AsyncSessionLocal() as db:
            owners = []
            for username in ("legacy-alice", "legacy-bob"):
                salt = secrets.token_hex(16)
                owner = User(username=username, password_salt=salt,
                             password_hash=_hash_password("StrongPass123!", salt))
                db.add(owner)
                owners.append(owner)
            await db.flush()
            db.add_all([
                ProviderKey(provider_id="omniroute", user_id=owners[0].id,
                            api_key=ALICE_KEY),
                ProviderKey(provider_id="omniroute", user_id=owners[0].id,
                            api_key=BOB_KEY),
                ProviderKey(provider_id="omniroute", user_id=owners[1].id,
                            api_key=ENV_KEY),
            ])
            await db.commit()
            return [owner.id for owner in owners]

    alice_id, bob_id = asyncio.run(_seed())
    with client as started:
        assert started.get("/health").status_code == 200

    async def _read():
        async with AsyncSessionLocal() as db:
            alice = await list_pool_rows(db, "gateway", alice_id)
            bob = await list_pool_rows(db, "gateway", bob_id)
            old = await db.execute(
                select(ProviderKey).where(
                    ProviderKey.provider_id == "omniroute"
                )
            )
            return len(alice), len(bob), len(old.scalars().all())

    assert asyncio.run(_read()) == (2, 1, 0)
    assert _resolve("gateway", alice_id) in {ALICE_KEY, BOB_KEY}
    assert _resolve("gateway", bob_id) == ENV_KEY


# ---------------------------------------------------------------------------
# OAuth: callback stores the user from the verified state token
# ---------------------------------------------------------------------------

class _FakeTokenResponse:
    status_code = 200

    def json(self):
        return {"access_token": "fake-oauth-token-alice",
                "refresh_token": "fake-oauth-refresh-alice",
                "expires_in": 3600, "token_type": "Bearer"}


class _FakeAsyncClient:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, *_args, **_kwargs):
        return _FakeTokenResponse()


def test_oauth_callback_stores_user_and_disconnect_is_scoped(client, monkeypatch):
    import httpx

    monkeypatch.setenv("OAUTH_GITHUB_CLIENT_ID", "fake-client-id")
    monkeypatch.setenv("OAUTH_GITHUB_CLIENT_SECRET", "fake-client-secret")
    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
    # FIX10-SEC: the token exchange now goes through the
    # SSRF-pinned fetcher, so patch that seam (and its DNS
    # resolution) instead of httpx.AsyncClient — patching only
    # httpx let the test attempt a real token exchange (502).
    from backend import ingest_url

    async def _fake_resolve(url):
        return url

    async def _fake_pinned(_target, _method, **_kwargs):
        return _FakeTokenResponse()

    monkeypatch.setattr(ingest_url, "resolve_configured_url_async",
                        _fake_resolve)
    monkeypatch.setattr(ingest_url, "pinned_request", _fake_pinned)
    alice = _auth_headers(client, "alice")
    bob_client, bob = _second_client(client, "bob")

    r = client.get("/api/connectors/github/authorize", headers=alice)
    assert r.status_code == 200, r.text
    state = r.json()["state"]
    r = client.get(f"/api/connectors/github/callback?code=fake-code&state={state}")
    assert r.status_code == 200, r.text
    # P4-B1 (P1-5): the callback now reports tools_registered.
    assert r.json() == {"connected": True, "connector": "github", "tools_registered": True}
    assert _key_rows("oauth:github") == [("oauth:github", _user_id("alice"))]

    r = client.get("/api/connectors", headers=alice)
    assert r.status_code == 200, r.text
    assert next(c for c in r.json()["connectors"] if c["name"] == "github")["connected"] is True
    r = bob_client.get("/api/connectors", headers=bob)
    assert next(c for c in r.json()["connectors"] if c["name"] == "github")["connected"] is False

    # Bob cannot disconnect Alice's connection.
    r = bob_client.delete("/api/connectors/github", headers=bob)
    assert r.status_code == 404, r.text
    assert _key_rows("oauth:github") == [("oauth:github", _user_id("alice"))]
    r = client.delete("/api/connectors/github", headers=alice)
    assert r.status_code == 200, r.text
    assert _key_rows("oauth:github") == []


# ---------------------------------------------------------------------------
# Unauthenticated, inventory, and the startup PK rebuild
# ---------------------------------------------------------------------------

def test_unauthenticated_key_routes_401(client):
    assert client.get("/api/settings/providers").status_code == 401
    assert client.put("/api/settings/providers/openai/key",
                      json={"api_key": "sk-fake-noauth-0001"}).status_code == 401
    assert client.delete("/api/settings/providers/openai/key").status_code == 401
    assert client.get("/api/gateway/status").status_code == 401
    assert client.get("/api/connectors").status_code == 401


def test_inventory_counts_owned_keys_known_and_legacy_unknown(tmp_path):
    import sqlite3

    from backend.legacy_inventory import inventory_database

    db_path = tmp_path / "inv.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE provider_keys (provider_id VARCHAR(32) NOT NULL, "
        "user_id VARCHAR(12), api_key_encrypted BLOB NOT NULL, "
        "updated_at DATETIME, PRIMARY KEY (provider_id, user_id))")
    conn.execute("CREATE TABLE users (id VARCHAR(12) PRIMARY KEY)")
    conn.execute("INSERT INTO users VALUES ('aaaaaaaaaaaa')")
    conn.execute("INSERT INTO users VALUES ('bbbbbbbbbbbb')")
    conn.execute("INSERT INTO provider_keys VALUES ('openai', 'aaaaaaaaaaaa', x'00', NULL)")
    conn.execute("INSERT INTO provider_keys VALUES ('anthropic', 'bbbbbbbbbbbb', x'01', NULL)")
    conn.execute("INSERT INTO provider_keys VALUES ('groq', NULL, x'02', NULL)")
    conn.commit()
    conn.close()
    cats = inventory_database(db_path)["categories"]["provider_keys"]
    assert cats["total"] == 3
    assert cats["known"] == 2
    assert cats["inferable"] == 0
    assert cats["unknown"] == 1


def test_startup_pk_rebuild_upgrades_old_single_column_table(tmp_path):
    """An existing DB with the old single-column PK gains the P7-5
    pool shape on startup (``init_db``), so a second account — and a
    second key for the same account — can store a key for the same
    provider. Rows copy verbatim."""
    from backend.database import _rebuild_provider_keys_pk
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    db_path = tmp_path / "old.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    async def _run():
        async with engine.begin() as conn:
            await conn.execute(text(
                "CREATE TABLE provider_keys ("
                "provider_id VARCHAR(32) NOT NULL, "
                "api_key_encrypted BLOB NOT NULL, "
                "updated_at DATETIME, PRIMARY KEY (provider_id))"))
            await conn.execute(text(
                "INSERT INTO provider_keys VALUES ('openai', x'00', NULL)"))
            await _rebuild_provider_keys_pk(conn)
            # Two owners for the same provider, plus a legacy row,
            # plus a second pool key for the first owner (P7-5).
            for key_id, owner, blob in (
                    ("keyaaaaaaaa1", "aaaaaaaaaaaa", "01"),
                    ("keybbbbbbbb1", "bbbbbbbbbbbb", "02"),
                    ("keyaaaaaaaa2", "aaaaaaaaaaaa", "03")):
                await conn.execute(text(
                    "INSERT INTO provider_keys (id, provider_id, user_id, "
                    "api_key_encrypted, label, priority, enabled, "
                    "consecutive_failures) VALUES "
                    f"('{key_id}', 'openai', '{owner}', x'{blob}', '', 0, 1, 0)"))
            rows = (await conn.execute(
                text("SELECT provider_id, user_id FROM provider_keys ORDER BY user_id")
            )).fetchall()
            return [(r[0], r[1]) for r in rows]

    rows = asyncio.run(_run())
    assert rows == [("openai", None), ("openai", "aaaaaaaaaaaa"),
                    ("openai", "aaaaaaaaaaaa"), ("openai", "bbbbbbbbbbbb")]
