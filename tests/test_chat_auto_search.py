"""Chat auto web-search (SG-0286/SG-0287) — route-level tests.

Proves the wiring, not just the detector (the detector itself is
pinned by test_current_info_eval.py): a POST to /api/chat/stream
with web_search unset must actually call the (mocked) web search for
a detector-positive turn and must NOT call it for a detector-negative
turn, a negated turn, or a turn sent with web search disabled in the
account settings. The manual web_search: true path is unchanged.
The provider stream is the canned fixture from test_clarification.py;
the web search is an AsyncMock returning one fixture result.

Live web-search results are never claimed from these tests — the
search function is mocked and the assertions are about whether it
was called and what the provider was given.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest
from httpx import ASGITransport, AsyncClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from unittest.mock import AsyncMock  # noqa: E402

from backend import (
    llm,  # noqa: E402
    websearch,  # noqa: E402
)
from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.response_events import ResponseEventBuilder  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"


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


def _sse_frames(text: str) -> list[tuple[str | None, str]]:
    """Minimal SSE frame parser for assertions (event line + data)."""
    frames = []
    for raw_block in text.split("\n\n"):
        block = raw_block.strip()
        if not block:
            continue
        ev = None
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].lstrip())
        if ev or data_lines:
            frames.append((ev, "\n".join(data_lines)))
    return frames


@pytest.fixture
def stream_recorder(monkeypatch):
    """Canned provider stream that records the messages it was given."""
    seen: dict = {"messages": None}

    async def stream_fixture(**request):
        seen["messages"] = request.get("messages")
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    return seen


@pytest.fixture
def fixture_search(monkeypatch):
    """Mocked web search returning one fixture result, as the smoke
    server does (tests/e2e/verify_app_smoke.py)."""
    calls: list = []

    async def fake_search(query, max_results=5):
        calls.append(query)
        return [websearch.SearchResult(
            "Smoke search fixture", "https://example.test/fixture",
            "Fixture search result")]

    mock = AsyncMock(side_effect=fake_search)
    monkeypatch.setattr(websearch, "web_search", mock)
    return mock


async def _stream(auth_client, prompt, **extra):
    body = {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": prompt}],
    }
    body.update(extra)
    resp = await auth_client.post("/api/chat/stream", json=body)
    assert resp.status_code == 200, resp.text
    return resp.text


@pytest.mark.asyncio
async def test_auto_search_runs_for_current_information(
    auth_client, stream_recorder, fixture_search,
):
    """SG-0286/SG-0287 + SB-08 consent: a news question searches
    automatically only after the owner opted in to automatic web
    search; grounds the prompt and yields web_search_auto."""
    resp = await auth_client.put(
        "/api/user/settings",
        json={"settings": {"autoWebSearchEnabled": True}})
    assert resp.status_code == 200, resp.text
    text = await _stream(auth_client, "What happened in the news today?")
    assert fixture_search.await_count == 1
    assert "What happened in the news today?" in fixture_search.await_args.args[0]
    last_user = stream_recorder["messages"][-1]["content"]
    assert "Smoke search fixture" in last_user
    frames = _sse_frames(text)
    auto = [json.loads(data) for name, data in frames if name == "web_search_auto"]
    assert len(auto) == 1
    assert auto[0]["auto"] is True
    assert auto[0]["reason"]


@pytest.mark.asyncio
async def test_no_auto_search_for_plain_question(
    auth_client, stream_recorder, fixture_search,
):
    """SG-0287: a stable-knowledge question never searches on its own."""
    text = await _stream(auth_client, "Explain photosynthesis in simple terms")
    assert fixture_search.await_count == 0
    last_user = stream_recorder["messages"][-1]["content"]
    assert "Smoke search fixture" not in last_user
    frames = _sse_frames(text)
    assert not [data for name, data in frames if name == "web_search_auto"]


@pytest.mark.asyncio
async def test_no_auto_search_when_user_declines(
    auth_client, stream_recorder, fixture_search,
):
    """SG-0287: "Follow up without search" must not search — the
    negation suppressor, the same prompt the smoke check relies on."""
    await _stream(auth_client, "Follow up without search")
    assert fixture_search.await_count == 0


@pytest.mark.asyncio
async def test_manual_web_search_still_works(
    auth_client, stream_recorder, fixture_search,
):
    """The manual path is unchanged: web_search: true searches even
    for a question the detector would not flag."""
    text = await _stream(
        auth_client, "Explain photosynthesis in simple terms", web_search=True)
    assert fixture_search.await_count == 1
    last_user = stream_recorder["messages"][-1]["content"]
    assert "Smoke search fixture" in last_user
    # Manual search is not auto-search: no auto event.
    frames = _sse_frames(text)
    assert not [data for name, data in frames if name == "web_search_auto"]


@pytest.mark.asyncio
async def test_auto_search_respects_account_setting(
    auth_client, stream_recorder, fixture_search,
):
    """The webSearchEnabled account setting is the opt-out for the
    automatic path too: off means no search even for a news question."""
    resp = await auth_client.put(
        "/api/user/settings", json={"settings": {"webSearchEnabled": False}})
    assert resp.status_code == 200, resp.text
    await _stream(auth_client, "What happened in the news today?")
    assert fixture_search.await_count == 0
    last_user = stream_recorder["messages"][-1]["content"]
    assert "Smoke search fixture" not in last_user
