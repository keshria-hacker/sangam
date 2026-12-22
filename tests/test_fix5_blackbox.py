"""FIX5 BLACKBOX regression pins.

BB5-1: malformed-fuzz white-box sweep found POST
/devqa/spec/mvp-order returning 500 when ``items`` was wrong-typed
(free-form AnyIn payload reached devqa helpers unchecked). The whole
devqa AnyIn family shared the shape: wrong-typed fields raised
TypeError/AttributeError/KeyError past the routes. Helpers now raise
ValueError and the routes map it to a plain 422; valid payloads are
unchanged.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.qa import devqa  # noqa: E402


@pytest.fixture
async def client(tmp_path):
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/fix5bb.db"
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    app = create_app()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test") as ac:
        resp = await ac.post("/api/auth/register", json={
            "username": "alice_fix5bb", "password": "TestPass123!"})
        assert resp.status_code == 201, resp.text
        data = resp.json()
        ac.headers["Authorization"] = f"Bearer {data['access_token']}"
        if data.get("csrf_token"):
            ac.headers["X-CSRF-Token"] = data["csrf_token"]
        yield ac
    await engine.dispose()


WRONG_TYPED = [
    ("/api/devqa/spec/mvp-order", {"items": "nope"}),
    ("/api/devqa/spec/mvp-order", {"items": [{"priority": "P1"}]}),
    ("/api/devqa/spec/mvp-order", {"items": [1, "x", None]}),
    ("/api/devqa/spec/constitution/check", {"plan": 123, "constitution": []}),
    ("/api/devqa/crawl/link-graph", {"pages": "nope"}),
    ("/api/devqa/crawl/filter", {"urls": "nope", "filters": [1]}),
    ("/api/devqa/crawl/chunk", {"markdown": {"a": 1}}),
    ("/api/devqa/crawl/order", {"scored": "nope", "strategy": "bfs"}),
    ("/api/devqa/security/findings/dedup", {"findings": "nope"}),
    ("/api/devqa/security/findings/cvss-guard", {"finding": "nope"}),
    ("/api/devqa/security/coverage", {"discovered": "abc", "probed": []}),
    ("/api/devqa/security/categories/reject", {"categories": 123}),
    ("/api/devqa/security/tools/availability", {"tools": "nope"}),
    ("/api/devqa/qa/js-lint", {"source": 123}),
    ("/api/devqa/qa/suite-report", {"counts": "nope"}),
    ("/api/devqa/qa/cassette-to-test",
     {"cassette": {"name": "x", "exchanges": "nope"}}),
]


async def test_devqa_wrong_typed_fields_are_422_not_500(client):
    for path, payload in WRONG_TYPED:
        resp = await client.post(path, json=payload)
        assert resp.status_code == 422, (path, payload, resp.status_code, resp.text[:200])


async def test_devqa_valid_payloads_unchanged(client):
    resp = await client.post("/api/devqa/spec/mvp-order", json={"items": [
        {"id": "b", "priority": "P1", "depends_on": ["a"]},
        {"id": "a", "priority": "P1"},
        {"id": "c", "priority": "P2"},
    ]})
    assert resp.status_code == 200, resp.text
    assert [t["id"] for t in resp.json()["mvp_tasks"]] == ["a", "b"]
    resp = await client.post("/api/devqa/security/coverage",
                             json={"discovered": 10, "probed": 4})
    assert resp.status_code == 200 and resp.json()["percent"] == 40.0


def test_devqa_helpers_raise_value_error_on_junk():
    # list-of-objects helpers reject non-lists and non-object rows
    for fn in (devqa.mvp_order, devqa.link_graph, devqa.dedup_findings):
        for value in ("nope", 123, 1.5, True, {"a": 1}, [1, "x", None], [[]]):
            with pytest.raises(ValueError):
                fn(value)
    # object helpers reject non-objects (a plain dict is valid input)
    for fn in (devqa.cvss_guard, devqa.suite_report):
        for value in ("nope", 123, 1.5, True, [1], [[]]):
            with pytest.raises(ValueError):
                fn(value)
    for value in (123, 1.5, True, {"a": 1}, [[]], [{"x": 1}]):
        with pytest.raises(ValueError):
            devqa.reject_excluded_categories(value)
