"""Round N lane C: chat/thinking/suggestions/voice/research journeys.

Reproduced in real Chromium (desktop + 390px, mock provider)
before fixing: a Research/manual web search that failed (or
found nothing) left no plain note on the reply — the truth sat
only in the collapsed Thinking steps, so the reply looked
web-backed when it was written without sources; an auto-search
failure would even have claimed "Searched the web
automatically". Now the stream carries a web_search_notice,
the reply shows the plain note live and after reload
(generation.web_search_status), and it wins over the
auto-search claim.

Verified working in the same journeys (no change): send/stream,
Stop with queued follow-up returned to the draft, queue while
streaming, Continue on length-truncated and interrupted
replies, edit/regenerate, Thinking real steps expand/collapse,
suggestion chips (junk/vague/duplicates filtered, draft
protected, click sends), draft kept on stream failure/reload/
chat switch with plain error + Retry, dictation tap-to-stop
editable text appended to the draft, plain microphone-refused
and no-engine errors, mic visible beside Send, read-aloud
plain failure in headless Chromium, research citations under
"Context supplied to the model".
"""
import json
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from backend import llm, websearch  # noqa: E402
from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.response_events import ResponseEventBuilder  # noqa: E402

_ratelimit.TEST_MODE = True
FE = ROOT / "mainfiles" / "frontend"
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")


@pytest.fixture
async def auth_client(tmp_path):
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncClient(transport=ASGITransport(app=create_app()),
                           base_url="http://test") as ac:
        resp = await ac.post("/api/auth/register", json={
            "username": "tester", "password": "Password123"})
        assert resp.status_code == 201, resp.text
        csrf = ac.cookies.get("sangam_csrf")
        if csrf:
            ac.headers["X-CSRF-Token"] = csrf
        yield ac
    await engine.dispose()


@pytest.fixture
def canned_stream(monkeypatch):
    async def stream_fixture(**request):
        builder = ResponseEventBuilder(
            "ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()
    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)


def _notices(text):
    out = []
    for block in text.split("\n\n"):
        if "event: web_search_notice" in block:
            data = next(line[5:].strip() for line in block.split("\n")
                        if line.startswith("data:"))
            out.append(json.loads(data))
    return out


async def _stream(client, prompt, **extra):
    body = {"model": "ollama::test-model",
            "messages": [{"role": "user", "content": prompt}]}
    body.update(extra)
    resp = await client.post("/api/chat/stream", json=body)
    assert resp.status_code == 200, resp.text
    return resp.text


@pytest.mark.asyncio
async def test_failed_manual_search_says_so_plainly(
        auth_client, canned_stream, monkeypatch):
    monkeypatch.setattr(websearch, "web_search", AsyncMock(
        side_effect=RuntimeError("search down")))
    text = await _stream(auth_client, "Latest space news",
                         web_search=True)
    assert _notices(text) == [{"status": "failed"}]
    assert '"web_search_status": "failed"' in text


@pytest.mark.asyncio
async def test_empty_search_says_so_plainly(
        auth_client, canned_stream, monkeypatch):
    monkeypatch.setattr(websearch, "web_search",
                        AsyncMock(return_value=[]))
    text = await _stream(auth_client, "Latest space news",
                         web_search=True)
    assert _notices(text) == [{"status": "empty"}]
    assert '"web_search_status": "empty"' in text


@pytest.mark.asyncio
async def test_successful_search_has_no_failure_notice(
        auth_client, canned_stream, monkeypatch):
    monkeypatch.setattr(websearch, "web_search", AsyncMock(
        return_value=[websearch.SearchResult(
            "Fixture", "https://example.test/f", "Snippet")]))
    text = await _stream(auth_client, "Latest space news",
                         web_search=True)
    assert _notices(text) == []
    assert '"web_search_status": "ok"' in text


def test_reply_note_live_and_after_reload():
    assert "web_search_notice" in CHAT
    assert "pendingSearchNotice" in CHAT
    # The failure note wins over the auto-search claim.
    assert CHAT.index("pendingSearchNotice &&") < CHAT.index(
        "pendingAutoSearch &&")
    for text in (CHAT, VIEW):
        assert "Web search unavailable — written without web sources" in text
        assert "found no sources — written without web sources" in text
    assert "web_search_status === 'failed'" in VIEW
    assert "web_search_status === 'empty'" in VIEW
