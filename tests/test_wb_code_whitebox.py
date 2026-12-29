"""WB-CODE white-box verification regressions (2026-12-15).

Defects found by the WB-CODE sweeps and pinned here:

1. Manual ``await request.json()`` handlers 500'd on malformed,
   empty, or non-object JSON bodies (chats, calendar, email) where
   pydantic handlers answer 422. Fixed via ``common.json_body``.
2. ``payload: dict`` handlers crashed on wrong-typed string fields
   (``{"url": 123}`` -> ``.strip()`` on an int) in knowledge routes.
3. Loguru sinks used the default ``diagnose=True``: an exception
   traceback printed every frame's local values, so a failing
   login/provider-key handler wrote the password/api_key local to
   stdout and logs/app.log, bypassing message redaction.
4. ``init_db``/``reset_db`` model-registration lists had drifted:
   12 tables were registered only via backend.api's import order.
5. The 2026-12-09 chat-reply flag: a chat turn must render and
   persist end-to-end with the REAL recall/extract background paths
   (no stubs) and the mock provider.
"""
import ast
import os
import secrets
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest
from httpx import ASGITransport, AsyncClient

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
async def client(tmp_path):
    from backend import ratelimit
    from backend.config import settings
    from backend.database import get_engine, init_db, reset_engine_for_testing

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path / 'wb.db'}"
    reset_engine_for_testing()
    engine = get_engine()
    await init_db()
    ratelimit.TEST_MODE = True
    from backend.main import create_app

    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://test"
    ) as ac:
        yield ac
    await engine.dispose()


async def _register(client, username="wbwhitebox"):
    resp = await client.post(
        "/api/auth/register",
        json={"username": username, "password": "Password123"})
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return resp


@pytest.mark.asyncio
async def test_malformed_bodies_are_plain_4xx_not_500(client):
    await _register(client)
    json_ct = {"Content-Type": "application/json"}
    cases = [
        ("POST", "/api/chats", {"json": "notdict"}),
        ("POST", "/api/chats", {"json": 42}),
        ("POST", "/api/chats", {"json": None}),
        ("POST", "/api/chats", {"content": b"{nope", "headers": json_ct}),
        ("POST", "/api/chats", {"content": b"", "headers": json_ct}),
        ("POST", "/api/chats",
         {"json": {"title": 123, "model": "mock::smoke-test"}}),
        ("POST", "/api/calendar/events", {"json": 42}),
        ("POST", "/api/calendar/events",
         {"content": b"{nope", "headers": json_ct}),
        ("POST", "/api/calendar/subscriptions", {"json": "x"}),
        ("POST", "/api/email/accounts", {"json": [1, 2]}),
        ("POST", "/api/knowledge/ingest-url", {"json": {"url": 12345}}),
        ("POST", "/api/knowledge/graph/enrich",
         {"json": {"node_id": 123, "enricher": ["x"]}}),
        ("POST", "/api/knowledge/watched-folders",
         {"json": {"path": 123}}),
        ("POST", "/api/knowledge/crawl", {"json": {"seed_url": 123}}),
        ("POST", "/api/devqa/platform/analytics/event",
         {"json": {"name": [1, 2], "properties": [1]}}),
        ("POST", "/api/devqa/platform/analytics/funnel",
         {"json": {"events": 123, "steps": 123}}),
        ("POST", "/api/email/drafts", {"json": {"account_id": [1, 2]}}),
        ("POST", "/api/email/triage",
         {"json": {"account_id": [1], "folder": {"a": 1}}}),
        ("POST", "/api/review/commit-history", {"json": {"limit": [1]}}),
    ]
    for method, url, kwargs in cases:
        resp = await client.request(method, url, **kwargs)
        assert resp.status_code < 500, (method, url, resp.status_code, resp.text)
        assert resp.status_code in (400, 404, 409, 422), (
            method, url, resp.status_code, resp.text)


@pytest.mark.asyncio
async def test_ssrf_and_traversal_stay_refused(client):
    await _register(client)
    for url in ("http://127.0.0.1:8001/api/chats",
                "http://169.254.169.254/latest/meta-data/",
                "file:///etc/passwd",
                "http://[::1]/",
                "https://example.com@127.0.0.1/"):
        resp = await client.post("/api/knowledge/ingest-url", json={"url": url})
        assert resp.status_code == 422, (url, resp.status_code, resp.text)
    for path in ("/%2e%2e/mainfiles/backend/config.py",
                 "/api/files/%2e%2e%2f%2e%2e%2fetc%2fpasswd"):
        resp = await client.get(path)
        assert resp.status_code == 404, (path, resp.status_code)
        assert "DATABASE_URL" not in resp.text


