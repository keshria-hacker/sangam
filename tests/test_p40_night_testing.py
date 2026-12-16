"""P40 night testing defects (2026-12-17 white/black/conditional sweep).

1. Rate limiter double-counted cookie-authenticated (real browser)
   requests: the user-scope limit fell back to the same ip:path bucket
   as the IP limit, so each request was recorded twice and the
   effective ceiling was 30/min/path instead of the configured 60.
2. MemoryStore buckets were never pruned: every distinct ip:path key
   stayed in the dict for the life of the process.
3. /api/search accepted an unbounded q and surfaced a provider 502
   for a 5,000-char query instead of a plain 422 cap.
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run_middleware(requests: int, headers: list) -> list[int]:
    import backend.ratelimit as rl
    from backend.ratelimit_redis import MemoryStore

    statuses: list[int] = []

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200,
                    "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    mw = rl.RateLimitMiddleware(app)
    mw.store = MemoryStore()
    old = rl.TEST_MODE
    rl.TEST_MODE = False
    try:
        async def scenario():
            for _ in range(requests):
                scope = {"type": "http", "path": "/api/user/settings",
                         "method": "GET", "headers": headers,
                         "client": ("127.0.0.1", 12345),
                         "query_string": b"", "scheme": "http",
                         "server": ("test", 80), "root_path": "",
                         "http_version": "1.1"}

                async def receive():
                    return {"type": "http.request", "body": b""}

                async def send(message):
                    if message["type"] == "http.response.start":
                        statuses.append(message["status"])

                await mw(scope, receive, send)

        asyncio.run(scenario())
    finally:
        rl.TEST_MODE = old
    return statuses


def test_cookie_only_requests_count_once_against_rate_limit():
    # Real browser: session cookie, no Authorization header.
    statuses = _run_middleware(61, [(b"cookie", b"sangam_session=x")])
    assert statuses[:60] == [200] * 60, statuses
    assert statuses[60] == 429


def test_bearer_requests_keep_configured_ip_ceiling():
    statuses = _run_middleware(
        61, [(b"authorization", b"Bearer some-token")])
    assert statuses[:60] == [200] * 60, statuses
    assert statuses[60] == 429


def test_memory_store_prunes_expired_buckets():
    from backend.ratelimit_redis import MemoryStore

    async def scenario():
        store = MemoryStore()
        await store.check_limit("ip:1.2.3.4:/api/x", 60, 60)
        assert "ip:1.2.3.4:/api/x" in store._buckets
        # Age the hit past the window; the next touch must drop the key.
        store._buckets["ip:1.2.3.4:/api/x"] = [time.time() - 3600]
        await store.is_limited("ip:1.2.3.4:/api/x", 60, 60)
        assert "ip:1.2.3.4:/api/x" not in store._buckets

    asyncio.run(scenario())


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p40night.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def test_search_query_length_capped_plainly(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    resp = client.post("/api/auth/register", json={
        "username": "p40night", "password": "StrongPass123!"})
    data = resp.json()
    h = {"Authorization": f"Bearer {data['access_token']}",
         "X-CSRF-Token": data["csrf_token"]}
    r = client.get("/api/search", headers=h, params={"q": "x" * 5000})
    assert r.status_code == 422, r.text
    assert "too long" in r.text.lower()
