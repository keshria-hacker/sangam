"""Phase 9 P9-PERF: measured performance fixes, behaviour pinned.

Covers the route-match cache, same-origin static gzip, pure-ASGI
middleware headers/CSRF/rate-limit, the pricing table cache and the
shared-SSL http client helpers. Each fix was measured before/after
in ~/workspace/sangam-phase9/evidence/P9-PERF.md; these tests pin
that behaviour did not change while the cost dropped.
"""
from __future__ import annotations

import gzip
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("TEST_MODE", "1")

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------------------
# Route-match cache
# ---------------------------------------------------------------------------

def _cached_app():
    from backend.route_match_cache import install_route_match_cache
    from fastapi import APIRouter, FastAPI

    assert install_route_match_cache() is True
    app = FastAPI()
    router = APIRouter()

    @router.get("/items/{item_id}")
    def get_item(item_id: str):
        return {"item": item_id}

    @router.post("/items/{item_id}")
    def post_item(item_id: str):
        return {"posted": item_id}

    @router.get("/items/special")
    def special():
        return {"item": "special-route"}

    app.include_router(router, prefix="/api")
    return app, router


def test_route_cache_preserves_first_match_and_methods():
    from fastapi.testclient import TestClient

    app, _router = _cached_app()
    with TestClient(app) as client:
        # /items/special is registered AFTER /items/{item_id}, so the
        # parameterised route wins — first-match semantics, cached
        # or not, on every repeat.
        for _ in range(3):
            assert client.get("/api/items/special").json() == {"item": "special"}
            assert client.get("/api/items/abc").json() == {"item": "abc"}
            assert client.post("/api/items/abc").json() == {"posted": "abc"}
        # 405 partial matches are not cached into a wrong answer.
        assert client.delete("/api/items/abc").status_code == 405
        assert client.get("/api/items/abc").status_code == 200


def test_route_cache_negative_and_invalidation():
    from fastapi.testclient import TestClient

    app, router = _cached_app()
    with TestClient(app) as client:
        assert client.get("/api/later").status_code == 404
        assert client.get("/api/later").status_code == 404

        @router.get("/later")
        def later():
            return {"ok": True}

        # Adding a route bumps the routes version: the cached
        # negative must not shadow the new route.
        assert client.get("/api/later").json() == {"ok": True}


# ---------------------------------------------------------------------------
# Static gzip (shared frontend_static implementation)
# ---------------------------------------------------------------------------

def test_static_gzip_roundtrip_etag_and_revalidation():
    from backend.frontend_static import FRONTEND_DIR, static_file_response

    raw = (FRONTEND_DIR / "css" / "style.css").read_bytes()
    resp = static_file_response("css/style.css", accept_encoding="gzip",
                                query_string="v=8")
    assert resp.headers["content-encoding"] == "gzip"
    # WB-STARTUP: hand-bumped ?v= strings lag real changes, so
    # versioned assets revalidate instead of pinning stale code.
    assert resp.headers["cache-control"] == "no-cache"
    # FIX3-PERF: served CSS is comment-stripped (see frontend_static).
    from backend.frontend_static import strip_css_comments

    assert gzip.decompress(resp.body) == strip_css_comments(raw)
    assert len(resp.body) < len(raw) // 3

    etag = resp.headers["etag"]
    not_modified = static_file_response(
        "css/style.css", accept_encoding="gzip", if_none_match=etag)
    assert not_modified.status_code == 304

    # No gzip acceptance -> plain FileResponse, still revalidating.
    plain = static_file_response("css/style.css")
    assert "content-encoding" not in plain.headers
    assert plain.headers["cache-control"] == "no-cache"

    # q=0 means gzip is refused.
    refused = static_file_response("css/style.css",
                                   accept_encoding="gzip;q=0")
    assert "content-encoding" not in refused.headers


