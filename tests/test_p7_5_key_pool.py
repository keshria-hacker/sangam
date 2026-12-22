"""Phase 7 P7-5 — routing resilience (OmniRoute ADAPT, MIT).

Proves behaviour, not just config:

- an account holds a POOL of keys per provider (labels, priority,
  enabled), listed masked with honest per-key state; another
  account cannot see/edit/delete them;
- selection is priority, then least-recently-used (rotation),
  skipping disabled / terminal / cooled / model-locked keys, with
  the operator env key as the last connection;
- a 429 benches only that connection for that account (sibling keys
  and other accounts keep serving; the provider is NOT globally
  cooled); auth-invalid and credits-exhausted go terminal and stop
  being retried until re-enabled/replaced; model-not-found and
  access-denied lock only (connection, model);
- the live llm loop rotates to a sibling key on the same model
  before cross-provider fallback, and gives an honest
  all-unavailable error (no provider call) when every key is dead;
- the startup rebuild migrates composite-PK rows to the pool shape
  preserving the existing key;
- GET /api/routing/health reports the caller's connections.

No live providers, no network, fake keys only.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

import httpx  # noqa: E402
import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.providers_routes  # noqa: E402,F401
import backend.api_routes.routing_routes  # noqa: E402,F401
import backend.security_guardrails  # noqa: E402,F401
from backend import llm  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.providers import fallback_chain as fallback_chain_module  # noqa: E402
from backend.providers.fallback_chain import FallbackChain  # noqa: E402
from backend.response_events import ResponseEventBuilder, normalize_error  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

KEY_ONE = "sk-poolkey-one-1111"
KEY_TWO = "sk-poolkey-two-2222"
KEY_THREE = "sk-poolkey-three-3333"
ENV_KEY = "sk-envkey-operator-9999"
MODEL = "openai::gpt-test"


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
    monkeypatch.setattr(settings, "MASTER_KEY", os.environ["MASTER_KEY"])
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


@pytest.fixture
def fresh_chain(monkeypatch):
    chain = FallbackChain()
    chain.configure(["openai", "provider-b"])
    monkeypatch.setattr(
        fallback_chain_module, "get_fallback_chain", lambda: chain)
    return chain


def _auth(client, username):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client, username):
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
            user = await db.scalar(
                select(User).where(User.username == username))
            return user.id

    return asyncio.run(_run())


def _add_key(client, headers, api_key, *, label="", priority=0, provider="openai"):
    r = client.post(f"/api/settings/providers/{provider}/keys",
                    json={"api_key": api_key, "label": label,
                          "priority": priority},
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _http_error(status, *, retry_after=None, code="error"):
    headers = {"retry-after": str(retry_after)} if retry_after else {}
    request = httpx.Request("POST", "https://provider.invalid/v1/chat")
    response = httpx.Response(
        status, headers=headers, request=request,
        json={"error": {"message": f"HTTP {status}", "code": code,
                        "type": "error"}})
    return httpx.HTTPStatusError(f"{status}", request=request, response=response)


def _select(user_id, provider="openai", model_id=MODEL, touch=False):
    from backend.providers.key_resolver import select_connection

    async def _run():
        async with AsyncSessionLocal() as db:
            sel = await select_connection(
                provider, db, user_id=user_id, model_id=model_id, touch=touch)
            await db.commit()
            return sel

    return asyncio.run(_run())


def _record(user_id, selection, error, model_id=MODEL):
    from backend.providers.key_resolver import record_connection_outcome

    async def _run():
        async with AsyncSessionLocal() as db:
            return await record_connection_outcome(
                db, selection, error, model_id=model_id)

    return asyncio.run(_run())


# --------------------------------------------------------------- pool CRUD

def test_pool_crud_masked_states_and_account_isolation(client):
    alice = _auth(client, "alice")
    one = _add_key(client, alice, KEY_ONE, label="main", priority=0)
    two = _add_key(client, alice, KEY_TWO, label="spare", priority=5)
    assert one["state"] == "healthy" and one["label"] == "main"
    assert KEY_ONE not in str(one) and KEY_TWO not in str(two)

    r = client.get("/api/settings/providers", headers=alice)
    assert r.status_code == 200
    entry = next(p for p in r.json() if p["provider_id"] == "openai")
    assert entry["linked"] is True and entry["key_count"] == 2
    assert [k["label"] for k in entry["keys"]] == ["main", "spare"]
    assert all(k["state"] == "healthy" for k in entry["keys"])
    assert KEY_ONE not in r.text and KEY_TWO not in r.text

    # Disable the spare; state is honest in the list.
    r = client.patch(
        f"/api/settings/providers/openai/keys/{two['id']}",
        json={"enabled": False}, headers=alice)
    assert r.status_code == 200 and r.json()["state"] == "disabled"
    r = client.post(
        f"/api/settings/providers/openai/keys/{two['id']}/reenable",
        headers=alice)
    assert r.status_code == 200 and r.json()["state"] == "healthy"

    # Bob sees none of it and cannot touch Alice's keys.
    bob_client, bob = _second_auth(client, "bob")
    r = bob_client.get("/api/settings/providers", headers=bob)
    entry = next(p for p in r.json() if p["provider_id"] == "openai")
    assert entry["key_count"] == 0 and entry["keys"] == []
    assert KEY_ONE not in r.text
    r = bob_client.patch(
        f"/api/settings/providers/openai/keys/{one['id']}",
        json={"enabled": False}, headers=bob)
    assert r.status_code == 404
    r = bob_client.delete(
        f"/api/settings/providers/openai/keys/{one['id']}", headers=bob)
    assert r.status_code == 404

    # Removing one pool key leaves the sibling serving.
    r = client.delete(
        f"/api/settings/providers/openai/keys/{one['id']}", headers=alice)
    assert r.status_code == 204
    sel = _select(_user_id("alice"))
    assert sel.status == "selected" and sel.api_key == KEY_TWO


def test_selection_priority_then_least_recently_used(client):
    alice = _auth(client, "alice")
    _add_key(client, alice, KEY_ONE, label="a", priority=0)
    _add_key(client, alice, KEY_TWO, label="b", priority=0)
    _add_key(client, alice, KEY_THREE, label="later", priority=9)
    uid = _user_id("alice")
    # Equal priority rotates (least-recently-used); priority 9 waits.
    picks = [_select(uid, touch=True).api_key for _ in range(4)]
    assert picks == [KEY_ONE, KEY_TWO, KEY_ONE, KEY_TWO]


def test_outcome_classification_benches_only_that_connection(client, fresh_chain):
    alice = _auth(client, "alice")
    _add_key(client, alice, KEY_ONE, label="one")
    _add_key(client, alice, KEY_TWO, label="two")
    uid = _user_id("alice")

    # 429 -> cooldown on key one only; key two serves the same model;
    # the provider is not globally cooled and Bob is unaffected.
    sel = _select(uid, touch=True)
    assert sel.api_key == KEY_ONE
    action = _record(uid, sel, normalize_error(
        _http_error(429, retry_after=120), provider="openai", model=MODEL))
    assert action == "cooldown"
    assert not fresh_chain.quota_exhausted("openai")
    assert fresh_chain.cooled_down_providers() == frozenset()
    nxt = _select(uid)
    assert nxt.api_key == KEY_TWO
    r = client.get("/api/settings/providers", headers=alice)
    states = {k["label"]: k["state"] for k in next(
        p for p in r.json() if p["provider_id"] == "openai")["keys"]}
    assert states == {"one": "cooldown", "two": "healthy"}

    # 404 -> model lockout on key two for THIS model only.
    action = _record(uid, nxt, normalize_error(
        _http_error(404), provider="openai", model=MODEL))
    assert action == "lock_model:model_not_found"
    other_model = _select(uid, model_id="openai::other-model")
    assert other_model.api_key == KEY_TWO  # sibling model still served
    same_model = _select(uid)
    assert same_model.status == "all_unavailable"
    assert {u["state"] for u in same_model.unavailable} == {
        "cooldown", "model_locked"}

    # Manual re-enable clears the lockout.
    r = client.get("/api/settings/providers", headers=alice)
    keys = next(p for p in r.json()
                if p["provider_id"] == "openai")["keys"]
    two = next(k for k in keys if k["label"] == "two")
    assert two["model_lockouts"][0]["model_id"] == MODEL
    r = client.post(
        f"/api/settings/providers/openai/keys/{two['id']}/reenable",
        headers=alice)
    assert r.status_code == 200 and r.json()["model_lockouts"] == []
    assert _select(uid).api_key == KEY_TWO


def test_terminal_states_stop_retrying_until_fixed(client, fresh_chain):
    alice = _auth(client, "alice")
    one = _add_key(client, alice, KEY_ONE, label="one")
    uid = _user_id("alice")

    sel = _select(uid)
    action = _record(uid, sel, normalize_error(
        _http_error(401), provider="openai", model=MODEL))
    assert action == "terminal:auth_invalid"
    dead = _select(uid)
    assert dead.status == "all_unavailable"
    assert dead.unavailable[0]["terminal_reason"] == "auth_invalid"
    assert "Re-enable or replace" in dead.describe_unavailable()

    # Re-entering the key (legacy PUT replaces primary) revives it.
    r = client.put("/api/settings/providers/openai/key",
                   json={"api_key": KEY_THREE}, headers=alice)
    assert r.status_code == 200
    assert _select(uid).api_key == KEY_THREE

    # Credits-exhausted is terminal too.
    sel = _select(uid)
    action = _record(uid, sel, normalize_error(
        _http_error(402, code="insufficient_quota"),
        provider="openai", model=MODEL))
    assert action == "terminal:credits_exhausted"
    assert _select(uid).status == "all_unavailable"
    # ...until manually re-enabled.
    r = client.post(
        f"/api/settings/providers/openai/keys/{one['id']}/reenable",
        headers=alice)
    assert r.json()["state"] == "healthy"
    assert _select(uid).api_key == KEY_THREE


def test_env_connection_benched_per_account_only(client, fresh_chain, monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", ENV_KEY)
    _auth(client, "alice")
    _second_auth(client, "bob")
    alice_id, bob_id = _user_id("alice"), _user_id("bob")

    sel = _select(alice_id)
    assert sel.source == "env" and sel.api_key == ENV_KEY
    _record(alice_id, sel, normalize_error(
        _http_error(429, retry_after=300), provider="openai", model=MODEL))
    assert _select(alice_id).status == "all_unavailable"
    # Bob still gets the env key; provider not globally cooled.
    bob_sel = _select(bob_id)
    assert bob_sel.status == "selected" and bob_sel.api_key == ENV_KEY
    assert not fresh_chain.quota_exhausted("openai")
    assert fresh_chain.cooled_down_providers(alice_id) == frozenset()


# --------------------------------------------------------------- llm loop

class _KeyStub:
    """Provider stub keyed by the api_key_override it receives."""

    def __init__(self, script):
        self.script = script  # api_key -> ("error", exc) | ("text", str)
        self.calls = []

    async def stream_response_events(
            self, model_id, _messages, _db, _temperature=0.7,
            _max_tokens=None, _reasoning_effort=None,
            message_id=None, request_id=None, **kwargs):
        api_key = kwargs.get("api_key_override")
        self.calls.append((model_id, api_key))
        builder = ResponseEventBuilder(
            model_id.split("::")[0], model_id, message_id, request_id)
        kind, value = self.script[api_key]
        yield builder.message_start()
        if kind == "error":
            yield builder.error(normalize_error(
                value, provider="openai", model=model_id))
            return
        for event in builder.text_delta(value):
            yield event
        yield builder.text_end()
        yield builder.message_end()


def _install_stub(monkeypatch, stub):
    from backend import providers as providers_pkg

    monkeypatch.setattr(
        providers_pkg, "stream_response_events", stub.stream_response_events)
    monkeypatch.setattr(llm, "list_models", AsyncMock(return_value=[
        SimpleNamespace(id=MODEL, litellm_id="gpt-test",
                        provider_id="openai", provider="openai")]))


def _chat(uid):
    async def _run():
        async with AsyncSessionLocal() as db:
            return [event async for event in llm.stream_response_events(
                MODEL, [{"role": "user", "content": "hi"}], db, user_id=uid)]

    return asyncio.run(_run())


def test_llm_rotates_to_sibling_key_on_429(client, fresh_chain, monkeypatch):
    alice = _auth(client, "alice")
    _add_key(client, alice, KEY_ONE, label="one")
    _add_key(client, alice, KEY_TWO, label="two")
    uid = _user_id("alice")
    stub = _KeyStub({
        KEY_ONE: ("error", _http_error(429, retry_after=120)),
        KEY_TWO: ("text", "hello from key two"),
    })
    _install_stub(monkeypatch, stub)

    events = _chat(uid)
    text = "".join(e.content or "" for e in events if e.type == "text_delta")
    assert text == "hello from key two"
    assert stub.calls == [(MODEL, KEY_ONE), (MODEL, KEY_TWO)]
    starts = [e for e in events if e.type == "message_start"]
    assert len(starts) == 1
    assert starts[0].metadata["fallback"]["key_rotation"] is True
    # Provider not globally cooled; key one benched, key two healthy.
    assert not fresh_chain.quota_exhausted("openai")
    r = client.get("/api/settings/providers", headers=alice)
    keys = next(p for p in r.json() if p["provider_id"] == "openai")["keys"]
    states = {k["label"]: k["state"] for k in keys}
    assert states == {"one": "cooldown", "two": "healthy"}


def test_llm_auth_terminal_rotates_and_dead_key_not_retried(
        client, fresh_chain, monkeypatch):
    alice = _auth(client, "alice")
    _add_key(client, alice, KEY_ONE, label="one")
    _add_key(client, alice, KEY_TWO, label="two")
    uid = _user_id("alice")
    stub = _KeyStub({
        KEY_ONE: ("error", _http_error(401)),
        KEY_TWO: ("text", "served by two"),
    })
    _install_stub(monkeypatch, stub)

    events = _chat(uid)
    assert "".join(e.content or "" for e in events
                   if e.type == "text_delta") == "served by two"
    assert stub.calls == [(MODEL, KEY_ONE), (MODEL, KEY_TWO)]

    # Next request goes straight to key two — dead key never retried.
    stub.calls.clear()
    events = _chat(uid)
    assert stub.calls == [(MODEL, KEY_TWO)]


def test_llm_all_keys_dead_honest_error_no_provider_call(
        client, fresh_chain, monkeypatch):
    alice = _auth(client, "alice")
    _add_key(client, alice, KEY_ONE, label="one")
    uid = _user_id("alice")
    sel = _select(uid)
    _record(uid, sel, normalize_error(
        _http_error(401), provider="openai", model=MODEL))
    stub = _KeyStub({KEY_ONE: ("text", "must not happen")})
    _install_stub(monkeypatch, stub)

    with pytest.raises(RuntimeError, match="All openai keys are unavailable"):
        _chat(uid)
    assert stub.calls == []
    # Scoped exhaustion: cooled for Alice, not globally.
    assert fresh_chain.cooled_down_providers(uid) == frozenset({"openai"})
    assert fresh_chain.cooled_down_providers() == frozenset()


# --------------------------------------------------------------- surfaces

def test_routing_health_reports_caller_connections(client, fresh_chain):
    alice = _auth(client, "alice")
    _add_key(client, alice, KEY_ONE, label="one")
    _add_key(client, alice, KEY_TWO, label="two")
    uid = _user_id("alice")
    sel = _select(uid, touch=True)
    _record(uid, sel, normalize_error(
        _http_error(404), provider="openai", model=MODEL))

    r = client.get("/api/routing/health", headers=alice)
    assert r.status_code == 200, r.text
    body = r.json()
    conn = body["connections"]["openai"]
    assert conn["healthy_keys"] == 2
    assert [k["label"] for k in conn["keys"]] == ["one", "two"]
    assert body["model_lockouts"][0]["model_id"] == MODEL
    assert body["model_lockouts"][0]["reason"] == "model_not_found"
    assert KEY_ONE not in r.text and KEY_TWO not in r.text


def test_startup_rebuild_migrates_composite_pk_preserving_key(tmp_path):
    """Composite-PK (pre-pool) rows survive the rebuild verbatim and
    a second pool key can then be stored for the same account."""
    from backend.database import _rebuild_provider_keys_pk
    from backend.security import encrypt_field
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    db_path = tmp_path / "old.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    encrypted = encrypt_field(KEY_ONE)

    async def _run():
        async with engine.begin() as conn:
            await conn.execute(text(
                "CREATE TABLE users (id VARCHAR(12) PRIMARY KEY)"))
            await conn.execute(text(
                "CREATE TABLE provider_keys ("
                "provider_id VARCHAR(32) NOT NULL, user_id VARCHAR(12), "
                "api_key_encrypted BLOB NOT NULL, updated_at DATETIME, "
                "PRIMARY KEY (provider_id, user_id), "
                "FOREIGN KEY (user_id) REFERENCES users (id) "
                "ON DELETE CASCADE)"))
            await conn.execute(
                text("INSERT INTO provider_keys VALUES "
                     "('openai', 'aaaaaaaaaaaa', :enc, '2026-01-01 00:00:00')"),
                {"enc": encrypted})
            await _rebuild_provider_keys_pk(conn)
            await _rebuild_provider_keys_pk(conn)  # idempotent
            rows = (await conn.execute(text(
                "SELECT id, provider_id, user_id, api_key_encrypted, "
                "label, enabled FROM provider_keys"))).fetchall()
            await conn.execute(text(
                "INSERT INTO provider_keys (id, provider_id, user_id, "
                "api_key_encrypted, label, priority, enabled, "
                "consecutive_failures) VALUES ('secondkey001', 'openai', "
                "'aaaaaaaaaaaa', x'01', 'spare', 0, 1, 0)"))
            count = (await conn.execute(
                text("SELECT COUNT(*) FROM provider_keys"))).scalar()
            return rows, count

    rows, count = asyncio.run(_run())
    assert count == 2
    assert len(rows) == 1
    row_id, provider_id, user_id, blob, label, enabled = rows[0]
    assert row_id and len(row_id) == 12
    assert (provider_id, user_id, label, enabled) == (
        "openai", "aaaaaaaaaaaa", "", 1)
    assert bytes(blob) == encrypted  # verbatim, never decrypted
