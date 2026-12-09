"""REF-3 (D-REF-19d): a provider key is tested BEFORE it is persisted.

The wizard's cloud step calls POST /settings/providers/{id}/key/test with
a candidate key. The endpoint must never write a ProviderKey row or a
provider_key.set audit row — valid or invalid — and must distinguish a
rejected key (key_invalid=True) from an unreachable provider
(success=False, key_invalid=False).

All keys here are fake test values. No live data, no public internet:
the provider fetch and the key probe are monkeypatched. Same per-test
tmp SQLite + fresh ChromaDB pattern as test_provider_keys_scoping.py.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.providers_routes  # noqa: E402,F401 — registers provider-key routes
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
            return list(rows)

    return asyncio.run(_run())


class _Probe:
    def __init__(self, outcome):
        self.outcome = outcome
        self.detail = ""


def _patch_provider_calls(monkeypatch, fetch_result=None, fetch_raises=None,
                          probe_outcome="ok"):
    from backend import llm
    from backend.providers import model_discovery

    async def fake_fetch(**kwargs):
        if fetch_raises is not None:
            raise fetch_raises
        return fetch_result if fetch_result is not None else []

    async def fake_probe(api_key, config, timeout_seconds=20.0):
        return _Probe(probe_outcome)

    monkeypatch.setattr(llm, "fetch_models_from_provider", fake_fetch)
    monkeypatch.setattr(model_discovery, "probe_provider_key", fake_probe)


def test_invalid_key_is_rejected_and_not_persisted(client, monkeypatch):
    headers = _auth_headers(client, "alice")
    _patch_provider_calls(monkeypatch, fetch_result=[], probe_outcome="invalid_key")
    r = client.post("/api/settings/providers/openai/key/test",
                    json={"api_key": "sk-bad-key"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is False
    assert body["key_invalid"] is True
    assert _key_rows("openai") == []
    assert _audit_rows("openai", "provider_key.set") == []


def test_valid_key_test_does_not_persist_either(client, monkeypatch):
    headers = _auth_headers(client, "alice")
    _patch_provider_calls(monkeypatch, fetch_result=[
        {"id": "gpt-4o", "name": "GPT-4o", "provider": "openai"},
    ])
    r = client.post("/api/settings/providers/openai/key/test",
                    json={"api_key": "sk-good-key"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is True
    assert body["count"] == 1
    assert body["key_invalid"] is False
    # A successful test alone stores nothing: the wizard PUTs only after.
    assert _key_rows("openai") == []
    assert _audit_rows("openai", "provider_key.set") == []


def test_empty_catalog_with_valid_probe_is_a_pass_but_still_not_persisted(client, monkeypatch):
    headers = _auth_headers(client, "alice")
    _patch_provider_calls(monkeypatch, fetch_result=[], probe_outcome="valid")
    r = client.post("/api/settings/providers/openai/key/test",
                    json={"api_key": "sk-good-key"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is True
    assert body["count"] == 0
    assert body["key_invalid"] is False
    assert _key_rows("openai") == []


def test_empty_catalog_with_unreachable_probe_is_not_a_pass(client, monkeypatch):
    headers = _auth_headers(client, "alice")
    _patch_provider_calls(monkeypatch, fetch_result=[], probe_outcome="unreachable")
    r = client.post("/api/settings/providers/openai/key/test",
                    json={"api_key": "sk-any-key"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is False
    assert body["key_invalid"] is False
    assert _key_rows("openai") == []


def test_unreachable_provider_is_not_key_invalid_and_not_persisted(client, monkeypatch):
    headers = _auth_headers(client, "alice")
    _patch_provider_calls(monkeypatch, fetch_raises=RuntimeError("boom"),
                          probe_outcome="unreachable")
    r = client.post("/api/settings/providers/openai/key/test",
                    json={"api_key": "sk-any-key"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is False
    assert body["key_invalid"] is False
    assert _key_rows("openai") == []


def test_unknown_provider_404(client, monkeypatch):
    headers = _auth_headers(client, "alice")
    r = client.post("/api/settings/providers/nope/key/test",
                    json={"api_key": "sk-any-key"}, headers=headers)
    assert r.status_code == 404, r.text
    assert _key_rows("nope") == []


def test_blank_key_422(client, monkeypatch):
    headers = _auth_headers(client, "alice")
    r = client.post("/api/settings/providers/openai/key/test",
                    json={"api_key": "   "}, headers=headers)
    assert r.status_code == 422, r.text
    assert _key_rows("openai") == []


def test_local_provider_400(client, monkeypatch):
    headers = _auth_headers(client, "alice")
    r = client.post("/api/settings/providers/ollama/key/test",
                    json={"api_key": "sk-any-key"}, headers=headers)
    assert r.status_code == 400, r.text


def test_unauthenticated_401(client):
    r = client.post("/api/settings/providers/openai/key/test",
                    json={"api_key": "sk-any-key"})
    assert r.status_code == 401, r.text