def test_static_index_no_store_and_missing_asset_none():
    from backend.frontend_static import static_file_response

    index = static_file_response("index.html", accept_encoding="gzip")
    assert index.headers["cache-control"] == "no-store"
    assert index.headers["content-encoding"] == "gzip"
    # SPA fallback for extensionless paths; honest None for assets.
    assert static_file_response("some/spa/route") is not None
    assert static_file_response("css/nope.css") is None
    assert static_file_response("../backend/main.py") is None


def test_static_binary_not_gzipped():
    from backend.frontend_static import static_file_response

    resp = static_file_response("assets/logo.png", accept_encoding="gzip")
    assert resp is not None
    assert "content-encoding" not in resp.headers


# ---------------------------------------------------------------------------
# Pricing table cache
# ---------------------------------------------------------------------------

def test_pricing_failure_cached_and_stub_reresolves(monkeypatch):
    from backend.providers import pricing

    monkeypatch.setattr(pricing, "_table_cache", None)
    # A broken/absent litellm: first call resolves, second reuses the
    # cached failure instead of retrying the import.
    monkeypatch.setitem(sys.modules, "litellm",
                        SimpleNamespace(model_cost="not-a-dict"))
    assert pricing.model_prices("gpt-4o-mini") is None
    cached = pricing._table_cache
    assert pricing.model_prices("gpt-4o-mini") is None
    assert pricing._table_cache is cached

    # A replacement module (test stub / real install) re-resolves.
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(model_cost={
        "gpt-4o-mini": {"input_cost_per_token": 1.5e-07,
                        "output_cost_per_token": 6e-07},
    }))
    assert pricing.model_prices("openai/gpt-4o-mini") == (1.5e-07, 6e-07)
    assert pricing.model_prices("unknown-model") is None


# ---------------------------------------------------------------------------
# Shared SSL context helpers
# ---------------------------------------------------------------------------

def test_http_client_helpers_share_ssl_context():
    from backend.http_client import shared_ssl_context, sync_client

    assert shared_ssl_context() is shared_ssl_context()
    with sync_client() as client:
        assert client is not None
    # Explicit verify still wins over the shared default.
    with sync_client(verify=False) as client:
        assert client is not None


@pytest.mark.asyncio
async def test_async_client_helper_constructs():
    from backend.http_client import async_client

    async with async_client(timeout=5) as client:
        assert client is not None


# ---------------------------------------------------------------------------
# Pure-ASGI middleware stack on the real app
# ---------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    import asyncio

    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p9perf.db")
    reset_engine_for_testing()

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    with TestClient(create_app()) as test_client:
        yield test_client

def test_middleware_headers_and_request_id(client):
    resp = client.get("/api/health", headers={"X-Request-ID": "trace-123"})
    assert resp.status_code == 200
    assert resp.headers["x-request-id"] == "trace-123"
    assert resp.headers["content-security-policy"]
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert "x-process-time" in resp.headers

    generated = client.get("/api/health")
    assert len(generated.headers["x-request-id"]) == 12


def test_static_served_gzipped_through_app(client):
    resp = client.get("/css/style.css?v=8",
                      headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    # httpx transparently decompresses; the wire encoding is what
    # the header records.
    assert resp.headers.get("content-encoding") == "gzip"
    # WB-STARTUP: hand-bumped ?v= strings lag real changes, so
    # versioned assets revalidate instead of pinning stale code.
    assert resp.headers["cache-control"] == "no-cache"
    assert len(resp.content) > 100_000  # decompressed body intact


def test_csrf_still_enforced(client):
    # Register (CSRF-exempt) to get a cookie session, then a
    # state-changing cookie request without the header must 403.
    reg = client.post("/api/auth/register", json={
        "username": "p9perf_csrf", "password": "PerfPass123!"})
    assert reg.status_code in (201, 409)
    if reg.status_code == 201:
        resp = client.post("/api/chats", json={"title": "x"})
        assert resp.status_code == 403
        assert "could not confirm this request came from you" in resp.text