def test_loguru_sinks_never_print_local_values():
    tree = ast.parse(
        (ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8"))
    # WB seam: sinks go through _add_log_sink (enqueue fallback so
    # logging can never kill startup), which forwards **kwargs to
    # logger.add — pin the flags on both _add_log_sink call sites and
    # the forwarding itself.
    adds = [node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_add_log_sink"]
    assert len(adds) == 2
    forwards = [node for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logger"]
    assert forwards and all(
        any(kw.arg is None for kw in call.keywords) for call in forwards)
    for call in adds:
        kwargs = {kw.arg: kw.value for kw in call.keywords}
        for flag in ("diagnose", "backtrace"):
            assert flag in kwargs, f"logger.add missing {flag}=False"
            assert isinstance(kwargs[flag], ast.Constant)
            assert kwargs[flag].value is False


def test_register_models_covers_every_table():
    from backend.database import Base, _register_models

    _register_models()
    tables = set(Base.metadata.tables)
    # The 12 tables WB-CODE found registered only via import order.
    assert {
        "crawl_jobs", "crawl_pages", "crawl_resume_states", "goals",
        "tasks", "group_conversations", "group_messages",
        "model_benchmarks", "note_link_index", "paired_devices",
        "pending_pairings", "podcast_episodes",
    } <= tables
    assert len(tables) >= 183


@pytest.mark.asyncio
async def test_chat_reply_real_path_without_background_stubs(client):
    """2026-12-09 flag: no recall/extract stubbing anywhere here.

    The mock provider answers; memory recall and turn extraction run
    their real code. The reply must stream, finish with [DONE], and
    persist as an assistant message readable afterwards.
    """
    await _register(client, "wbchatreal")
    resp = await client.post("/api/chat/stream", json={
        "messages": [{
            "role": "user",
            "content": "Please explain photosynthesis in two sentences "
                       "for a school student.",
        }],
        "model": "mock::smoke-test",
    })
    assert resp.status_code == 200, resp.text[:500]
    assert "Smoke test reply" in resp.text
    assert "[DONE]" in resp.text

    chats = (await client.get("/api/chats")).json()
    assert len(chats) == 1
    detail = await client.get(f"/api/chats/{chats[0]['id']}")
    assert detail.status_code == 200, detail.text[:300]
    roles = [m.get("role") for m in detail.json().get("messages", [])]
    assert "assistant" in roles, detail.text[:500]


@pytest.mark.asyncio
async def test_owner_scoping_spot_checks(client):
    await _register(client, "wbowner-a")
    chat = (await client.post(
        "/api/chats",
        json={"title": "A secret", "model": "mock::smoke-test"})).json()
    project = (await client.post(
        "/api/projects", json={"name": "A project"})).json()
    goal = (await client.post("/api/goals", json={"title": "A goal"})).json()

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        salt = secrets.token_hex(16)
        db.add(User(username="wbowner-b", password_salt=salt,
                    password_hash=_hash_password("Password123", salt)))
        await db.commit()
    client.cookies.clear()
    resp = await client.post(
        "/api/auth/login",
        json={"username": "wbowner-b", "password": "Password123"})
    assert resp.status_code == 200, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf

    for method, url in [
        ("GET", f"/api/chats/{chat['id']}"),
        ("DELETE", f"/api/chats/{chat['id']}"),
        ("GET", f"/api/projects/{project['id']}"),
        ("GET", f"/api/goals/{goal['id']}"),
    ]:
        resp = await client.request(method, url)
        assert resp.status_code == 404, (method, url, resp.status_code)
    assert (await client.get("/api/chats")).json() == []
    assert (await client.get("/api/projects")).json() == {"projects": [], "total": 0}
    assert (await client.get("/api/memory")).json() == []
    assert (await client.get("/api/files")).json()["files"] == []


def test_public_route_surface_is_exactly_the_recorded_set():
    """Unauthenticated /api surface: pin it so a new public route is
    a deliberate, reviewed change (WB-CODE sweep: 1,330 routes,
    1,310 answered 401 unauthenticated, 0 answered 5xx)."""
    from backend.api_routes.common import public_router
    from backend.auth import router as auth_router
    from backend.lazy_routes import ensure_all

    ensure_all()

    public = {
        (method, route.path)
        for route in public_router.routes
        for method in (getattr(route, "methods", None) or {"WS"})
    }
    assert public == {
        ("GET", "/artifacts/download"),
        ("POST", "/chats/shared"),
        ("GET", "/chats/shared"),
        ("GET", "/notes/shared"),
        ("POST", "/notes/shared"),  # SB-08 fragment+POST
        ("GET", "/agents/shared"),
        ("POST", "/agents/shared"),  # SB-08 fragment+POST
        ("POST", "/devices/pairing/request"),
        ("POST", "/devices/pairing/claim"),
        ("GET", "/public/page"),
        ("POST", "/public/page"),
        ("GET", "/public/embed.js"),
        ("OPTIONS", "/public/embed/{widget_id}/chat"),
        ("POST", "/public/embed/{widget_id}/chat"),
        ("GET", "/opensearch.xml"),
        ("GET", "/opensearch-suggest"),
        ("GET", "/health"),
        ("POST", "/run-triggers/{trigger_id}/webhook"),
        ("WS", "/runs/events/ws"),
        ("POST", "/workflows/{workflow_id}/webhook"),
    }
    auth = {
        (method, route.path)
        for route in auth_router.routes
        for method in (getattr(route, "methods", None) or set())
    }
    assert auth == {
        ("GET", "/auth/status"),
        ("POST", "/auth/register"),
        ("POST", "/auth/login"),
        ("GET", "/auth/me"),
        ("POST", "/auth/change-password"),
        ("POST", "/auth/forgot-password"),
        ("POST", "/auth/reset-password"),
        ("POST", "/auth/logout"),
        ("POST", "/auth/delete-account"),
    }
