"""Stabilisation batch 14 (D-STAB14-8) — EncryptionError maps to a named 503.

Verified live on a fresh-DB backend: PUT /settings/providers/openai/key
with an invalid MASTER_KEY (run_smoke.sh's old placeholder, not a Fernet
key) answered 500 "Internal server error" with no actionable message,
because EncryptionError was mapped nowhere and the middleware 500 path
swallowed the cause. The app-level handler in main.py now answers 503
with the pinned envelope and the message naming the misconfiguration
(the messages carry no key material).

SAFETY: same pattern as test_stab6_robustness.py — per-test tmp_path SQLite
file, hard guard against the production DB, TEST_MODE=1 before backend
imports. The MASTER_KEY mutation is restored in finally + the lru_cached
Fernet is cleared, so no test leaks a bad key into the suite.
"""

import os

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.security import _get_fernet  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"
# run_smoke.sh's old placeholder: 37 chars, not a Fernet key.
INVALID_PLACEHOLDER = "testkey123456789012345678901234567890"


def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def client(tmp_path):
    _bind_test_engine(tmp_path)
    engine = get_engine()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    await engine.dispose()


@pytest.fixture
async def auth_client(client):
    resp = await client.post(
        "/api/auth/register",
        json={"username": "tester", "password": "Password123"},
    )
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


@pytest.fixture
def master_key():
    """Swap settings.MASTER_KEY for the test, restoring it after."""
    old = settings.MASTER_KEY
    try:
        yield None
    finally:
        settings.MASTER_KEY = old
        _get_fernet.cache_clear()


async def _put_key(auth_client):
    return await auth_client.put(
        "/api/settings/providers/openai/key", json={"api_key": "sk-test"})


@pytest.mark.asyncio
async def test_provider_key_put_works_with_valid_master_key(auth_client, master_key):
    settings.MASTER_KEY = Fernet.generate_key().decode()
    _get_fernet.cache_clear()
    r = await _put_key(auth_client)
    assert r.status_code == 200, r.text
    assert r.json()["masked_key"]
    assert r.json()["linked"] is True


@pytest.mark.asyncio
async def test_provider_key_put_503s_with_invalid_master_key(auth_client, master_key):
    settings.MASTER_KEY = INVALID_PLACEHOLDER
    _get_fernet.cache_clear()
    r = await _put_key(auth_client)
    assert r.status_code == 503, r.text
    body = r.json()
    assert "secret-keeping key is damaged" in body["detail"]
    assert body["error"]["code"]  # pinned envelope, not a bare 500
    assert body["detail"] == body["error"]["message"]


@pytest.mark.asyncio
async def test_provider_key_put_503s_with_missing_master_key(auth_client, master_key):
    settings.MASTER_KEY = ""
    _get_fernet.cache_clear()
    r = await _put_key(auth_client)
    assert r.status_code == 503, r.text
    assert "secret-keeping key is not set up" in r.json()["detail"]
