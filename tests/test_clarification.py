"""
Integration tests for the clarification gate — Implementation Plan Phase 2.

SAFETY: same pattern as test_feedback.py — per-test tmp_path SQLite file,
hard guard against the production DB, TEST_MODE=1 before backend imports.

Covers:
- should_clarify / derive_interpretations unit behavior
- Ambiguous short request -> clarification_request SSE event, user turn persisted
- Long ambiguous request -> normal stream (length exemption)
"""

import asyncio
import json
import os
from contextlib import suppress

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from backend import ratelimit as _ratelimit  # noqa: E402
from backend.capability_orchestration import (  # noqa: E402
    derive_interpretations,
    should_clarify,
)
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.response_intelligence.schema import (  # noqa: E402
    IntentSignal,
    QueryMode,
    ResponseGuidance,
)

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"


def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db.as_posix()}"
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


@pytest.mark.asyncio
async def test_new_conversations_use_the_creators_account_and_request_time(auth_client, monkeypatch):
    import secrets
    from datetime import UTC, datetime

    from backend import llm
    from backend.auth import _hash_password
    from backend.models import Chat, Message, User
    from backend.response_events import ResponseEventBuilder
    from sqlalchemy import select

    async def stream_fixture(**request):
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    reader_credentials = {"username": "other_conversation_reader", "password": "ReaderPassword123"}
    model = "ollama::test-model"

    async with AsyncSessionLocal() as db:
        salt = secrets.token_hex(16)
        db.add(User(username=reader_credentials["username"], password_salt=salt,
                    password_hash=_hash_password(reader_credentials["password"], salt)))
        legacy = Chat(title="Legacy installation conversation", model=model)
        db.add(legacy)
        await db.flush()
        first = Message(chat_id=legacy.id, role="user", content="Legacy saved prompt")
        db.add(first)
        await db.flush()
        second = Message(chat_id=legacy.id, role="assistant", content="Legacy saved reply")
        db.add(second)
        await db.flush()
        assert first.created_at < second.created_at
        legacy_id, source_message_id = legacy.id, first.id
        await db.commit()

    before = datetime.now(UTC)
    explicit = await auth_client.post("/api/chats", json={"title": "Account draft", "model": model})
    assert explicit.status_code == 200, explicit.text
    created = explicit.json()
    assert before <= datetime.fromisoformat(created["created_at"]).replace(tzinfo=UTC) <= datetime.now(UTC)

    streamed = await auth_client.post("/api/chat/stream", json={
        "model": model, "messages": [{"role": "user", "content": "Explain context windows in one short paragraph."}],
    })
    assert streamed.status_code == 200, streamed.text
    streamed_id = next(data for name, data in _sse_frames(streamed.text) if name == "chat_id")

    branch = await auth_client.post(f"/api/chats/{legacy_id}/branches", json={
        "message_id": source_message_id, "model": model,
    })
    assert branch.status_code == 201, branch.text

    imported = await auth_client.post("/api/projects/import", json={
        "version": 1, "project": {"name": "Restored project"},
        "conversations": [{"title": "Restored conversation", "model": model, "messages": []}],
    })
    assert imported.status_code == 201, imported.text
    project_id = imported.json()["project"]["id"]
    project_history = await auth_client.get("/api/chats", params={"project_id": project_id})
    assert [row["title"] for row in project_history.json()] == ["Restored conversation"]
    new_ids = {created["id"], streamed_id, branch.json()["id"], project_history.json()[0]["id"]}

    async with AsyncSessionLocal() as db:
        owner_id = await db.scalar(select(User.id).where(User.username == "tester"))
        assigned = (await db.execute(select(Chat.id, Chat.owner_id).where(Chat.id.in_(new_ids)))).all()
        assert dict(assigned) == dict.fromkeys(new_ids, owner_id)

    owner_history = await auth_client.get("/api/chats", params={"updated_since": before.date().isoformat()})
    assert new_ids <= {row["id"] for row in owner_history.json()}
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as reader:
        login = await reader.post("/api/auth/login", json=reader_credentials)
        assert login.status_code == 200, login.text
        assert {row["id"] for row in (await reader.get("/api/chats")).json()} == {legacy_id}
        assert (await reader.get(f"/api/chats/{legacy_id}")).status_code == 200
        for chat_id in new_ids:
            assert (await reader.get(f"/api/chats/{chat_id}")).status_code == 404
            assert (await reader.get(f"/api/chats/{chat_id}/export")).status_code == 404


@pytest.mark.asyncio
async def test_shared_image_tool_uses_the_account_of_each_chat_stream(auth_client, monkeypatch, tmp_path):
    import secrets
    from types import SimpleNamespace

    from backend import llm
    from backend.api_routes.media_routes import save_media_file
    from backend.auth import _hash_password
    from backend.image_gen.engines import GeneratedImage
    from backend.models import User
    from backend.response_events import ResponseEventBuilder, ResponseEventType
    from backend.tools.builtin import generate_image_handler, generate_image_tool
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr("backend.tools.builtin.is_enabled", lambda name: name == "image_gen")
    image_bytes = b"\x89PNG\r\n\x1a\nfixture"
    engine = SimpleNamespace(
        name="image-fixture", generate=lambda *_args, **_kwargs: [GeneratedImage(image_bytes, "image/png")],
    )
    monkeypatch.setattr("backend.image_gen.service._get_engine", lambda: engine)
    assert "signed-in account" in (await generate_image_handler("Unscoped fixture"))["error"]
    assert not settings.UPLOAD_DIR.exists()
    legacy = save_media_file(image_bytes, "legacy.png", "image/png")

    registry = ToolRegistry()
    registry.register(generate_image_tool)
    executor = ToolExecutor(registry)
    both_streams_started = asyncio.Event()
    arrived = 0
    media_urls = {}

    async def stream_fixture(**request):
        nonlocal arrived
        prompt = request["messages"][-1]["content"]
        arrived += 1
        if arrived == 2:
            both_streams_started.set()
        await asyncio.wait_for(both_streams_started.wait(), timeout=10)
        result, = await executor.execute_multiple([
            ToolCall(id="image-fixture", name="generate_image", arguments={"prompt": prompt}),
        ])
        assert not result.is_error, result.content
        media_urls[prompt] = result.data["image_url"]
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for call_id, media_id in (("image", result.data["media_id"]),
                                  ("repeat", result.data["media_id"]), ("legacy", legacy.id)):
            yield builder.event(ResponseEventType.TOOL_RESULT, metadata={
                "tool_call_id": call_id, "name": "generate_image", "data": {"media_id": media_id},
            })
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    credentials = {"username": "image_stream_reader", "password": "PictureFixture123"}
    salt = secrets.token_hex(16)
    async with AsyncSessionLocal() as db:
        db.add(User(username=credentials["username"], password_salt=salt,
                    password_hash=_hash_password(credentials["password"], salt)))
        await db.commit()

    first_prompt = "Draw a small village and the clouds above it in a quiet evening."
    second_prompt = "Draw a sailboat approaching a quiet harbor in the early evening."

    def request_for(prompt):
        return {"model": "ollama::test-model", "messages": [{"role": "user", "content": prompt}]}

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as reader:
        login = await reader.post("/api/auth/login", json=credentials)
        assert login.status_code == 200, login.text
        reader.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        streams = await asyncio.gather(
            auth_client.post("/api/chat/stream", json=request_for(first_prompt)),
            reader.post("/api/v1/chat/stream", json=request_for(second_prompt)),
        )
        assert all(response.status_code == 200 for response in streams)
        for index, (owner, other, prompt) in enumerate(
            [(auth_client, reader, first_prompt), (reader, auth_client, second_prompt)],
        ):
            media_url = media_urls[prompt]
            assert media_url in streams[index].text
            owned = await owner.get(media_url)
            assert owned.status_code == 200 and owned.content == image_bytes
            assert (await other.get(media_url)).status_code == 404
            chat_id = next(data for name, data in _sse_frames(streams[index].text) if name == "chat_id")
            history_path = f"/api/chats/{chat_id}"
            persisted = await owner.get(history_path)
            assert persisted.status_code == 200
            message = persisted.json()["messages"][-1]
            assert message["role"] == "assistant"
            assert message["content"] == "Generated image."
            attachment, = message["media"]
            assert attachment["generated"] is True and attachment["url"] == media_url
            attachment_path = f"{history_path}/messages/{message['id']}/attachments/{attachment['id']}"
            opened = await owner.get(attachment_path)
            assert opened.status_code == 200 and opened.content == image_bytes
            assert (await other.get(attachment_path)).status_code == 404
            if index == 0:
                branch = await owner.post(f"{history_path}/branches", json={
                    "message_id": message["id"], "model": "ollama::test-model",
                })
                assert branch.status_code == 201, branch.text
                branch_path = f"/api/chats/{branch.json()['id']}"
                copy = (await owner.get(branch_path)).json()["messages"][-1]
                copied = await owner.get(f"{branch_path}/messages/{copy['id']}/attachments/{attachment['id']}")
                assert copied.status_code == 200 and copied.content == image_bytes

    assert "signed-in account" in (await generate_image_handler("After streams"))["error"]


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


async def test_catalog_budget_reserves_reply_and_omits_unsupported_temperature(auth_client, monkeypatch):
    from backend import llm
    from backend.providers.base import ModelInfo
    from backend.response_events import ModelCapabilities, ResponseEventBuilder, UsageInfo

    model_id = "openrouter::fixture/model"
    model = ModelInfo(model_id, "Fixture model", "openrouter", "Fixture", context_window=4096,
                      capabilities=ModelCapabilities(temperature_adjustable=False, max_tokens_adjustable=True,
                                                     sampling_parameters=["top_p", "presence_penalty"]),
                      input_price_per_token_usd=0.000003, output_price_per_token_usd=0.000006)
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: model)

    async def stream_fixture(**request):
        assert request["temperature"] is None
        assert request["max_tokens"] == 3000
        assert request["sampling"] == {"top_p": 0.8, "presence_penalty": 0}
        assert request["messages"][-1]["content"] == "Summarize the available context in one sentence."
        assert all("fixturehistory" not in message["content"] for message in request["messages"])
        builder = ResponseEventBuilder("openrouter", model_id, request["message_id"])
        yield builder.message_start()
        yield builder.text_start()
        for event in builder.text_delta("Fixture response"):
            yield event
        yield builder.text_end()
        yield builder.usage(UsageInfo(input_tokens=100, output_tokens=25))
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    body = {"model": model_id, "temperature": 0.2, "max_tokens": 3000,
            "sampling": {"top_p": 0.8, "top_k": 17, "presence_penalty": 0}, "messages": [
        {"role": "user", "content": "fixturehistory " * 1500},
        {"role": "assistant", "content": "fixturehistory answer " * 1500},
        {"role": "user", "content": "Summarize the available context in one sentence."},
    ]}
    rejected = await auth_client.post("/api/chat/stream", json={**body, "max_tokens": 4096})
    assert rejected.status_code == 422
    assert "leaves no room" in rejected.json()["detail"]
    assert (await auth_client.get("/api/chats")).json() == []
    invalid_sampling = await auth_client.post("/api/chat/stream", json={**body, "sampling": {"top_k": 1.5}})
    assert invalid_sampling.status_code == 422
    response = await auth_client.post("/api/chat/stream", json=body)
    frames = _sse_frames(response.text)
    notice = next(json.loads(data) for event, data in frames if event == "context_budget")
    assert notice["input_budget"] == 840
    assert notice["removed_messages"] == 2
    assert "Fixture response" in response.text
    generation = next(json.loads(data) for event, data in frames if event == "generation_details")
    assert generation["sampling"] == {"top_p": 0.8, "presence_penalty": 0}
    assert generation["usage"] == {"input_tokens": 100, "output_tokens": 25}
    assert generation["estimated_cost_usd"] == pytest.approx(0.00045)
    assert 0 <= generation["first_text_ms"] <= generation["duration_ms"]
    chat_id = next(data for event, data in frames if event == "chat_id")
    saved = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    assert saved["messages"][-1]["generation"] == generation
    assert saved["messages"][-1]["response_time"] == generation["duration_ms"] / 1000

    async def automatic_stream(**request):
        assert request["max_tokens"] is None
        builder = ResponseEventBuilder("openrouter", model_id, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Automatic reply limit."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    model.capabilities.max_tokens_adjustable = False
    monkeypatch.setattr(llm, "stream_response_events", automatic_stream)
    automatic = await auth_client.post("/api/chat/stream", json={**body, "max_tokens": 4096})
    assert (None, "[DONE]") in _sse_frames(automatic.text), automatic.text
    assert "Automatic reply limit." in automatic.text


async def test_openai_known_controls_work_without_a_catalog_cache(auth_client, monkeypatch):
    from backend import llm
    from backend.response_events import ResponseEventBuilder

    delivered = []

    async def stream_fixture(**request):
        delivered.append(request)
        builder = ResponseEventBuilder("openai", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Native model fixture."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: None)
    body = {
        "model": "openai::openai/gpt-6-luna", "temperature": 0, "max_tokens": 4096,
        "sampling": {"top_p": 0.8, "top_k": 12},
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    }
    rejected = await auth_client.post("/api/chat/stream", json={
        **body, "model": "openai::openai/gpt-4.1", "max_tokens": 33_000,
    })
    assert rejected.status_code == 422
    assert "32,768" in rejected.json()["detail"]
    assert not delivered

    for effort in (None, "off"):
        response = await auth_client.post("/api/chat/stream", json={**body, "reasoning_effort": effort})
        assert "Native model fixture." in response.text
    auto, explicit_off = delivered
    # D-VC-13 (SG-0227): a genuinely unspecified turn gets an automatic
    # allocation; the trivial prompt allocates "off" for gpt-6-luna, which
    # unlocks the caller's sampling — the auto leg now matches the
    # explicit "off" leg.
    assert auto["temperature"] == 0 and auto["sampling"] == {"top_p": 0.8}
    assert auto["reasoning_effort"] == "off"
    assert explicit_off["temperature"] == 0 and explicit_off["sampling"] == {"top_p": 0.8}
    assert explicit_off["reasoning_effort"] == "off"


async def test_catalog_reply_limit_returns_before_any_generation(auth_client, monkeypatch):
    from backend import llm
    from backend.providers.base import ModelInfo
    from backend.response_events import ModelCapabilities

    model = ModelInfo(
        "openrouter::fixture/bounded", "Fixture", "openrouter", "OpenRouter",
        context_window=16_000, capabilities=ModelCapabilities(max_output_tokens=4_000, max_tokens_adjustable=True),
    )
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: model)

    def unexpected_stream(**_request):
        pytest.fail("A reply limit beyond the advertised cap must not start a stream")

    monkeypatch.setattr(llm, "stream_response_events", unexpected_stream)
    response = await auth_client.post("/api/chat/stream", json={
        "model": model.id, "max_tokens": 4001,
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    })
    assert response.status_code == 422
    assert "4,000" in response.json()["detail"]
    assert (await auth_client.get("/api/chats")).json() == []


async def test_gemini_catalog_and_saved_reply_use_supported_thinking_efforts(auth_client, monkeypatch):
    from backend import llm
    from backend.response_events import ResponseEventBuilder

    choices = {
        "gemini-3-pro-preview": ["low", "high"],
        "gemini-3.1-flash-lite": ["minimal", "low", "medium", "high"],
        "gemini-4-hydrogen": ["low", "medium", "high", "extra_high"],
        "gemini-4-argon": ["low", "medium", "high"],
    }
    monkeypatch.setattr(llm, "list_models", AsyncMock(return_value=[
        {"id": f"gemini::gemini/{name}", "provider": "gemini", "litellm_id": f"gemini/{name}"}
        for name in choices
    ]))
    models = (await auth_client.get("/api/models")).json()
    assert {model["litellm_id"].removeprefix("gemini/"): model["capabilities"]["reasoning_efforts"]
            for model in models} == choices
    assert all(model["capabilities"]["temperature_adjustable"] is False for model in models)
    assert [model["capabilities"]["max_output_tokens"] for model in models] == [None, None, 65536, 65536]
    assert models[2]["context_window"] == 1_048_576

    sent = []

    async def stream_fixture(**request):
        sent.append(request["reasoning_effort"])
        assert request["temperature"] is None
        builder = ResponseEventBuilder("gemini", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Gemini fixture response."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: None)
    rejected = await auth_client.post("/api/chat/stream", json={
        "model": "gemini::gemini/gemini-4-hydrogen", "max_tokens": 65_537,
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    })
    assert rejected.status_code == 422
    assert "65,536" in rejected.json()["detail"]
    assert not sent
    rejected_flash = await auth_client.post("/api/chat/stream", json={
        "model": "gemini::gemini/gemini-3.8-flash", "max_tokens": 65_537,
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    })
    assert rejected_flash.status_code == 422
    assert "65,536" in rejected_flash.json()["detail"]
    assert not sent
    for name, expected in [("gemini-4-hydrogen", "extra_high"), ("gemini-4-argon", None)]:
        response = await auth_client.post("/api/chat/stream", json={
            "model": f"gemini::gemini/{name}", "temperature": 0.5, "reasoning_effort": "extra_high",
            "messages": [{"role": "user", "content": "Write a short thank-you note."}],
        })
        frames = _sse_frames(response.text)
        chat_id = next(data for event, data in frames if event == "chat_id")
        history = (await auth_client.get(f"/api/chats/{chat_id}")).json()
        assert history["messages"][-1]["generation"].get("reasoning_effort") == expected
    assert sent == ["extra_high", None]


async def test_gemini_separate_reply_budget_preserves_input_history(auth_client, monkeypatch):
    from backend import llm
    from backend.providers.base import ModelInfo
    from backend.response_events import ModelCapabilities, ResponseEventBuilder

    model_id = "gemini::gemini/gemini-3.8-flash"
    model = ModelInfo(model_id, "Gemini 3.8 Flash", "gemini", "Gemini", "gemini/gemini-3.8-flash",
                      context_window=4096, capabilities=ModelCapabilities(max_output_tokens=8192))
    monkeypatch.setattr(llm, "list_models", AsyncMock(return_value=[model]))
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: model)
    catalog = (await auth_client.get("/api/models")).json()
    assert catalog[0]["capabilities"]["separate_output_budget"] is True
    assert catalog[0]["context_window"] == 4096
    assert catalog[0]["capabilities"]["max_output_tokens"] == 8192

    async def stream_fixture(**request):
        assert request["max_tokens"] == 5000
        assert any("earlier fixture" in message["content"] for message in request["messages"])
        builder = ResponseEventBuilder("gemini", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Separate budget kept the history."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    response = await auth_client.post("/api/chat/stream", json={
        "model": model_id, "max_tokens": 5000,
        "messages": [
            {"role": "user", "content": "earlier fixture " * 900},
            {"role": "assistant", "content": "Saved reply."},
            {"role": "user", "content": "Summarize the earlier message in one sentence."},
        ],
    })
    assert "Separate budget kept the history." in response.text
    assert all(event != "context_budget" for event, _ in _sse_frames(response.text))


async def test_catalog_and_cold_chat_agree_on_claude_temperature(auth_client, monkeypatch):
    from backend import llm
    from backend.response_events import ResponseEventBuilder

    model_id = "anthropic::anthropic/claude-sonnet-5"
    monkeypatch.setattr(llm, "list_models", AsyncMock(return_value=[{
        "id": model_id, "provider": "anthropic", "litellm_id": "anthropic/claude-sonnet-5",
    }]))
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: None)
    models = (await auth_client.get("/api/models")).json()
    assert models[0]["capabilities"]["temperature_adjustable"] is False

    async def stream_fixture(**request):
        assert request["temperature"] is None
        assert not request.get("sampling")
        builder = ResponseEventBuilder("anthropic", model_id, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Claude fixture response."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    response = await auth_client.post("/api/chat/stream", json={
        "model": model_id, "temperature": 0.3, "sampling": {"top_p": 0.8},
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    })
    assert "Claude fixture response." in response.text


@pytest.mark.parametrize(
    ("provider", "slug", "window", "reply_budget", "reserved"),
    [
        ("anthropic", "claude-haiku-5-5", 1_000_000, 4096, 4096),
        ("gemini", "gemini-4-argon", 1_048_576, 65_536, 65_536),
        ("gemini", "gemini-3.8-flash", 1_048_576, None, 0),
    ],
)
async def test_chat_reserves_auto_reply_tokens(auth_client, monkeypatch, provider, slug, window, *, reply_budget, reserved):
    from backend import llm
    from backend.context_manager import create_context_manager
    from backend.response_events import ResponseEventBuilder

    litellm_id = f"{provider}/{slug}"
    model_id = f"{provider}::{litellm_id}"
    monkeypatch.setattr(llm, "list_models", AsyncMock(return_value=[
        {"id": model_id, "provider": provider, "litellm_id": litellm_id},
    ]))
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: None)
    catalog = (await auth_client.get("/api/models")).json()
    assert catalog[0]["context_window"] == window
    assert catalog[0]["capabilities"]["auto_reply_tokens"] == reply_budget
    budgets = []

    def record_budget(model, *, reserved_output_tokens):
        budgets.append((model.context_window, reserved_output_tokens))
        return create_context_manager(model, reserved_output_tokens)

    async def stream_fixture(**request):
        assert request["max_tokens"] is None
        builder = ResponseEventBuilder(provider, model_id, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Auto budget fixture."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr("backend.api_routes.chat_stream_routes.create_context_manager", record_budget)
    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    response = await auth_client.post("/api/chat/stream", json={
        "model": model_id, "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    })
    assert "Auto budget fixture." in response.text
    assert budgets == [(window, reserved)]


@pytest.mark.parametrize("cached_metadata", [True, False])
async def test_openrouter_missing_capabilities_use_defaults(auth_client, monkeypatch, cached_metadata):
    from backend import llm
    from backend.providers.base import ModelInfo
    from backend.response_events import ModelCapabilities, ResponseEventBuilder

    model_id = "openrouter::openai/gpt-4o"
    model = ModelInfo(model_id, "Model with incomplete metadata", "openrouter", "OpenRouter",
                      capabilities=ModelCapabilities(reasoning=True))
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model",
                        lambda _: model if cached_metadata else None)
    lookup = AsyncMock(return_value=None)
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.load_openrouter_catalog_model", lookup)

    async def stream_fixture(**request):
        assert request["model_id"] == model_id
        assert request["temperature"] is None
        assert request["max_tokens"] is None
        assert request["reasoning_effort"] is None
        assert request["allow_tools"] is False
        assert not request.get("sampling")
        builder = ResponseEventBuilder("openrouter", model_id, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("A reply using provider defaults."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    response = await auth_client.post("/api/chat/stream", json={
        "model": model_id, "temperature": 0.0, "max_tokens": 12345,
        "sampling": {"top_k": 17}, "reasoning_effort": "high", "disable_saved_memory": True,
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    })
    assert response.status_code == 200, response.text
    frames = dict(_sse_frames(response.text))
    generation = json.loads(frames["generation_details"])
    assert generation["temperature"] is None and generation["max_tokens"] is None
    assert generation["reasoning_effort"] is None and generation["allow_tools"] is False
    assert frames[None] == "[DONE]"
    assert lookup.await_count == (0 if cached_metadata else 1)


async def test_openrouter_cold_chat_looks_up_and_reuses_catalog_limits(auth_client, monkeypatch):
    from collections import OrderedDict

    import httpx
    from backend import llm, providers
    from backend.response_events import ResponseEventBuilder

    model_id = "openrouter::openrouter/fixture/example:free"
    lookups = []

    def respond(request):
        assert request.method == "GET"
        assert str(request.url) == "https://openrouter.ai/api/v1/model/fixture/example:free"
        assert request.headers["Authorization"] == "Bearer fixture-key"
        assert request.content == b""
        lookups.append(request.url)
        return httpx.Response(200, json={"data": {
            "id": "fixture/example:free", "context_length": 8192,
            "supported_parameters": ["max_completion_tokens", "top_p"],
            "top_provider": {"max_completion_tokens": 4096},
        }})

    client_type = httpx.AsyncClient
    monkeypatch.setattr("backend.providers.model_discovery.httpx.AsyncClient", lambda **options: client_type(
        transport=httpx.MockTransport(respond), **options,
    ))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr(providers, "_catalog_models", {})
    monkeypatch.setattr(providers, "_openrouter_catalog_cache", OrderedDict())
    sent = []

    async def stream_fixture(**request):
        sent.append(request)
        builder = ResponseEventBuilder("openrouter", model_id, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("A cached provider-limit fixture."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    body = {"model": model_id, "max_tokens": 4097, "temperature": 0.2,
            "sampling": {"top_p": 0.5, "top_k": 12},
            "messages": [{"role": "user", "content": "Write a short thank-you note."}]}
    rejected = await auth_client.post("/api/chat/stream", json=body)
    assert rejected.status_code == 422
    assert "4,096" in rejected.json()["detail"]
    assert not sent
    assert (await auth_client.get("/api/chats")).json() == []
    accepted = await auth_client.post("/api/chat/stream", json={**body, "max_tokens": 4096})
    assert "A cached provider-limit fixture." in accepted.text
    assert len(lookups) == 1
    assert sent[0]["temperature"] is None
    assert sent[0]["sampling"] == {"top_p": 0.5}


async def test_openrouter_image_reply_uses_the_hosted_contract_and_saves_bytes(auth_client, monkeypatch, tmp_path):
    import base64
    from collections import OrderedDict

    import httpx
    from backend import providers
    from backend.providers import openai_compatible

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aK1sAAAAASUVORK5CYII="
    )
    external_image = "https://example.invalid/image.png"
    inline_image = f"data:image/png;base64,{base64.b64encode(png).decode('ascii')}"
    completions = []

    def respond(request):
        assert request.headers["Authorization"] == "Bearer fixture-key"
        if request.method == "GET":
            model = request.url.path.rsplit("/", 1)[-1]
            assert request.url.path == f"/api/v1/model/fixture/{model}"
            return httpx.Response(200, json={"data": {
                "id": f"fixture/{model}", "context_length": 8192,
                "architecture": {
                    "input_modalities": ["text", "image"] if model == "image-chat" else ["text"],
                    "output_modalities": ["text", "image"] if model == "image-chat" else ["text"],
                },
                "supported_parameters": ["tools", "max_completion_tokens"],
                "pricing": {"prompt": "0.000001", "completion": "0.000004"},
            }})
        assert request.method == "POST" and str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
        completions.append(json.loads(request.content))
        if len(completions) == 2:
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "content_filter", "message": {
                    "refusal": "The provider declined this image.",
                    "images": [{"type": "image_url", "image_url": {"url": inline_image}}],
                }}],
                "usage": {"cost": "NaN"},
            })
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {"content": None, "images": [
                {"type": "image_url", "image_url": {"url": external_image}},
                {"type": "image_url", "image_url": {"url": inline_image}},
            ]}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.025},
        })

    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **options: client_type(
        transport=httpx.MockTransport(respond), **options,
    ))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr(providers, "_catalog_models", {})
    monkeypatch.setattr(providers, "_openrouter_catalog_cache", OrderedDict())
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    request = {"reply_media": "image", "max_tokens": 500, "disable_saved_memory": True,
               "messages": [{"role": "user", "content": "Generate a simple geometric illustration."}]}
    rejected = await auth_client.post("/api/chat/stream", json={**request, "model": "openrouter::fixture/text"})
    assert rejected.status_code == 422, rejected.text
    assert (await auth_client.get("/api/chats")).json() == []
    assert not completions

    uploaded = await auth_client.post("/api/media/upload", files={"file": ("reference.png", png, "image/png")})
    assert uploaded.status_code in {200, 201}, uploaded.text
    request.update(model="openrouter::fixture/image-chat", media_ids=[uploaded.json()["id"]], require_image_input=True)
    accepted = await auth_client.post("/api/chat/stream", json=request)
    assert accepted.status_code == 200, accepted.text
    assert len(completions) == 1
    body = completions[0]
    assert body["model"] == "fixture/image-chat"
    assert body["modalities"] == ["image", "text"] and body["stream"] is False
    assert body["max_completion_tokens"] == 500 and "tools" not in body
    assert body["messages"][-1] == {"role": "user", "content": [
        {"type": "text", "text": request["messages"][-1]["content"]},
        {"type": "image_url", "image_url": {"url": inline_image}},
    ]}
    assert inline_image not in accepted.text and external_image not in accepted.text
    frames = dict(_sse_frames(accepted.text))
    assert frames[None] == "[DONE]"
    saved_generation = json.loads(frames["generation_details"])
    assert saved_generation["reply_media"] == "image" and saved_generation["allow_tools"] is False
    assert "estimated_cost_usd" not in saved_generation
    assert saved_generation["provider_cost_usd"] == 0.025
    assert saved_generation["usage"]["output_tokens"] == 5
    detail = (await auth_client.get(f"/api/chats/{frames['chat_id']}")).json()
    assert detail["messages"][0]["media"][0]["vision_provider"] == "openrouter"
    message = detail["messages"][-1]
    assert message["content"] == "Generated image."
    assert message["generation"] == saved_generation
    attachment, = message["media"]
    assert attachment["filename"] == "Generated image.png"
    path = f"/api/chats/{detail['id']}/messages/{message['id']}/attachments/{attachment['id']}"
    image = await auth_client.get(path)
    assert image.content == png and image.headers["Content-Type"] == "image/png"

    filtered = await auth_client.post("/api/chat/stream", json=request)
    filtered_frames = dict(_sse_frames(filtered.text))
    filtered_chat = (await auth_client.get(f"/api/chats/{filtered_frames['chat_id']}")).json()
    filtered_reply = filtered_chat["messages"][-1]
    assert filtered_reply["content"] == "The provider declined this image."
    assert not filtered_reply["media"]
    assert "provider_cost_usd" not in filtered_reply["generation"]
    assert inline_image not in filtered.text

    monkeypatch.setattr(openai_compatible, "MEDIA_COMPLETION_MAX_BYTES", 64)
    oversized = await auth_client.post("/api/chat/stream", json=request)
    oversized_frames = dict(_sse_frames(oversized.text))
    assert "error" in oversized_frames and None not in oversized_frames
    assert inline_image not in oversized.text and len(completions) == 3
    assert (await auth_client.get(f"/api/chats/{oversized_frames['chat_id']}")).status_code == 404


async def test_openai_audio_reply_saves_the_transcript_and_wav(auth_client, monkeypatch):
    import asyncio
    import base64
    import io
    import wave

    import httpx
    from backend import providers
    from backend.providers import openai_compatible

    clip = io.BytesIO()
    with wave.open(clip, "wb") as writer:
        writer.setparams((1, 2, 24_000, 0, "NONE", "not compressed"))
        writer.writeframes(b"\x00\x00\x50\x00" * 32)
    wav = clip.getvalue()
    encoded = base64.b64encode(wav).decode("ascii")
    requests = []

    async def respond(request):
        assert request.method == "POST" and str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer fixture-key"
        requests.append(json.loads(request.content))
        if len(requests) == 3:
            await asyncio.sleep(60)
        message = {"content": None, "audio": {"data": encoded, "transcript": "The spoken fixture."}}
        if len(requests) > 1:
            message = {"content": "The provider did not return audio this time."}
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": message}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        })

    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **options: client_type(
        transport=httpx.MockTransport(respond), **options,
    ))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr(providers, "_catalog_models", {})
    prompt = "Say a brief greeting aloud."
    body = {"model": "openai::openai/gpt-audio-1.5", "reply_media": "audio", "max_tokens": 512,
            "messages": [{"role": "user", "content": prompt}], "disable_saved_memory": True}
    rejected = await auth_client.post("/api/chat/stream", json={**body, "model": "openai::openai/gpt-4.1"})
    assert rejected.status_code == 422 and not requests
    accepted = await auth_client.post("/api/chat/stream", json=body)
    assert accepted.status_code == 200 and len(requests) == 1
    assert requests[0]["model"] == "gpt-audio-1.5"
    assert requests[0]["modalities"] == ["text", "audio"]
    assert requests[0]["audio"] == {"voice": "alloy", "format": "wav"}
    assert requests[0]["stream"] is False and requests[0]["store"] is False
    assert requests[0]["max_completion_tokens"] == 512 and "tools" not in requests[0]
    assert encoded not in accepted.text

    frames = dict(_sse_frames(accepted.text))
    assert frames[None] == "[DONE]"
    path = f"/api/chats/{frames['chat_id']}"
    saved = (await auth_client.get(path)).json()["messages"][-1]
    assert saved["content"] == "The spoken fixture." and saved["generation"]["reply_media"] == "audio"
    attachment, = saved["media"]
    audio_path = f"{path}/messages/{saved['id']}/attachments/{attachment['id']}"
    audio = await auth_client.get(audio_path)
    assert audio.content == wav and audio.headers["Content-Type"] == "audio/wav"

    body.pop("disable_saved_memory")
    failed = await auth_client.post("/api/chat/stream", json={
        **body, "chat_id": frames["chat_id"], "regenerate": True, "replace_response_id": saved["id"],
    })
    assert failed.status_code == 200 and "event: error" in failed.text and "[DONE]" not in failed.text
    assert len(requests) == 2
    assert (await auth_client.get(path)).json()["messages"][-1]["id"] == saved["id"]
    assert (await auth_client.get(audio_path)).content == wav

    monkeypatch.setattr(openai_compatible, "MEDIA_COMPLETION_TIMEOUT_SECONDS", 0.05)
    timed_out = await auth_client.post("/api/chat/stream", json={
        **body, "chat_id": frames["chat_id"], "regenerate": True, "replace_response_id": saved["id"],
    })
    assert timed_out.status_code == 200 and "[DONE]" not in timed_out.text
    assert len(requests) == 3
    error = json.loads(dict(_sse_frames(timed_out.text))["response_event"])["error"]
    assert error["category"] == "timeout" and error["retryable"] is True
    evidence = await auth_client.get(f"{path}/messages/{saved['id']}/last-failure")
    assert evidence.json()["attempt"]["category"] == "timeout"
    assert (await auth_client.get(audio_path)).content == wav


async def test_chat_original_wav_uses_openai_once_and_keeps_the_recording_out_of_history(auth_client, monkeypatch):
    import base64
    import io
    import wave

    import httpx
    from backend import providers
    from backend.api_routes import chat_stream_routes
    from backend.api_routes.chat_audio import CHAT_AUDIO_CONTENT_TYPE

    def wav_base64(frames):
        output = io.BytesIO()
        with wave.open(output, "wb") as clip:
            clip.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
            clip.writeframes(frames)
        return base64.b64encode(output.getvalue()).decode("ascii")

    original = wav_base64(b"\x00\x00\x7f\x01" * 64)
    reply = wav_base64(b"\x00\x00\x40\x00" * 32)
    requests = []

    def respond(request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer fixture-key"
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {
                "content": None, "audio": {"data": reply, "transcript": "A recording reply."},
            }}],
        })

    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **options: client_type(
        transport=httpx.MockTransport(respond), **options,
    ))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr(providers, "_catalog_models", {})
    summary_due = AsyncMock(return_value=True)
    monkeypatch.setattr(chat_stream_routes, "should_summarize", summary_due)
    headers = {"Content-Type": CHAT_AUDIO_CONTENT_TYPE}
    prompt = "What is happening in the recording?"
    body = {
        "model": "openai::openai/gpt-audio-1.5", "reply_media": "audio", "audio_input": original, "max_tokens": 400,
        "messages": [{"role": "user", "content": prompt}], "disable_saved_memory": True,
    }
    unsupported = await auth_client.post("/api/chat/stream", json={**body, "model": "openai::openai/gpt-4.1"}, headers=headers)
    assert unsupported.status_code == 422 and not requests
    wrong_type = await auth_client.post("/api/chat/stream", json=body)
    assert wrong_type.status_code == 415 and original not in wrong_type.text
    for choice in ({"reply_media": None}, {"regenerate": True}, {"web_search": True}):
        rejected = await auth_client.post("/api/chat/stream", json={**body, **choice}, headers=headers)
        assert rejected.status_code == 422 and original not in rejected.text
    malformed = await auth_client.post("/api/chat/stream", json={**body, "audio_input": "not-a-wav"}, headers=headers)
    assert malformed.status_code == 422 and "not-a-wav" not in malformed.text
    wrong_schema = await auth_client.post("/api/chat/stream", json={**body, "messages": []})
    assert wrong_schema.status_code == 422 and original not in wrong_schema.text
    assert not requests
    assert (await auth_client.get("/api/chats")).json() == []

    response = await auth_client.post("/api/chat/stream", json=body, headers=headers)
    assert response.status_code == 200 and len(requests) == 1, response.text
    summary_due.assert_not_awaited()
    assert requests[0]["modalities"] == ["text", "audio"]
    assert requests[0]["stream"] is False and requests[0]["store"] is False and "tools" not in requests[0]
    wire_prompt = requests[0]["messages"][-1]
    assert wire_prompt["role"] == "user"
    assert wire_prompt["content"] == [
        {"type": "text", "text": prompt},
        {"type": "input_audio", "input_audio": {"data": original, "format": "wav"}},
    ]
    assert original not in response.text

    frames = dict(_sse_frames(response.text))
    assert frames[None] == "[DONE]"
    path = f"/api/chats/{frames['chat_id']}"
    history = await auth_client.get(path)
    assert original not in history.text
    user, assistant = history.json()["messages"]
    assert user["content"] == prompt and not user["media"] and not user["file_ids"]
    assert assistant["generation"]["audio_input"] is True
    assert assistant["content"] == "A recording reply."
    assert len(assistant["media"]) == 1 and assistant["media"][0]["kind"] == "audio"

    body.pop("disable_saved_memory")
    replay = await auth_client.post("/api/chat/stream", json={
        **body, "audio_input": None, "chat_id": frames["chat_id"], "regenerate": True,
        "replace_response_id": assistant["id"],
    })
    assert replay.status_code == 422 and len(requests) == 1


async def test_chat_wav_limits_chunked_requests_before_validation(auth_client, monkeypatch):
    from backend.api_routes import chat_audio

    monkeypatch.setattr(chat_audio, "MAX_CHAT_AUDIO_REQUEST_BYTES", 128)

    async def chunks():
        yield b" " * 120
        yield b"private-recording-padding"

    oversized = await auth_client.post(
        "/api/chat/stream", content=chunks(), headers={"Content-Type": chat_audio.CHAT_AUDIO_CONTENT_TYPE},
    )
    assert oversized.status_code == 413
    assert "private-recording-padding" not in oversized.text
    assert (await auth_client.get("/api/chats")).json() == []


@pytest.mark.parametrize(("model", "effort", "top_p", "expected_effort", "expected_sampling"), [
    # D-VC-13 (SG-0227): a genuinely unspecified turn gets an automatic
    # allocation; the trivial prompt allocates "off" for deepseek, which
    # reaches the wire as "none" and unlocks the caller's temperature /
    # presence_penalty (top_p is dropped when thinking is off).
    ("deepseek-v4-flash", None, 0.97, "none", {"temperature": 0, "presence_penalty": 0}),
    ("deepseek-flash", "max", 0.8, "max", {}),
    ("deepseek-flash", "off", 0.97, "none", {"temperature": 0, "presence_penalty": 0}),
    ("deepseek-v4-pro", "off", 0.7, "none", {"temperature": 0, "presence_penalty": 0, "top_p": 0.7}),
    ("deepseek-v4-pro", "high", 0.97, "high", {}),
])
async def test_deepseek_chat_tuning_reaches_native_wire(
    auth_client, monkeypatch, model, effort, top_p, *, expected_effort, expected_sampling,
):
    import httpx
    from backend import providers
    from openai import AsyncOpenAI

    requests = []

    def respond(request):
        assert str(request.url) == "https://api.deepseek.com/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer fixture-key"
        body = json.loads(request.content)
        requests.append(body)
        chunks = [
            {"choices": [{"index": 0, "delta": {"reasoning_content": "A fixture reasoning packet."}}]},
            {"choices": [{"index": 0, "delta": {"content": "A fixture reply."}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13}},
        ]
        lines = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                              text=lines + "data: [DONE]\n\n")

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr("backend.providers.openai_compatible.AsyncOpenAI", lambda **options: AsyncOpenAI(
        http_client=httpx.AsyncClient(transport=transport), **options,
    ))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr(providers, "_catalog_models", {})
    response = await auth_client.post("/api/chat/stream", json={
        "model": f"deepseek::deepseek/{model}", "reasoning_effort": effort, "max_tokens": 2048,
        "temperature": 0, "sampling": {"top_p": top_p, "presence_penalty": 0, "top_k": 12},
        "allow_tools": effort != "off", "disable_saved_memory": True,
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    })
    assert response.status_code == 200, response.text
    assert "A fixture reply." in response.text and "A fixture reasoning packet." in response.text
    assert any(name == "usage" or "total_tokens" in data for name, data in _sse_frames(response.text))
    assert dict(_sse_frames(response.text))[None] == "[DONE]"
    assert len(requests) == 1
    wire = requests[0]
    assert wire["model"] == ("deepseek-flash" if model == "deepseek-v4-flash" else model)
    assert wire.get("reasoning_effort") == expected_effort
    assert wire["max_tokens"] == 2048
    assert not {"max_completion_tokens", "top_k", "tools"}.intersection(wire)
    assert {key: wire[key] for key in ("temperature", "top_p", "presence_penalty") if key in wire} == expected_sampling


async def test_chat_persists_streamed_citation_metadata(auth_client, monkeypatch):
    from backend import llm
    from backend.response_events import ResponseEventBuilder, ResponseEventType

    model = "ollama::test-model"

    async def stream_fixture(**request):
        builder = ResponseEventBuilder("ollama", model, request["message_id"])
        yield builder.message_start()
        yield builder.event(ResponseEventType.CITATION, content="A direct excerpt", metadata={
            "index": 1, "title": "Direct source", "url": "https://example.com/direct",
        })
        yield builder.event(ResponseEventType.CITATION, content="A wrapped excerpt", metadata={
            "citation": {"index": 2, "title": "Wrapped source", "url": "https://example.com/wrapped"},
        })
        yield builder.event(ResponseEventType.CITATION, content="Malformed optional evidence")
        yield builder.event(ResponseEventType.CITATION, content=json.dumps({
            "index": 3, "label": "Legacy source", "text": "A legacy excerpt",
        }))
        for event in builder.text_delta("Fixture answer"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    result = await auth_client.post("/api/chat/stream", json={
        "model": model, "allow_tools": False, "disable_saved_memory": True,
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    })
    frames = _sse_frames(result.text)
    assert (None, "[DONE]") in frames, result.text
    chat_id = next(value for kind, value in frames if kind == "chat_id")
    chat = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    citations = chat["messages"][-1]["citations"]
    assert [(cite["index"], cite["title"], cite["text"]) for cite in citations] == [
        (1, "Direct source", "A direct excerpt"), (2, "Wrapped source", "A wrapped excerpt"),
        (3, "Legacy source", "A legacy excerpt"),
    ]


@pytest.mark.parametrize(("slug", "effort", "wire_effort", "temperature"), [
    ("mistral-small-2603", "off", "none", 0),
    ("mistral-medium-3-5", "high", "high", None),
    ("mistral-large-4-0", "off", None, 0.25),
    ("mistral-large-latest", "medium", "medium", None),
])
async def test_mistral_native_chat_applies_exact_controls(auth_client, monkeypatch, slug, effort, wire_effort, *, temperature):
    import httpx
    from backend import providers

    model = f"mistral::mistral/{slug}"
    requests = []
    thinking = wire_effort != "none"

    def respond(request):
        assert str(request.url) == "https://api.mistral.ai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer fixture-key"
        requests.append(json.loads(request.content))
        content = [
            [{"type": "thinking", "thinking": [{"type": "text", "text": "First thought. "}]}],
            [{"type": "thinking", "thinking": [{"type": "text", "text": "Last thought."}]},
             {"type": "private", "text": "internal-metadata"},
             {"type": "text", "text": "A fixture "}],
            "answer.",
        ] if thinking else ["A fixture answer."]
        packets = [{"choices": [{"delta": {"content": item}, "finish_reason": None}]} for item in content]
        packets.extend((
            {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19}},
        ))
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text="".join(
            f"data: {json.dumps(packet)}\n\n" for packet in packets
        ) + "data: [DONE]\n\n")

    http_client = httpx.AsyncClient
    transport = httpx.MockTransport(respond)
    monkeypatch.setattr("backend.providers.openai_compatible.httpx.AsyncClient",
                        lambda **kwargs: http_client(transport=transport, **kwargs))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr(providers, "_catalog_models", {})

    sampling = {"top_p": 1 if temperature == 0 else 0.9, "top_k": 24, "frequency_penalty": 0, "presence_penalty": 0.4}
    payload = {
        "model": model, "reasoning_effort": effort, "temperature": temperature, "max_tokens": 2048,
        "sampling": {**sampling, "repeat_penalty": 1.2},
        "disable_saved_memory": True,
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    }
    if temperature == 0:
        rejected = await auth_client.post("/api/chat/stream", json={
            **payload, "sampling": {**sampling, "top_p": 0.75},
        })
        assert rejected.status_code == 422 and "Top-p must be 1" in rejected.json()["detail"]
        assert requests == []

    response = await auth_client.post("/api/chat/stream", json=payload)
    assert response.status_code == 200, response.text
    frames = _sse_frames(response.text)
    assert (None, "[DONE]") in frames and len(requests) == 1
    body = requests[0]
    assert body["model"] == slug and body["stream"] is True and body["max_tokens"] == 2048
    assert body.get("reasoning_effort") == wire_effort
    assert ("temperature" in body) == (temperature is not None)
    assert body.get("temperature") == temperature
    assert {key: body[key] for key in sampling} == sampling
    assert {"tools", "repeat_penalty", "max_completion_tokens"}.isdisjoint(body)
    events = [json.loads(value) for name, value in frames if name == "response_event"]
    assert "".join(event["content"] for event in events if event["type"] == "text_delta") == "A fixture answer."
    thoughts = [event["content"] for event in events if event["type"] == "reasoning_delta"]
    assert thoughts == (["First thought. ", "Last thought."] if thinking else [])
    assert "internal-metadata" not in response.text
    assert any(event.get("usage", {}).get("total_tokens") == 19 for event in events if event.get("usage"))


@pytest.mark.parametrize(("slug", "effort", "wire_effort", "temperature", "max_tokens", "usage_location"), [
    ("openai/gpt-oss-20b", "high", "high", 0, 2048, "usage"),
    ("openai/gpt-oss-120b", "off", None, None, None, "x_groq"),
])
async def test_groq_native_chat_applies_exact_controls(
    auth_client, monkeypatch, slug, effort, wire_effort, *, temperature, max_tokens, usage_location,
):
    import httpx
    from backend import providers
    from openai import AsyncOpenAI

    model = f"groq::groq/{slug}"
    requests = []

    def respond(request):
        assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer fixture-key"
        requests.append(json.loads(request.content))
        usage = {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19}
        packets = [
            {"choices": [{"index": 0, "delta": {
                "content": "A fixture answer.", "reasoning": "raw reasoning marker",
                "reasoning_content": "alternate reasoning marker",
            }}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
            {"choices": [], **({"usage": usage} if usage_location == "usage" else {"x_groq": {"usage": usage}})},
        ]
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text="".join(
            f"data: {json.dumps(packet)}\n\n" for packet in packets
        ) + "data: [DONE]\n\n")

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr("backend.providers.openai_compatible.AsyncOpenAI",
                        lambda **kwargs: AsyncOpenAI(http_client=httpx.AsyncClient(transport=transport), **kwargs))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr(providers, "_catalog_models", {})
    payload = {
        "model": model, "reasoning_effort": effort, "temperature": temperature, "max_tokens": max_tokens,
        "sampling": {"top_p": 0.75, "top_k": 24, "presence_penalty": 0.4, "frequency_penalty": 0.5},
        "disable_saved_memory": True, "allow_tools": False,
        "messages": [{"role": "user", "content": "Write a short thank-you note."}],
    }
    rejected = await auth_client.post("/api/chat/stream", json={**payload, "max_tokens": 65_537})
    assert rejected.status_code == 422 and "65,536 output tokens" in rejected.json()["detail"]
    assert requests == []

    response = await auth_client.post("/api/chat/stream", json=payload)
    assert response.status_code == 200, response.text
    frames = _sse_frames(response.text)
    assert (None, "[DONE]") in frames and len(requests) == 1
    body = requests[0]
    assert body["model"] == slug and body["stream"] is True
    assert body["include_reasoning"] is False and body["tool_choice"] == "none"
    assert body["top_p"] == 0.75
    for key, value in (
        ("temperature", temperature), ("reasoning_effort", wire_effort), ("max_completion_tokens", max_tokens),
    ):
        assert body.get(key) == value and (key in body) == (value is not None)
    assert {"tools", "top_k", "presence_penalty", "frequency_penalty", "max_tokens"}.isdisjoint(body)
    events = [json.loads(value) for name, value in frames if name == "response_event"]
    assert "".join(event["content"] for event in events if event["type"] == "text_delta") == "A fixture answer."
    assert any(event.get("usage", {}).get("total_tokens") == 19 for event in events if event.get("usage"))
    assert "reasoning marker" not in response.text
    chat_id = next(value for kind, value in frames if kind == "chat_id")
    saved = await auth_client.get(f"/api/chats/{chat_id}")
    assert saved.json()["messages"][-1]["content"] == "A fixture answer."
    assert "reasoning marker" not in saved.text


@pytest.mark.parametrize(("tool_names", "offered", "unoffered_call"), [
    (None, True, False),
    (["create_bar_chart"], True, False),
    (["create_line_chart"], False, False),
    ([], False, False),
    (["create_bar_chart"], True, True),
])
async def test_deepseek_chat_enforces_chart_selection(auth_client, monkeypatch, tool_names, offered, unoffered_call):
    import httpx
    from backend import providers
    from backend.tools.charts import CHART_TOOL_NAME
    from openai import AsyncOpenAI

    data = [
        {"title": "First", "rows": [{"label": "A", "value": 2}]},
        {"title": "Second", "rows": [{"label": "B", "value": 3}]},
    ]
    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        assert body["reasoning_effort"] == "none"
        assert [tool["function"]["name"] for tool in body.get("tools", [])] == ([CHART_TOOL_NAME] if offered else [])
        if not offered:
            deltas = [({"content": "Fixture text without charts."}, "stop")]
        elif unoffered_call:
            deltas = [({"tool_calls": [{
                "index": 0, "id": "unoffered", "type": "function",
                "function": {"name": "create_line_chart", "arguments": "{}"},
            }]}, "tool_calls")]
        elif len(requests) == 1:
            initial = [
                {"index": index, "id": f"chart-{index}", "type": "function",
                 "function": {"name": CHART_TOOL_NAME, "arguments": ""}}
                for index in range(len(data))
            ]
            details = [{"index": index, "function": {"arguments": json.dumps(item)}}
                       for index, item in enumerate(data)]
            deltas = [({"tool_calls": initial}, None), ({"tool_calls": details[::-1]}, None),
                      ({}, "tool_calls")]
        else:
            assert len(requests) == 2
            assistant, first, second = body["messages"][-3:]
            assert [json.loads(call["function"]["arguments"]) for call in assistant["tool_calls"]] == data
            assert [item["tool_call_id"] for item in (first, second)] == ["chart-0", "chart-1"]
            deltas = [({"content": "Both fixture charts are ready."}, "stop")]
        lines = []
        for delta, reason in deltas:
            chunk = {"choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
            lines.append(f"data: {json.dumps(chunk)}\n\n")
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                              text="".join(lines) + "data: [DONE]\n\n")

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr("backend.providers.openai_compatible.AsyncOpenAI", lambda **options: AsyncOpenAI(
        http_client=httpx.AsyncClient(transport=transport), **options,
    ))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    response = await auth_client.post("/api/chat/stream", json={
        "model": "deepseek::deepseek/deepseek-flash", "reasoning_effort": "off",
        "disable_saved_memory": True,
        **({"tool_names": tool_names} if tool_names is not None else {}),
        "messages": [{"role": "user", "content": "Create a bar chart for each of the sample responses."}],
    })
    assert response.status_code == 200, response.text
    artifacts = [json.loads(payload) for _, payload in _sse_frames(response.text)
                 if '"type":"artifact_start"' in payload]
    if unoffered_call:
        assert len(requests) == 1
        assert '"type":"tool_start"' not in response.text and not artifacts
        assert '"type":"error"' in response.text
    else:
        assert len(requests) == (2 if offered else 1)
        assert ("Both fixture charts are ready." if offered else "Fixture text without charts.") in response.text
        assert [artifact["metadata"]["title"] for artifact in artifacts] == (["First", "Second"] if offered else [])
        if offered:
            events = [json.loads(value) for kind, value in _sse_frames(response.text) if kind == "response_event"]
            phases = [(event["metadata"]["tool_call_id"], event["type"]) for event in events
                      if event["type"] in {"tool_start", "tool_input_delta", "tool_end"}]
            assert phases == [(f"chart-{index}", phase) for index in range(2)
                              for phase in ("tool_start", "tool_input_delta", "tool_end")]


async def test_chat_regeneration_keeps_omitted_tool_selection(auth_client, monkeypatch):
    from backend import llm
    from backend.response_events import ResponseEventBuilder

    model = "ollama::test-model"
    chat = (await auth_client.post("/api/chats", json={"model": model})).json()
    path = f"/api/chats/{chat['id']}"
    calls = []
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.read_ollama_chat_details",
                        AsyncMock(return_value={"capabilities": ["tools"]}))

    async def stream_fixture(**request):
        calls.append((request.get("allow_tools", True), request.get("tool_names")))
        builder = ResponseEventBuilder("ollama", model, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Fixture answer"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    request = {
        "model": model, "chat_id": chat["id"],
        "messages": [{"role": "user", "content": "Summarize the state of the launch approval in one sentence."}],
    }
    invalid = await auth_client.post("/api/chat/stream", json={**request, "tool_names": ["unavailable"]})
    assert invalid.status_code == 422
    # D-STAB7-2/P51B111-A: the field-error list lives in
    # error.details.errors; `detail` is the plain sentence.
    assert invalid.json()["detail"] == (
        "Choose one of the available options for tool names item 1.")
    assert invalid.json()["error"]["details"]["errors"][0]["loc"] == ["body", "tool_names", 0]
    selected = ["calculate_arithmetic"]
    for selection, enabled in ((selected, True), ([], False)):
        first = await auth_client.post("/api/chat/stream", json={**request, "tool_names": selection})
        assert (None, "[DONE]") in _sse_frames(first.text)
        saved = (await auth_client.get(path)).json()["messages"][-1]
        assert saved["generation"]["tool_names"] == selection
        assert saved["generation"]["allow_tools"] == enabled
        replacement = await auth_client.post("/api/chat/stream", json={
            **request, "regenerate": True, "replace_response_id": saved["id"],
        })
        assert (None, "[DONE]") in _sse_frames(replacement.text), replacement.text
        assert calls[-2:] == [(enabled, selection)] * 2


@pytest.mark.parametrize("details", [
    {"capabilities": ["completion", "tools"], "thinking": {"values": ["low", "high"]}},
    {},
])
async def test_local_chat_uses_selected_model_details(auth_client, monkeypatch, details):
    from backend import llm
    from backend.response_events import ResponseEventBuilder

    model_id = "ollama::ollama/renamed-model:latest"
    has_metadata = bool(details)
    lookup = AsyncMock(return_value=details)
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.read_ollama_chat_details", lookup)

    async def stream_fixture(**request):
        assert request["ollama_details"] == details
        assert request.get("allow_tools", True) is has_metadata
        assert request.get("tool_prompt") == ("Explain the example in one sentence." if has_metadata else None)
        assert request["reasoning_effort"] == ("high" if has_metadata else None)
        builder = ResponseEventBuilder("ollama", model_id, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("The local reply completed."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    response = await auth_client.post("/api/chat/stream", json={
        "model": model_id, "reasoning_effort": "high", "disable_saved_memory": True,
        "messages": [{"role": "user", "content": "Explain the example in one sentence."}],
    })
    lookup.assert_awaited_once_with(model_id)
    frames = dict(_sse_frames(response.text))
    assert frames[None] == "[DONE]"
    generation = json.loads(frames["generation_details"])
    assert generation["reasoning_effort"] == ("high" if has_metadata else None)
    assert generation["allow_tools"] is has_metadata


async def test_compare_limits_keep_provider_details_private(auth_client, monkeypatch):
    import httpx
    from backend import llm

    marker = "fixture-private-account-identifier"
    first, second = "deepseek::deepseek-flash", "mock::fixture"

    async def stream_fixture(model_id, *args, **kwargs):
        if model_id == first:
            request = httpx.Request("POST", "https://provider.example.test/chat")
            response = httpx.Response(429, request=request, headers={"Retry-After": "15"},
                                      json={"error": {"code": marker, "message": marker}})
            raise httpx.HTTPStatusError(marker, request=request, response=response)
        yield "Fixture reply"

    monkeypatch.setattr(llm, "stream_completion", stream_fixture)
    for path in ("/api/compare", "/api/compare/stream"):
        response = await auth_client.post(path, json={"prompt": "Compare two replies.", "models": [first, second]})
        assert response.status_code == 200, response.text
        assert "Wait at least 15 seconds" in response.text
        assert "Fixture reply" in response.text
        assert marker not in response.text


async def test_model_catalog_probes_local_and_cloud_concurrently(auth_client, monkeypatch):
    from backend import providers
    from backend.providers.base import ModelInfo

    local_started, cloud_started = asyncio.Event(), asyncio.Event()

    async def local(**kwargs):
        local_started.set()
        await cloud_started.wait()
        return [ModelInfo("ollama::fixture", "Local fixture", "ollama", "Ollama", litellm_id="ollama/fixture")]

    async def cloud(*args, **kwargs):
        cloud_started.set()
        await local_started.wait()
        return [ModelInfo("groq::fixture", "Hosted fixture", "groq", "Groq", litellm_id="groq/fixture")]

    monkeypatch.setattr(providers, "list_linked_providers", AsyncMock(return_value=["groq"]))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr(providers, "fetch_ollama_models", local)
    monkeypatch.setattr(providers, "fetch_models_from_provider", cloud)
    monkeypatch.setattr(providers, "_catalog_models", {})
    monkeypatch.setattr("backend.api_routes.models_routes.read_model_details", AsyncMock(return_value={}))
    response = await asyncio.wait_for(auth_client.get("/api/models"), timeout=3)
    assert response.status_code == 200, response.text
    assert [m["id"] for m in response.json() if m["provider"] != "auto"] == ["ollama::fixture", "groq::fixture"]  # P7-6 auto entries appended


async def test_model_catalog_exposes_partial_coverage_without_retaining_rejected_provider(auth_client, monkeypatch):
    import httpx
    from backend import providers

    stage = "complete"
    first_id = "openrouter::openrouter/fixture/first"
    new_id = "openrouter::openrouter/fixture/new"
    monkeypatch.setattr(providers, "fetch_ollama_models", AsyncMock(return_value=[]))
    monkeypatch.setattr(providers, "list_linked_providers", AsyncMock(return_value=["openrouter", "groq"]))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="catalog-fixture"))
    monkeypatch.setattr(providers, "_catalog_models", {})

    def respond(request):
        if request.url.host == "api.groq.com":
            return httpx.Response(200, json={"data": [{"id": "fixture-groq"}]})
        assert request.url.host == "openrouter.ai"
        assert request.headers["Authorization"] == "Bearer catalog-fixture"
        if stage == "rejected":
            return httpx.Response(401, json={"error": "Credentials rejected"})
        if request.url.params.get("fixture") == "next":
            return httpx.Response(503, json={"error": "Page unavailable"})
        if stage == "partial":
            return httpx.Response(200, json={"data": [{"id": "fixture/new"}], "next": "?fixture=next"})
        return httpx.Response(200, json={"data": [{"id": "fixture/first"}]})

    client_type = httpx.AsyncClient
    monkeypatch.setattr("backend.providers.model_discovery.httpx.AsyncClient", lambda **options: client_type(
        transport=httpx.MockTransport(respond), **options,
    ))
    origin = {"Origin": "http://localhost:5500"}
    complete = await auth_client.get("/api/models", headers=origin)
    assert complete.status_code == 200 and len([m for m in complete.json() if m["provider"] != "auto"]) == 2
    assert "x-sangam-incomplete-providers" not in complete.headers
    assert providers.get_catalog_model(first_id) is not None
    stage = "partial"
    from backend.api_routes.models_routes import reset_model_catalog_cache
    reset_model_catalog_cache()  # FIX6: 30s fresh cache is the contract
    partial = await auth_client.get("/api/models", headers=origin)
    assert partial.status_code == 200
    assert partial.headers["x-sangam-incomplete-providers"] == "openrouter"
    assert "x-sangam-incomplete-providers" in partial.headers["access-control-expose-headers"].lower()
    assert {model["provider"] for model in partial.json()} == {"openrouter", "groq", "auto"}
    assert new_id in {model["id"] for model in partial.json()}
    assert providers.get_catalog_model(first_id) is not None
    stage = "rejected"
    reset_model_catalog_cache()
    rejected = await auth_client.get("/api/models", headers=origin)
    assert rejected.status_code == 200
    assert "x-sangam-incomplete-providers" not in rejected.headers
    assert {model["provider"] for model in rejected.json()} == {"groq", "auto"}
    assert providers.get_catalog_model(first_id) is None


async def test_model_catalog_cache_ignores_older_refresh(auth_client, monkeypatch):
    from collections import OrderedDict

    from backend import providers
    from backend.providers.base import ModelInfo

    old_id = "openrouter::openrouter/fixture/old"
    new_id = "openrouter::openrouter/fixture/new"
    started, release = asyncio.Event(), asyncio.Event()
    requests = 0

    async def fetch(api_key, config, *, incomplete=None):
        nonlocal requests
        assert config.provider_id == "openrouter"
        requests += 1
        if requests == 1:
            started.set()
            await asyncio.wait_for(release.wait(), timeout=10)
            return [ModelInfo(old_id, "Old", "openrouter", "OpenRouter")]
        return [ModelInfo(new_id, "Current", "openrouter", "OpenRouter")]

    monkeypatch.setattr(providers, "fetch_ollama_models", AsyncMock(return_value=[]))
    monkeypatch.setattr(providers, "list_linked_providers", AsyncMock(return_value=["openrouter"]))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture"))
    monkeypatch.setattr(providers, "fetch_models_from_provider", fetch)
    monkeypatch.setattr(providers, "_catalog_models", {})
    monkeypatch.setattr(providers, "_openrouter_catalog_cache", OrderedDict())
    # FIX6-SPEED: concurrent /models callers single-flight one
    # probe (the second joins the first instead of racing a second
    # refresh that could land older-over-newer in the catalogue).
    first = asyncio.create_task(auth_client.get("/api/models"))
    try:
        await asyncio.wait_for(started.wait(), timeout=10)
        second = asyncio.create_task(auth_client.get("/api/models"))
        await asyncio.sleep(0.2)
        assert requests == 1  # joined, not a second probe
    finally:
        release.set()
        older = await first
        joined = await second
    assert [m["id"] for m in older.json() if m["provider"] != "auto"] == [old_id]
    assert [m["id"] for m in joined.json() if m["provider"] != "auto"] == [old_id]
    assert providers.get_catalog_model(old_id) is not None
    # A later refresh replaces it; the older catalogue is gone.
    from backend.api_routes.models_routes import reset_model_catalog_cache
    reset_model_catalog_cache()
    current = await auth_client.get("/api/models")
    assert [m["id"] for m in current.json() if m["provider"] != "auto"] == [new_id]
    assert providers.get_catalog_model(new_id) is not None
    assert providers.get_catalog_model(old_id) is None


async def test_claude_adaptive_catalog_and_real_adapter_stream(auth_client, monkeypatch):
    import httpx
    from backend import llm, providers
    from backend.providers.base import ModelInfo
    from backend.response_events import ModelCapabilities

    name = "claude-opus-5-5"
    model_id = f"anthropic::anthropic/{name}"
    model = ModelInfo(model_id, "Claude Opus 5.5", "anthropic", "Anthropic", f"anthropic/{name}",
                      capabilities=ModelCapabilities(tools=True))
    monkeypatch.setattr(llm, "list_models", AsyncMock(return_value=[model]))
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: None)

    catalog = (await auth_client.get("/api/models")).json()
    capabilities = catalog[0]["capabilities"]
    assert catalog[0]["context_window"] == 1_000_000
    assert capabilities["max_output_tokens"] == 128_000
    assert capabilities["reasoning_efforts"] == ["low", "medium", "high", "extra_high", "max"]
    assert capabilities["temperature_adjustable"] is False
    # P9-AGENT-LIVE: Claude native drives all offered tools, not
    # charts only.
    assert capabilities["tools"] is True
    assert capabilities["chart_tools"] is True

    payloads = []
    frames = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 2}}},
        {"type": "ping"},
        {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "A public summary."}},
        {"type": "content_block_delta", "delta": {"type": "signature_delta", "signature": "not-for-chat"}},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Claude fixture response."}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
         "usage": {"output_tokens": 30, "output_tokens_details": {"thinking_tokens": 20}}},
        {"type": "message_stop"},
    ]

    def respond(request):
        if request.method == "GET":
            assert str(request.url) == "https://api.anthropic.com/v1/models"
            return httpx.Response(200, json={"data": [{"id": name}]})
        assert str(request.url) == "https://api.anthropic.com/v1/messages"
        assert request.headers["x-api-key"] == "fixture-key"
        assert request.headers["anthropic-version"] == "2026-10-21"
        payloads.append(json.loads(request.content))
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text="".join(
            f"event: {frame['type']}\ndata: {json.dumps(frame)}\n\n" for frame in frames
        ))

    client_type = httpx.AsyncClient
    monkeypatch.setattr("backend.providers.anthropic.httpx.AsyncClient", lambda **options: client_type(
        transport=httpx.MockTransport(respond), **options,
    ))

    for effort, effective in [("extra_high", "extra_high"), ("off", None)]:
        response = await auth_client.post("/api/chat/stream", json={
            "model": model_id, "reasoning_effort": effort, "max_tokens": 2048, "temperature": 0.3,
            "messages": [
                {"role": "system", "content": "Use plain language."},
                {"role": "user", "content": "Write a short thank-you note."},
            ],
        })
        assert "Claude fixture response." in response.text
        assert "A public summary." in response.text
        assert "not-for-chat" not in response.text
        events = _sse_frames(response.text)
        chat_id = next(data for event, data in events if event == "chat_id")
        history = (await auth_client.get(f"/api/chats/{chat_id}")).json()
        generation = history["messages"][-1]["generation"]
        assert generation.get("reasoning_effort") == effective
        assert generation["allow_tools"] is False
        assert generation["usage"] == {"input_tokens": 12, "output_tokens": 30,
                                       "cached_input_tokens": 2, "reasoning_tokens": 20}

    assert payloads[0]["output_config"] == {"effort": "xhigh"}
    assert "output_config" not in payloads[1]
    for payload in payloads:
        assert payload["thinking"] == {"type": "adaptive", "display": "summarized"}
        assert payload["max_tokens"] == 2048
        assert all(message["role"] != "system" for message in payload["messages"])
        # SB-06: a client-sent "system" message is untrusted data,
        # never system policy — it rides in messages, not system.
        assert "Use plain language." not in payload["system"]
        assert "Use plain language." in json.dumps(payload["messages"])
        assert "temperature" not in payload
        assert "tools" not in payload


@pytest.mark.parametrize("scenario", ["signed", "line", "disabled", "wrong_tool", "unsigned", "truncated"])
async def test_claude_chart_continuation_stays_private(auth_client, monkeypatch, scenario):
    import httpx
    from backend import providers
    from backend.tools.charts import CHART_TOOL_NAME, LINE_CHART_TOOL_NAME

    model = "anthropic::anthropic/claude-opus-5-5"
    signature = "provider-only-signature-fixture"
    redacted = "provider-only-redacted-fixture"
    charts = [
        {"title": "Orchard survey", "rows": [{"label": "Oak", "value": 4}, {"label": "Maple", "value": 1}]},
        {"title": "Garden survey", "rows": [{"label": "Iris", "value": 3}, {"label": "Tulip", "value": 2}]},
    ]
    chart_kind = "line" if scenario == "line" else "bar"
    chart_tool = LINE_CHART_TOOL_NAME if chart_kind == "line" else CHART_TOOL_NAME
    requests = []
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: None)
    original_execute = providers.executor.execute_multiple
    executed = []

    async def execute(calls, **_kw):
        assert all(call.name == chart_tool for call in calls)
        executed.extend(calls)
        return await original_execute(calls)

    monkeypatch.setattr(providers.executor, "execute_multiple", execute)

    def block_event(index, event, **kwargs):
        return {"type": f"content_block_{event}", "index": index, **kwargs}

    def closed_round(blocks, reason):
        return [
            {"type": "message_start", "message": {"usage": {"input_tokens": 70}}},
            *blocks,
            {"type": "message_delta", "delta": {"stop_reason": reason}, "usage": {"output_tokens": 15}},
            {"type": "message_stop"},
        ]

    def reply():
        return closed_round([
            block_event(0, "start", content_block={"type": "text", "text": ""}),
            block_event(0, "delta", delta={"type": "text_delta", "text": "Survey complete."}),
            block_event(0, "stop"),
        ], "end_turn")

    def respond(request):
        assert request.method == "POST"
        payload = json.loads(request.content)
        requests.append(payload)
        if scenario == "disabled":
            assert "tools" not in payload
            frames = reply()
        elif len(requests) == 1:
            assert [tool["name"] for tool in payload["tools"]] == [chart_tool]
            assert payload["thinking"]["type"] == "adaptive"
            assert payload["tools"][0]["input_schema"]["type"] == "object"
            blocks = [
                block_event(0, "start", content_block={"type": "thinking", "thinking": "", "signature": ""}),
                block_event(0, "delta", delta={"type": "thinking_delta", "thinking": "Public summary."}),
                *([] if scenario == "unsigned" else [
                    block_event(0, "delta", delta={"type": "signature_delta", "signature": signature}),
                ]),
                block_event(0, "stop"),
                block_event(1, "start", content_block={"type": "redacted_thinking", "data": redacted}),
                block_event(1, "stop"),
            ]
            for index, chart in enumerate(charts, start=2):
                name = "other_unavailable_tool" if scenario == "wrong_tool" and index == 3 else chart_tool
                raw_input = json.dumps(chart)
                blocks.extend([
                    block_event(index, "start", content_block={
                        "type": "tool_use", "id": f"fixture-{index}", "name": name, "input": {},
                    }),
                    block_event(index, "delta", delta={"type": "input_json_delta", "partial_json": raw_input[:15]}),
                    block_event(index, "delta", delta={"type": "input_json_delta", "partial_json": raw_input[15:]}),
                    block_event(index, "stop"),
                ])
            frames = closed_round(blocks, "tool_use")
            if scenario == "truncated":
                frames.pop()
        else:
            assert scenario in {"signed", "line"}
            assert payload["messages"][-2] == {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "Public summary.", "signature": signature},
                {"type": "redacted_thinking", "data": redacted},
                *[{"type": "tool_use", "id": f"fixture-{index}", "name": chart_tool, "input": chart}
                  for index, chart in enumerate(charts, start=2)],
            ]}
            results = payload["messages"][-1]
            assert results["role"] == "user"
            assert [block["tool_use_id"] for block in results["content"]] == ["fixture-2", "fixture-3"]
            assert all(block["type"] == "tool_result" and block["is_error"] is False for block in results["content"])
            frames = reply()
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text="".join(
            f"event: {frame['type']}\ndata: {json.dumps(frame)}\n\n" for frame in frames
        ))

    client_type = httpx.AsyncClient
    monkeypatch.setattr("backend.providers.anthropic.httpx.AsyncClient", lambda **options: client_type(
        transport=httpx.MockTransport(respond), **options,
    ))
    response = await auth_client.post("/api/chat/stream", json={
        "model": model, "allow_tools": scenario != "disabled",
        "messages": [{"role": "user", "content": f"Create a {chart_kind} chart for the orchard and garden surveys."}],
    })
    assert response.status_code == 200
    assert signature not in response.text and redacted not in response.text
    bodies = _sse_frames(response.text)
    if scenario in {"signed", "line"}:
        assert len(requests) == 2 and len(executed) == 2
        assert "Survey complete." in response.text and "Orchard survey" in response.text
        assert f"application/vnd.sangam.{chart_kind}-chart+json" in response.text
        chat_id = next(data for event, data in bodies if event == "chat_id")
        history = await auth_client.get(f"/api/chats/{chat_id}")
        assert history.json()["messages"][-1]["generation"]["usage"]["output_tokens"] == 30
        assert signature not in history.text and redacted not in history.text
    else:
        assert len(requests) == 1 and not executed
        if scenario == "disabled":
            assert "Survey complete." in response.text
        else:
            assert any(event == "error" for event, _ in bodies)
            assert "Survey complete." not in response.text


@pytest.mark.asyncio
async def test_claude_native_path_resumes_after_signed_chart_turn(auth_client, monkeypatch):
    """SG-0432: cross-turn signed continuation. After a signed chart turn,
    the next user turn resumes on the native Messages path: the signed
    thinking blocks are turn-scoped by design (decision D-P1E-1 — they never
    leave the server, so the next turn carries plain-text history), the
    thinking effort stays intact, and the LiteLLM fallback is never used."""
    import httpx
    from backend import providers
    from backend.tools.charts import CHART_TOOL_NAME

    model = "anthropic::anthropic/claude-opus-5-5"
    signature = "provider-only-signature-fixture"
    chart = {"title": "Orchard survey", "rows": [{"label": "Oak", "value": 4}]}
    requests = []
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda _: None)
    # Stub the litellm module itself: importing the real package can
    # fail in this environment (proxy env breaks its module-level
    # client), and the point is only that acompletion is never called.
    from types import SimpleNamespace
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(acompletion=AsyncMock(
        side_effect=AssertionError("LiteLLM fallback must not run for a native Claude turn"),
    )))

    def block_event(index, event, **kwargs):
        return {"type": f"content_block_{event}", "index": index, **kwargs}

    def closed_round(blocks, reason):
        return [
            {"type": "message_start", "message": {"usage": {"input_tokens": 70}}},
            *blocks,
            {"type": "message_delta", "delta": {"stop_reason": reason}, "usage": {"output_tokens": 15}},
            {"type": "message_stop"},
        ]

    def reply(text):
        return closed_round([
            block_event(0, "start", content_block={"type": "text", "text": ""}),
            block_event(0, "delta", delta={"type": "text_delta", "text": text}),
            block_event(0, "stop"),
        ], "end_turn")

    def respond(request):
        assert request.method == "POST"
        payload = json.loads(request.content)
        requests.append(payload)
        if len(requests) == 1:
            assert [tool["name"] for tool in payload["tools"]] == [CHART_TOOL_NAME]
            raw_input = json.dumps(chart)
            frames = closed_round([
                block_event(0, "start", content_block={"type": "thinking", "thinking": "", "signature": ""}),
                block_event(0, "delta", delta={"type": "thinking_delta", "thinking": "Public summary."}),
                block_event(0, "delta", delta={"type": "signature_delta", "signature": signature}),
                block_event(0, "stop"),
                block_event(1, "start", content_block={
                    "type": "tool_use", "id": "fixture-1", "name": CHART_TOOL_NAME, "input": {},
                }),
                block_event(1, "delta", delta={"type": "input_json_delta", "partial_json": raw_input[:15]}),
                block_event(1, "delta", delta={"type": "input_json_delta", "partial_json": raw_input[15:]}),
                block_event(1, "stop"),
            ], "tool_use")
        elif len(requests) == 2:
            assert payload["messages"][-2] == {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "Public summary.", "signature": signature},
                {"type": "tool_use", "id": "fixture-1", "name": CHART_TOOL_NAME, "input": chart},
            ]}
            frames = reply("Survey complete.")
        else:
            # Turn 2: plain-text history only — the signed blocks never leave
            # the server — and the native path resumes with thinking intact.
            assert payload["thinking"] == {"type": "adaptive", "display": "summarized"}
            assert "tools" not in payload
            assert payload["messages"] == [
                {"role": "user", "content": "Create a bar chart for the orchard survey."},
                {"role": "assistant", "content": "Survey complete."},
                {"role": "user", "content": "What was the biggest category?"},
            ]
            frames = reply("Oak was the biggest category.")
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text="".join(
            f"event: {frame['type']}\ndata: {json.dumps(frame)}\n\n" for frame in frames
        ))

    client_type = httpx.AsyncClient
    monkeypatch.setattr("backend.providers.anthropic.httpx.AsyncClient", lambda **options: client_type(
        transport=httpx.MockTransport(respond), **options,
    ))
    first = await auth_client.post("/api/chat/stream", json={
        "model": model,
        "messages": [{"role": "user", "content": "Create a bar chart for the orchard survey."}],
    })
    assert first.status_code == 200
    assert "Survey complete." in first.text
    assert signature not in first.text
    chat_id = next(data for event, data in _sse_frames(first.text) if event == "chat_id")
    second = await auth_client.post("/api/chat/stream", json={
        "model": model, "chat_id": chat_id,
        "messages": [
            {"role": "user", "content": "Create a bar chart for the orchard survey."},
            {"role": "assistant", "content": "Survey complete."},
            {"role": "user", "content": "What was the biggest category?"},
        ],
    })
    assert second.status_code == 200
    assert "Oak was the biggest category." in second.text
    assert signature not in second.text
    assert len(requests) == 3
    history = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    assert signature not in json.dumps(history)


@pytest.mark.asyncio
async def test_chat_stream_suggestion_event_for_code_and_artifact(auth_client, monkeypatch):
    """SG-0469/SG-0470: the chat route emits a route-level `suggestion` SSE
    event when the capability decision selects the Code path or the
    artifact workspace — and none for a plain Q&A. The reply itself is
    the fixture stream in all three cases."""
    from backend import llm
    from backend.response_events import ResponseEventBuilder

    async def stream_fixture(**request):
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    cases = [
        ("Write a Python function to sort a list", "code"),
        ("Write a project status report", "artifact"),
        ("What is the capital of France?", None),
    ]
    for message, expected_kind in cases:
        response = await auth_client.post("/api/chat/stream", json={
            "model": "ollama::test-model",
            "messages": [{"role": "user", "content": message}],
        })
        assert response.status_code == 200, response.text
        suggestions = [
            json.loads(data) for event, data in _sse_frames(response.text) if event == "suggestion"
        ]
        if expected_kind is None:
            assert suggestions == [], f"unexpected suggestion for {message!r}: {suggestions}"
        else:
            assert suggestions == [{"kind": expected_kind}], f"suggestion for {message!r}"
        assert "Saved fixture reply" in response.text


async def test_design_preview_sandbox_survives_security_middleware(auth_client, monkeypatch, tmp_path):
    project = tmp_path / "designs" / "fixture-project"
    project.mkdir(parents=True)
    html = '<link rel="stylesheet" href="preview.css"><h1>Fixture design</h1>'
    (project / "index.html").write_text(html, encoding="utf-8")
    (project / "preview.css").write_text("h1{color:navy}", encoding="utf-8")
    (project / "notes.txt").write_text("Auxiliary fixture data", encoding="utf-8")
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root", lambda: tmp_path)

    preview = await auth_client.get("/api/designs/fixture-project/index.html")
    assert preview.status_code == 200
    assert preview.text == html
    policy = preview.headers["Content-Security-Policy"]
    assert "sandbox allow-scripts" in policy
    assert "allow-same-origin" not in policy
    assert "frame-ancestors 'self'" in policy
    assert preview.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert preview.headers["X-Content-Type-Options"] == "nosniff"
    assert preview.headers["Cache-Control"] == "no-store"
    embedded = await auth_client.get("/api/designs/fixture-project/index.html?preview=1")
    assert embedded.status_code == 200 and 'href="data:text/css;base64,' in embedded.text
    assert embedded.headers["Content-Security-Policy"] == policy
    assert embedded.headers["Cache-Control"] == "no-store"
    probe = await auth_client.head("/api/designs/fixture-project/index.html")
    assert probe.status_code == 200 and probe.content == b""
    assert probe.headers["Content-Length"] == preview.headers["Content-Length"]
    assert probe.headers["Content-Security-Policy"] == policy
    assert (await auth_client.head("/api/designs/fixture-project/missing.html")).status_code == 404
    denied = await auth_client.get("/api/designs/fixture-project/notes.txt")
    assert denied.status_code == 404
    assert denied.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in denied.headers["Content-Security-Policy"]
    auth_client.cookies.clear()
    assert (await auth_client.get("/api/designs/fixture-project/index.html")).status_code == 401
    assert (await auth_client.get("/api/designs/fixture-project/index.html?preview=1")).status_code == 401
    assert (await auth_client.head("/api/designs/fixture-project/index.html")).status_code == 401


async def test_code_agent_stream_keeps_approval_identifier(auth_client, monkeypatch):
    import secrets
    from contextlib import suppress

    from backend.auth import _hash_password
    from backend.code_agent import AgentStep, create_approval_gate
    from backend.models import User

    secret = "Fixture-Reader-123"
    async with AsyncSessionLocal() as db:
        salt = secrets.token_hex(16)
        db.add(User(username="other_approval_account", password_salt=salt, password_hash=_hash_password(secret, salt)))
        await db.commit()
    ready = asyncio.Event()
    approval_url = "/api/agent/approve/appr-fixture"

    async def fake_code_agent(*_args, **_kwargs):
        gate = create_approval_gate("appr-fixture")
        ready.set()
        yield AgentStep(kind="approval_needed", content="Review the fixture read",
                        tool_name="read_file", approval_id="appr-fixture")
        await asyncio.wait_for(gate["event"].wait(), timeout=10)
        assert gate["decision"] is False
        yield AgentStep(kind="done", content="Fixture review completed")

    monkeypatch.setattr("backend.api_routes.code_agent_routes.run_code_agent", fake_code_agent)
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as other:
        login = await other.post("/api/auth/login", json={"username": "other_approval_account", "password": secret})
        assert login.status_code == 200
        other.headers["X-CSRF-Token"] = other.cookies["sangam_csrf"]
        run = asyncio.create_task(auth_client.post("/api/code-agent/run", json={
            "task": "Review a sample static prototype", "model": "mock::preview-fixture",
        }))
        try:
            await asyncio.wait_for(ready.wait(), timeout=10)
            assert (await other.post(approval_url, json={"approved": True})).status_code == 404
            assert (await auth_client.post(approval_url, json={"approved": False})).status_code == 200
            assert (await auth_client.post(approval_url, json={"approved": True})).status_code == 404
            response = await run
        finally:
            if not run.done():
                run.cancel()
                with suppress(asyncio.CancelledError):
                    await run
    assert response.status_code == 200
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    # SG-0139: the stream opens with the recipient disclosure; the approval
    # event follows it unchanged (same approval_id, same tool).
    assert events[0] == {
        "kind": "recipient", "model": "mock::preview-fixture",
        "provider": "mock", "content": "",
    }
    assert events[1] == {
        "kind": "approval_needed", "content": "Review the fixture read",
        "tool": "read_file", "approval_id": "appr-fixture",
    }
    assert [event["kind"] for event in events] == ["recipient", "approval_needed", "done", "end"]


# ---------------------------------------------------------------------------
# Unit: gate decision + interpretation derivation
# ---------------------------------------------------------------------------


def test_should_clarify_ambiguous_short():
    g = ResponseGuidance(mode=QueryMode.CONVERSATIONAL, intent=IntentSignal(is_ambiguous=True))
    assert should_clarify("explain it", g) is True


def test_should_clarify_rejects_clear():
    g = ResponseGuidance(mode=QueryMode.FACTUAL, intent=IntentSignal(is_ambiguous=False))
    assert should_clarify("What is the capital of France?", g) is False


def test_should_clarify_rejects_long():
    g = ResponseGuidance(mode=QueryMode.CONVERSATIONAL, intent=IntentSignal(is_ambiguous=True))
    long_msg = "it could be maybe possibly depends " * 5
    assert should_clarify(long_msg, g) is False


def test_should_clarify_disabled_by_config():
    from backend.response_intelligence.config import config as ri_conf
    g = ResponseGuidance(mode=QueryMode.CONVERSATIONAL, intent=IntentSignal(is_ambiguous=True))
    original = ri_conf.CLARIFICATION_ENABLED
    try:
        ri_conf.CLARIFICATION_ENABLED = False
        assert should_clarify("explain it", g) is False
    finally:
        ri_conf.CLARIFICATION_ENABLED = original


def test_derive_interpretations_pronoun():
    g = ResponseGuidance(mode=QueryMode.CONVERSATIONAL, intent=IntentSignal(is_ambiguous=True))
    opts = derive_interpretations("explain it", g)
    assert 2 <= len(opts) <= 3
    assert any("depth" in o.lower() for o in opts)


def test_derive_interpretations_coding():
    g = ResponseGuidance(mode=QueryMode.CODING, intent=IntentSignal(is_ambiguous=True))
    opts = derive_interpretations("the parser", g)
    assert any("code" in o.lower() for o in opts)


# ---------------------------------------------------------------------------
# Integration: streaming endpoint interception
# ---------------------------------------------------------------------------


async def test_stream_returns_clarification_for_ambiguous(auth_client):
    """Ambiguous short request -> clarification_request event, no [DONE]-less error."""
    resp = await auth_client.post(
        "/api/chat/stream",
        json={
            "model": "ollama::test-model",
            "messages": [{"role": "user", "content": "explain it"}],
        },
    )
    assert resp.status_code == 200
    body = resp.text
    frames = _sse_frames(body)

    # chat_id frame first
    chat_frames = [f for f in frames if f[0] == "chat_id"]
    assert chat_frames, f"no chat_id frame in: {body[:500]}"

    # exactly one canonical clarification_request event
    clar = [f for f in frames if f[0] == "response_event" and '"clarification_request"' in f[1]]
    assert len(clar) == 1, f"expected 1 clarification event, got {len(clar)}: {body[:800]}"
    payload = json.loads(clar[0][1])
    assert payload["type"] == "clarification_request"
    assert len(payload["metadata"]["options"]) >= 2

    # message_end follows (terminal), then [DONE]
    ends = [f for f in frames if f[0] == "response_event" and '"message_end"' in f[1]]
    assert len(ends) == 1
    assert any(f[1] == "[DONE]" for f in frames)


async def test_stream_persists_user_turn_on_clarification(auth_client):
    """The user turn must be stored so the chosen interpretation has context."""
    resp = await auth_client.post(
        "/api/chat/stream",
        json={
            "model": "ollama::test-model",
            "messages": [{"role": "user", "content": "explain it"}],
        },
    )
    frames = _sse_frames(resp.text)
    chat_id = next(f[1] for f in frames if f[0] == "chat_id")

    from backend.models import Message
    from sqlalchemy import select
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(select(Message).where(Message.chat_id == chat_id))
        ).scalars().all()
    assert len(rows) == 1
    assert rows[0].role == "user"
    assert rows[0].content == "explain it"


async def test_no_clarification_for_regenerate(auth_client):
    """regenerate=true must not duplicate-persist or misbehave in the gate."""
    resp = await auth_client.post(
        "/api/chat/stream",
        json={
            "model": "ollama::test-model",
            "messages": [{"role": "user", "content": "explain it"}],
            "regenerate": True,
        },
    )
    assert resp.status_code == 200
    assert '"clarification_request"' in resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("follow_up", [False, True])
async def test_failed_turn_details_survive_reload_without_saving_the_prompt(auth_client, monkeypatch, follow_up):
    import secrets

    from backend import llm
    from backend.auth import _hash_password
    from backend.models import Chat, Message, User
    from backend.response_events import NormalizedError, ResponseEventBuilder, UsageInfo

    failed = True

    async def stream_fixture(**request):
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        if failed:
            yield builder.usage(UsageInfo(input_tokens=11, output_tokens=0))
            yield builder.error(NormalizedError(category="rate_limit", message="Provider account detail"))
            return
        for event in builder.text_delta("Recovered reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    chat_id = "000000000012" if follow_up else None
    salt = secrets.token_hex(16)
    async with AsyncSessionLocal() as db:
        db.add(User(username="other_turn_reader", password_salt=salt,
                    password_hash=_hash_password("ReaderPassword123", salt)))
        if chat_id:
            db.add(Chat(id=chat_id, title="Existing conversation"))
            await db.flush()
            db.add(Message(chat_id=chat_id, role="user", content="Earlier saved prompt"))
        await db.commit()

    path = "/api/chat/last-failed-turn"
    query = {"chat_id": chat_id} if chat_id else {}
    prompt = "Describe the implementation risks in this private follow-up example."
    body = {"chat_id": chat_id, "model": "ollama::test-model", "messages": [{"role": "user", "content": prompt}]}
    earlier = (await auth_client.get(f"/api/chats/{chat_id}")).json() if chat_id else None
    first = await auth_client.post("/api/chat/stream", json=body)
    assert first.status_code == 200, first.text
    failure = next(json.loads(data) for name, data in _sse_frames(first.text) if name == "failed_turn")
    assert failure["category"] == "rate_limit"
    assert failure["model"] == body["model"]
    assert failure["generation"]["usage"]["input_tokens"] == 11
    record = await auth_client.get(path, params=query)
    assert record.headers["cache-control"] == "no-store"
    assert record.json() == {"attempt": failure}
    assert "Provider account detail" not in record.text and prompt not in record.text
    if chat_id:
        history = (await auth_client.get(f"/api/chats/{chat_id}")).json()
        assert history["history_revision"] == earlier["history_revision"]
        assert history["messages"] == earlier["messages"]
    else:
        assert (await auth_client.get("/api/chats")).json() == []

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as reader:
        assert (await reader.get(path, params=query)).status_code == 401
        assert (await reader.post("/api/auth/login", json={
            "username": "other_turn_reader", "password": "ReaderPassword123",
        })).status_code == 200
        assert (await reader.get(path, params=query)).json() == {"attempt": None}
    if chat_id:
        assert (await auth_client.get(path)).json() == {"attempt": None}
        assert (await auth_client.get(path, params={"chat_id": "000000000099"})).status_code == 404

    repeated = await auth_client.post("/api/chat/stream", json={**body, "retry_attempt_id": failure["id"]})
    latest = next(json.loads(data) for name, data in _sse_frames(repeated.text) if name == "failed_turn")
    assert latest["id"] != failure["id"]
    failed = False
    stale_retry = await auth_client.post("/api/chat/stream", json={**body, "retry_attempt_id": failure["id"]})
    assert (None, "[DONE]") in _sse_frames(stale_retry.text)
    assert (await auth_client.get(path, params=query)).json() == {"attempt": latest}
    recovered = await auth_client.post("/api/chat/stream", json={**body, "retry_attempt_id": latest["id"]})
    assert (None, "[DONE]") in _sse_frames(recovered.text)
    assert (await auth_client.get(path, params=query)).json() == {"attempt": None}


@pytest.mark.asyncio
async def test_generated_media_is_shared_by_branches_and_read_through_its_message(auth_client, monkeypatch):
    import base64
    import io
    import wave

    from backend import llm
    from backend.models import ChatGeneratedMedia
    from backend.response_events import ResponseEventBuilder
    from sqlalchemy import select

    png = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO"
           "+aK1sAAAAASUVORK5CYII=")
    audio = io.BytesIO()
    with wave.open(audio, "wb") as writer:
        writer.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        writer.writeframes(b"\0" * 160)
    encoded_audio = base64.b64encode(audio.getvalue()).decode("ascii")
    mode = "media"

    async def stream_fixture(**request):
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        if mode == "text":
            for event in builder.text_delta("Replacement text."):
                yield event
            yield builder.text_end()
        else:
            yield builder.media_start("image", {"filename": "external.png"})
            yield builder.media_end("https://external.invalid/opaque-image.png")
            if mode == "media":
                yield builder.media_start("image", {"filename": "Generated pixel.png"})
                yield builder.media_delta("data:image/png;base64," + png[:32])
                yield builder.media_delta(png[32:])
                yield builder.media_end()
                yield builder.media_start("audio", {"filename": "Generated clip.wav"})
                yield builder.media_end("data:audio/wav;base64," + encoded_audio)
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    body = {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "Generate the supported attachment in this isolated test."}],
    }
    first = await auth_client.post("/api/chat/stream", json=body)
    events = _sse_frames(first.text)
    chat_id = next(data for name, data in events if name == "chat_id")
    media_event = next(json.loads(data) for name, data in events if name == "saved_media")
    assert media_event["summary"] == "Generated media."
    assert "external.invalid" not in first.text and png not in first.text
    path = f"/api/chats/{chat_id}"
    messages = (await auth_client.get(path)).json()["messages"]
    reply = messages[-1]
    assert reply["content"] == "Generated media."
    assert reply["media"] == media_event["media"]
    assert [item["filename"] for item in reply["media"]] == ["Generated pixel.png", "Generated clip.wav"]
    urls = [f"{path}/messages/{reply['id']}/attachments/{item['id']}" for item in reply["media"]]
    for url, mime, content in zip(urls, ["image/png", "audio/wav"], [base64.b64decode(png), audio.getvalue()], strict=False):
        stored = await auth_client.get(url)
        assert stored.headers["content-type"] == mime
        assert stored.headers["cache-control"] == "no-store"
        assert stored.content == content
    first_id = reply["media"][0]["id"]
    assert (await auth_client.get(f"/api/media/{first_id}")).status_code == 404
    assert (await auth_client.get(f"{path}/messages/{messages[0]['id']}/attachments/{first_id}")).status_code == 404

    branched = await auth_client.post(f"{path}/branches", json={"message_id": reply["id"], "model": body["model"]})
    assert branched.status_code == 201, branched.text
    branch_path = f"/api/chats/{branched.json()['id']}"
    branch_reply = (await auth_client.get(branch_path)).json()["messages"][-1]
    branch_media = f"{branch_path}/messages/{branch_reply['id']}/attachments/{first_id}"
    assert branch_reply["media"] == reply["media"]
    assert (await auth_client.get(branch_media)).content == base64.b64decode(png)

    mode = "text"
    replaced = await auth_client.post("/api/chat/stream", json={
        **body, "chat_id": chat_id, "regenerate": True, "replace_response_id": reply["id"],
    })
    assert (None, "[DONE]") in _sse_frames(replaced.text)
    assert (await auth_client.get(urls[0])).status_code == 404
    assert (await auth_client.get(branch_media)).status_code == 200
    assert (await auth_client.delete(branch_path)).status_code == 204
    async with AsyncSessionLocal() as db:
        assert not (await db.scalars(select(ChatGeneratedMedia.id))).all()

    mode = "invalid"
    invalid = await auth_client.post("/api/chat/stream", json=body)
    assert any(name == "failed_turn" for name, _ in _sse_frames(invalid.text))
    assert (await auth_client.get("/api/chats")).json()[0]["id"] == chat_id


@pytest.mark.asyncio
async def test_replacement_requires_complete_stream_and_current_reply(auth_client, monkeypatch):
    import secrets

    from backend import llm
    from backend.auth import _hash_password
    from backend.models import Chat, Message, User
    from backend.response_events import NormalizedError, ResponseEventBuilder, UsageInfo

    chat_id = "000000000001"
    response_id = "000000000002"
    async with AsyncSessionLocal() as db:
        db.add(Chat(id=chat_id, title="Replacement fixture"))
        await db.flush()
        db.add_all([
            Message(chat_id=chat_id, role="user", content="explain it"),
            Message(chat_id=chat_id, id=response_id, role="assistant", content="Original reply",
                    artifacts_json=json.dumps([{"type": "doc", "content": "Saved source", "title": "Original artifact"}])),
        ])
        await db.commit()

    branch = await auth_client.post(f"/api/chats/{chat_id}/branches", json={
        "message_id": response_id, "model": "ollama::test-model",
    })
    assert branch.status_code == 201, branch.text
    branched_path = f"/api/chats/{branch.json()['id']}"
    link = await auth_client.post(f"/api/chats/{chat_id}/messages/{response_id}/artifacts/0")
    assert link.status_code == 200, link.text
    original_artifact = link.json()
    branch_messages = (await auth_client.get(branched_path)).json()["messages"]
    assert branch_messages[-1]["artifacts"][0]["saved_artifact"] == original_artifact
    branch_document = f"{branched_path}/messages/{branch_messages[-1]['id']}/document"
    original_document = (await auth_client.post(branch_document)).json()
    assert original_document["id"].startswith("art-")
    started = 0
    concurrent = False
    provider_failure = False
    both_streaming = asyncio.Event()

    async def stream_fixture(**request):
        nonlocal started
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        if provider_failure:
            yield builder.usage(UsageInfo(input_tokens=8, output_tokens=0))
            yield builder.error(NormalizedError(category="rate_limit", message="A private fixture account detail"))
            return
        if concurrent:
            started += 1
            if started == 2:
                both_streaming.set()
            # SB-04 merge seam: per-chat turn claim refuses the
            # concurrent duplicate before provider spend, so only
            # one stream starts; do not wait for a second.
            with suppress(TimeoutError):
                await asyncio.wait_for(both_streaming.wait(), timeout=2)
        for event in builder.text_delta("Replacement reply"):
            yield event
        if concurrent:
            yield builder.text_end()
            yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    body = {
        "chat_id": chat_id,
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "explain it"}],
        "regenerate": True,
        "replace_response_id": response_id,
    }

    incomplete = await auth_client.post("/api/chat/stream", json=body)
    assert (None, "[DONE]") not in _sse_frames(incomplete.text)
    assert any(event == "error" for event, _ in _sse_frames(incomplete.text))
    before_retry = await auth_client.get(f"/api/chats/{chat_id}")
    assert before_retry.json()["messages"][-1]["content"] == "Original reply"
    assert before_retry.json()["messages"][-1]["artifacts"][0]["saved_artifact"] == original_artifact

    failure_path = f"/api/chats/{chat_id}/messages/{response_id}/last-failure"
    interrupted = (await auth_client.get(failure_path)).json()["attempt"]
    assert interrupted["category"] == "stream_error"
    assert interrupted["model"] == body["model"] and interrupted["generation"]["duration_ms"] >= 0

    provider_failure = True
    limited = await auth_client.post("/api/chat/stream", json=body)
    assert any(event == "error" for event, _ in _sse_frames(limited.text))
    current = await auth_client.get(failure_path)
    assert current.status_code == 200
    assert current.headers["cache-control"] == "no-store"
    assert "A private fixture account detail" not in current.text
    observed = current.json()["attempt"]
    assert observed["category"] == "rate_limit"
    assert observed["generation"]["usage"]["input_tokens"] == 8
    salt = secrets.token_hex(16)
    async with AsyncSessionLocal() as db:
        db.add(User(username="other_reply_reader", password_salt=salt,
                    password_hash=_hash_password("ReaderPassword123", salt)))
        await db.commit()
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as reader:
        assert (await reader.get(failure_path)).status_code == 401
        assert (await reader.post("/api/auth/login", json={
            "username": "other_reply_reader", "password": "ReaderPassword123",
        })).status_code == 200
        assert (await reader.get(failure_path)).json() == {"attempt": None}

    provider_failure = False
    concurrent = True
    attempts = await asyncio.gather(*[
        auth_client.post("/api/chat/stream", json=body) for _ in range(2)
    ])
    # SB-04: duplicate refused by the turn claim (409) before spend.
    assert started == 1
    assert sum((None, "[DONE]") in _sse_frames(reply.text) for reply in attempts) == 1
    assert sum(reply.status_code == 409 for reply in attempts) == 1
    saved = await auth_client.get(f"/api/chats/{chat_id}")
    messages = saved.json()["messages"]
    assert [(message["role"], message["content"]) for message in messages] == [
        ("user", "explain it"), ("assistant", "Replacement reply"),
    ]
    assert messages[-1]["id"] != response_id
    assert messages[-1]["artifacts"] == []
    assert (await auth_client.get(failure_path)).status_code == 404
    current_failure_path = f"/api/chats/{chat_id}/messages/{messages[-1]['id']}/last-failure"
    assert (await auth_client.get(current_failure_path)).json() == {"attempt": None}
    original = (await auth_client.get(f"/api/artifacts/{original_artifact['id']}")).json()
    assert original["content"] == "Saved source"
    branch_messages = (await auth_client.get(branched_path)).json()["messages"]
    assert branch_messages[-1]["artifacts"][0]["saved_artifact"] == original_artifact
    replacement_document = (await auth_client.post(f"/api/chats/{chat_id}/messages/{messages[-1]['id']}/document")).json()
    assert replacement_document["id"] != original_document["id"]
    assert (await auth_client.post(branch_document)).json() == original_document
    revision = saved.json()["history_revision"]
    assert revision != before_retry.json()["history_revision"]

    started = 0
    both_streaming.clear()
    follow_up = {
        "chat_id": chat_id,
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "Describe the history of the example conversation in detail."}],
        "expected_history_revision": revision,
    }
    attempts = await asyncio.gather(*[
        auth_client.post("/api/chat/stream", json=follow_up) for _ in range(2)
    ])
    # SB-04: claim refusal (409) now precedes the history conflict.
    assert started == 1
    assert sum((None, "[DONE]") in _sse_frames(reply.text) for reply in attempts) == 1
    assert sum(reply.status_code == 409 for reply in attempts) == 1
    stale = await auth_client.post("/api/chat/stream", json=follow_up)
    assert stale.status_code == 409
    stale_append = await auth_client.post(f"/api/chats/{chat_id}/messages", json={
        "messages": follow_up["messages"],
        "expected_history_revision": revision,
    })
    assert stale_append.status_code == 409
    after_follow_up = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    assert [message["role"] for message in after_follow_up["messages"]] == [
        "user", "assistant", "user", "assistant",
    ]
    assert after_follow_up["history_revision"] != revision


@pytest.mark.asyncio
async def test_saved_chat_images_follow_only_their_original_provider(auth_client, monkeypatch, tmp_path):
    from backend import llm
    from backend.api_routes import chat_stream_routes, media_routes
    from backend.models import Chat, Message
    from backend.response_events import ResponseEventBuilder

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    upload = media_routes.save_media_file(b"\x89PNG\r\n\x1a\n", "photo.png", "image/png")
    chat_id = "000000000021"
    message_id = "000000000022"
    prompt = "Describe the color and position of the example shapes."
    async with AsyncSessionLocal() as db:
        db.add(Chat(id=chat_id, title=prompt, model="ollama::fixture"))
        await db.flush()
        db.add(Message(
            id=message_id, chat_id=chat_id, role="user", content=prompt,
            media_json=media_routes.resolve_media_json([upload.id], require_images=True),
        ))
        await db.commit()

    async def local_details(model):
        assert model == "ollama::fixture"
        return {"capabilities": ["vision"]}

    requests = []

    async def stream_fixture(**request):
        requests.append(request["messages"])
        builder = ResponseEventBuilder("fixture", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Example response."):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(chat_stream_routes, "read_ollama_chat_details", local_details)
    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    original = {"role": "user", "content": prompt, "saved_image_message_id": message_id}
    body = {"chat_id": chat_id, "model": "gemini::gemini/gemini-2.5-flash"}
    changed_provider = await auth_client.post("/api/chat/stream", json={
        **body, "messages": [original], "media_ids": [upload.id],
        "require_image_input": True, "regenerate": True,
    })
    assert changed_provider.status_code == 422
    assert "different provider" in changed_provider.json()["detail"]
    assert requests == []

    follow_up = {"role": "user", "content": "Continue describing the placement of the example shapes in detail."}
    for model, expected_image in (("ollama::fixture", True), (body["model"], False)):
        response = await auth_client.post("/api/chat/stream", json={
            **body, "model": model, "messages": [original, follow_up],
        })
        assert (None, "[DONE]") in _sse_frames(response.text), response.text
        original_message = next(message for message in requests[-1] if message["content"] == prompt)
        assert ("content_parts" in original_message) is expected_image

    cloud_prompt = "Describe the attached shapes and their relative sizes in detail."
    new_image_send = await auth_client.post("/api/chat/stream", json={
        **body, "messages": [original, {"role": "user", "content": cloud_prompt}], "media_ids": [upload.id],
        "require_image_input": True,
    })
    assert (None, "[DONE]") in _sse_frames(new_image_send.text), new_image_send.text
    assert requests[-1][-1]["content_parts"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    saved = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    cloud_message = next(message for message in saved["messages"] if message["content"] == cloud_prompt)
    assert cloud_message["media"][0]["vision_provider"] == "gemini"


async def test_deepseek_flash_sends_uploaded_images_and_keeps_replay_scoped(auth_client, monkeypatch, tmp_path, real_pil):
    from io import BytesIO

    import httpx
    from backend import providers
    from openai import AsyncOpenAI

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(providers, "resolve_api_key", AsyncMock(return_value="fixture-key"))
    monkeypatch.setattr(providers, "_catalog_models", {})
    sent = []

    def respond(request):
        assert str(request.url) == "https://api.deepseek.com/v1/chat/completions"
        sent.append(json.loads(request.content))
        final = {"choices": [{"index": 0, "delta": {"content": "Image fixture reply."}, "finish_reason": "stop"}]}
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                              text=f"data: {json.dumps(final)}\n\ndata: [DONE]\n\n")

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr("backend.providers.openai_compatible.AsyncOpenAI", lambda **options: AsyncOpenAI(
        http_client=httpx.AsyncClient(transport=transport), **options,
    ))

    async def upload(width):
        image = BytesIO()
        real_pil.new("RGB", (width, 1)).save(image, format="PNG")
        uploaded = await auth_client.post("/api/media/upload", files={"file": ("fixture.png", image.getvalue(), "image/png")})
        assert uploaded.status_code in (200, 201), uploaded.text
        return uploaded.json()["id"]

    flash, pro = "deepseek::deepseek/deepseek-flash", "deepseek::deepseek/deepseek-v4-pro"
    image_id = await upload(2)
    prompt = "Describe the uploaded fixture image and the shapes you can see."
    body = {"model": flash, "messages": [{"role": "user", "content": prompt}],
            "media_ids": [image_id], "require_image_input": True, "disable_saved_memory": True}
    rejected = await auth_client.post("/api/chat/stream", json={**body, "model": pro})
    assert rejected.status_code == 422 and "cannot receive" in rejected.json()["detail"]
    oversized = await auth_client.post("/api/chat/stream", json={**body, "media_ids": [await upload(8193)]})
    assert oversized.status_code == 422 and "8,192" in oversized.json()["detail"]
    assert sent == []

    first = await auth_client.post("/api/chat/stream", json=body)
    assert (None, "[DONE]") in _sse_frames(first.text), first.text
    first_content = sent[0]["messages"][-1]["content"]
    assert first_content[0] == {"type": "text", "text": prompt}
    assert first_content[1]["image_url"]["url"].startswith("data:image/png;base64,")
    chats = (await auth_client.get("/api/chats")).json()
    assert len(chats) == 1
    chat_id = chats[0]["id"]
    saved = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    saved_prompt = saved["messages"][0]
    assert saved_prompt["media"][0]["vision_provider"] == "deepseek"

    history = [
        {"role": "user", "content": prompt, "saved_image_message_id": saved_prompt["id"]},
        {"role": "user", "content": "Explain the colors in the image and why they matter."},
    ]
    for model in (flash, pro):
        follow_up = await auth_client.post("/api/chat/stream", json={
            "chat_id": chat_id, "model": model, "messages": history,
        })
        assert (None, "[DONE]") in _sse_frames(follow_up.text), follow_up.text
        original = sent[-1]["messages"][-2]["content"]
        assert original == (first_content if model == flash else prompt)


@pytest.mark.asyncio
async def test_parallel_comparison_uses_distinct_sessions_and_isolates_failures(auth_client, monkeypatch):
    from backend import llm

    entered = asyncio.Event()
    calls = {}

    async def provider(model_id, messages, db, *, max_tokens, user_id=None, **_kwargs):
        assert messages == [{"role": "user", "content": "Compare the same prompt."}]
        assert max_tokens == 500
        calls[model_id] = db
        if len(calls) == 2:
            entered.set()
        await asyncio.wait_for(entered.wait(), timeout=3)
        if model_id.endswith("second"):
            raise RuntimeError("Provider fixture failed")
        yield "First model reply"

    monkeypatch.setattr(llm, "stream_completion", provider)
    first, second = "mock::first", "mock::second"
    duplicate = await auth_client.post("/api/compare/stream", json={"prompt": "Hello", "models": [first, first]})
    assert duplicate.status_code == 422
    response = await auth_client.post("/api/compare/stream", json={
        "prompt": "Compare the same prompt.", "models": [first, second],
    })
    events = [json.loads(data) for _, data in _sse_frames(response.text)]
    assert calls[first] is not calls[second]
    assert {"type": "model_chunk", "model": first, "text": "First model reply"} in events
    assert any(event["type"] == "model_done" and event["model"] == first for event in events)
    assert any(event["type"] == "model_error" and event["model"] == second for event in events)
    # P35-AUTO exactly-once: compare_done carries the run record id
    # and whether this response was a deduplicated replay.
    assert events[-1]["type"] == "compare_done"
    assert events[-1]["deduplicated"] is False
    assert events[-1]["record_id"].startswith("run-")


@pytest.mark.asyncio
@pytest.mark.parametrize(("available", "expected"), [(None, False), ("0.9.9", False), ("1.10.0", True)])
async def test_deployment_release_notice(auth_client, monkeypatch, available, expected):
    from backend.config import APP_VERSION, settings

    monkeypatch.setattr(settings, "DEPLOYMENT_UPDATE_VERSION", available)
    response = await auth_client.get("/api/version")
    assert response.status_code == 200
    assert response.json() == {"version": APP_VERSION, "latest_version": available, "update_available": expected}


@pytest.mark.asyncio
async def test_project_upload_stores_original_and_links_searchable_text(auth_client, monkeypatch, tmp_path):
    from backend.api_routes import files_routes

    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(files_routes.settings, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(files_routes, "index_document", lambda *_args, **_kw: None)
    file_bytes = b"Project upload reference"
    payload = {"file": ("original.txt", file_bytes, "text/plain")}

    missing = await auth_client.post("/api/files", params={"project_id": "missing"}, files=payload)
    assert missing.status_code == 404
    assert not upload_dir.exists()

    project = (await auth_client.post("/api/projects", json={"name": "Imported files"})).json()
    uploaded = await auth_client.post("/api/files", params={"project_id": project["id"]}, files=payload)
    assert uploaded.status_code == 200, uploaded.text
    assert [file.read_bytes() for file in upload_dir.iterdir()] == [file_bytes]
    matches = await auth_client.get(f"/api/projects/{project['id']}/search", params={"q": "upload reference"})
    assert matches.json()["files"] == [{"id": uploaded.json()["file_id"], "filename": "original.txt",
                                        "snippet": "Project upload reference"}]


@pytest.mark.asyncio
async def test_project_memory_and_conversation_summaries_stay_scoped(auth_client, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from backend import llm
    from backend.api_routes import chat_stream_routes
    from backend.models import Chat, User
    from backend.response_events import ResponseEventBuilder

    model = "ollama::test-model"
    body = {"name": "First project", "memory": "Private editorial glossary", "use_conversation_memory": True}
    project = (await auth_client.post("/api/projects", json=body)).json()
    other = (await auth_client.post("/api/projects", json={"name": "Second project", "memory": "Separate terms"})).json()
    own_chat = (await auth_client.post("/api/chats", json={"model": model, "project_id": project["id"]})).json()
    loose = (await auth_client.post("/api/chats", json={"model": model})).json()
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as db:
        other_account = User(username="retained_chat_owner", password_hash="unused", password_salt="unused")
        db.add(other_account)
        await db.flush()
        private = Chat(model=model, owner_id=other_account.id, summary="Private retained conversation")
        db.add(private)
        await db.flush()
        private_chat_id = private.id
        active = await db.get(Chat, own_chat["id"])
        active.summary = "Current conversation summary"
        db.add_all([
            Chat(model=model, project_id=project["id"], summary="Recent decision " + "é" * 500, updated_at=now),
            Chat(model=model, project_id=project["id"], summary="Excluded private project detail",
                 use_saved_memory=False, updated_at=now + timedelta(minutes=1)),
            Chat(model=model, project_id=project["id"], summary="Earlier project context",
                 updated_at=now - timedelta(minutes=1)),
            Chat(model=model, project_id=project["id"], summary="Old hidden decision",
                 updated_at=now - timedelta(minutes=2)),
            Chat(model=model, project_id=project["id"], archived_at=now, summary="Archived project detail"),
            Chat(model=model, project_id=other["id"], summary="Other project detail"),
            Chat(model=model, summary="General chat detail"),
        ])
        await db.commit()
    calls, recalled, extracted, llm_extracted = [], [], [], []

    async def stream_fixture(**request):
        calls.append(request["messages"][-1]["content"])
        builder = ResponseEventBuilder("ollama", model, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Fixture answer"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    async def track_recall(_query, **kwargs):
        recalled.append(kwargs)
        return [], {}

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    monkeypatch.setattr(chat_stream_routes, "recall_with_status", track_recall)
    monkeypatch.setattr(chat_stream_routes, "extract_from_turn_background",
                        lambda *_args, **kwargs: extracted.append(kwargs))
    monkeypatch.setattr(chat_stream_routes, "extract_from_turn_llm_background",
                        lambda *_args, **kwargs: llm_extracted.append(kwargs))
    prompt = {"role": "user", "content": "Explain the release criteria in one short paragraph."}

    async def send(chat_id):
        result = await auth_client.post("/api/chat/stream", json={
            "chat_id": chat_id, "model": model, "messages": [prompt],
        })
        assert (None, "[DONE]") in _sse_frames(result.text), result.text

    await send(own_chat["id"])
    context = json.loads(calls[0].rsplit("\n", 1)[-1])
    assert context["saved"] == body["memory"]
    first, second = context["conversation_summaries"]
    assert first.startswith("Recent decision ") and len(first) == 500
    assert second == "Earlier project context"
    assert len(recalled) == len(extracted) == len(llm_extracted) == 0
    await send(loose["id"])
    assert calls[-1] == prompt["content"]
    assert own_chat["id"] in recalled[0]["exclude_chat_ids"]
    assert private_chat_id in recalled[0]["exclude_chat_ids"]
    assert loose["id"] not in recalled[0]["exclude_chat_ids"]
    assert recalled[0]["user_id"] == recalled[0]["graph_user_id"]
    assert recalled[0]["include_installation"] is True
    assert extracted == llm_extracted
    assert extracted[0]["chat_id"] == loose["id"]
    assert extracted[0]["user_id"] == recalled[0]["user_id"]
    assert own_chat["id"] in extracted[0]["exclude_chat_ids"]
    assert private_chat_id in extracted[0]["exclude_chat_ids"]

    path = f"/api/projects/{project['id']}"
    manifest = (await auth_client.get(f"{path}/export")).json()
    assert "memory" not in manifest["project"]
    assert all("summary" not in chat for chat in manifest["conversations"])
    snapshot = (await auth_client.get(f"{path}/export", params={"include_source_text": True})).json()
    assert snapshot["project"]["memory"] == body["memory"]
    assert next(chat for chat in snapshot["conversations"]
                if chat["summary"] == "Excluded private project detail")["use_saved_memory"] is False
    restored = await auth_client.post("/api/projects/import", json=snapshot)
    assert restored.status_code == 201, restored.text
    assert restored.json()["project"]["memory"] == body["memory"]
    assert restored.json()["project"]["use_conversation_memory"] is True
    restored_id = restored.json()["project"]["id"]
    archived = (await auth_client.get("/api/chats", params={"project_id": restored_id, "archived": True})).json()
    assert [item["summary"] for item in archived] == ["Archived project detail"]
    restored_snapshot = (await auth_client.get(f"/api/projects/{restored_id}/export", params={"include_source_text": True})).json()
    assert next(chat for chat in restored_snapshot["conversations"]
                if chat["summary"] == "Excluded private project detail")["use_saved_memory"] is False
    changed = await auth_client.put(f"/api/chats/{own_chat['id']}/instructions", json={
        "instructions": None, "expected_instructions": None,
        "use_saved_memory": False, "expected_use_saved_memory": True,
    })
    assert changed.status_code == 200
    await send(own_chat["id"])
    assert calls[-1] == prompt["content"]
    updated = await auth_client.put(path, json={**body, "memory": None, "use_conversation_memory": False})
    assert updated.status_code == 200, updated.text
    stale = await auth_client.post("/api/chat/stream", json={
        "chat_id": own_chat["id"], "model": model, "messages": [prompt],
        "expected_project_context": own_chat["project_context_revision"],
    })
    assert stale.status_code == 409
    assert len(calls) == 3
    await send(own_chat["id"])
    assert calls[-1] == prompt["content"]
    preferences = await auth_client.put("/api/user/settings", json={"settings": {"memoryAutoExtract": False}})
    assert preferences.status_code == 200
    await send(loose["id"])
    assert len(extracted) == len(llm_extracted) == 1


@pytest.mark.asyncio
async def test_project_chat_uses_saved_model_and_enforces_tool_setting(auth_client, monkeypatch):
    from backend import llm
    from backend.models import Project, User
    from backend.response_events import ResponseEventBuilder

    model = "ollama::test-model"
    project = (await auth_client.post("/api/projects", json={
        "name": "Tool settings", "default_model": model, "allow_model_tools": False,
    })).json()
    project_path = f"/api/projects/{project['id']}"
    kept = await auth_client.put(project_path, json={"name": "Renamed settings"})
    assert kept.json()["default_model"] == model and kept.json()["allow_model_tools"] is False
    async with AsyncSessionLocal() as db:
        user = User(id="000000000081", username="foreign_model_pref", password_hash="unused", password_salt="unused")
        db.add(user)
        await db.flush()
        db.add(Project(id="000000000082", user_id=user.id, name="Other settings", default_model=model))
        await db.commit()
    assert (await auth_client.post("/api/chats", json={"project_id": "000000000082"})).status_code == 404
    response = await auth_client.post("/api/chats", json={"project_id": project["id"], "title": "Project launch"})
    assert response.status_code == 200, response.text
    saved = response.json()
    loose = (await auth_client.post("/api/chats", json={"model": model})).json()
    assert saved["model"] == model and saved["project_id"] == project["id"]
    assert saved["project_allows_model_tools"] is False
    detail = (await auth_client.get(f"/api/chats/{saved['id']}")).json()
    assert detail["project_allows_model_tools"] is False
    assert loose["project_allows_model_tools"] is True
    called = []
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.read_ollama_chat_details",
                        AsyncMock(return_value={"capabilities": ["tools"]}))

    async def stream_fixture(**request):
        called.append(request.get("allow_tools", True))
        builder = ResponseEventBuilder("ollama", model, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Fixture answer"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)

    async def send(chat_id, *, tools=True):
        result = await auth_client.post("/api/chat/stream", json={
            "chat_id": chat_id, "model": model, "allow_tools": tools,
            "tool_names": ["calculate_arithmetic"],
            "messages": [{"role": "user", "content": "Summarize the state of the launch approval in one sentence."}],
        })
        assert (None, "[DONE]") in _sse_frames(result.text), result.text

    await send(saved["id"])
    await send(loose["id"])
    enabled = await auth_client.put(project_path, json={"name": "Tools enabled", "allow_model_tools": True})
    assert enabled.json()["allow_model_tools"] is True
    await send(saved["id"], tools=False)
    await send(saved["id"])
    assert called == [False, True, False, True]
    assert (await auth_client.put(f"{project_path}/archive", json={"archived": True})).status_code == 200
    assert (await auth_client.post("/api/chats", json={"project_id": project["id"]})).status_code == 409


@pytest.mark.asyncio
async def test_project_settings_revision_serializes_concurrent_edits(auth_client):
    import asyncio

    created = await auth_client.post("/api/projects", json={"name": "Concurrent settings", "archive_retention_days": 15})
    assert created.status_code == 201, created.text
    initial = created.json()
    path = f"/api/projects/{initial['id']}"
    first, second = await asyncio.gather(*[
        auth_client.put(path, json={
            "name": title, "expected_settings_revision": initial["settings_revision"],
        }) for title in ("First edit", "Second edit")
    ])
    assert sorted([first.status_code, second.status_code]) == [200, 409], (first.text, second.text)
    saved = (await auth_client.get(path)).json()
    winner = first if first.status_code == 200 else second
    assert saved["name"] == winner.json()["name"]
    assert saved["settings_revision"] == winner.json()["settings_revision"] != initial["settings_revision"]
    assert saved["archive_retention_days"] == 15
    archive = await auth_client.get(f"{path}/export")
    assert "settings_revision" not in archive.json()["project"]


@pytest.mark.asyncio
async def test_project_plan_persists_progress_and_rejects_stale_edits(auth_client):
    from backend.models import Project, User

    project = (await auth_client.post("/api/projects", json={"name": "Plan fixture"})).json()
    other = (await auth_client.post("/api/projects", json={"name": "Separate project"})).json()
    path, other_path = (f"/api/projects/{row['id']}/plan" for row in (project, other))

    async def add(**payload):
        response = await auth_client.post(path, json=payload)
        assert response.status_code == 201, response.text
        return response.json()

    milestone = await add(kind="milestone", title="Pilot release")
    first = await add(kind="task", title="First task", milestone_id=milestone["id"])
    second = await add(kind="task", title="Next task", milestone_id=milestone["id"])
    assert (await auth_client.get(path)).json()["next_task"] == first
    assert (await auth_client.get(other_path)).json()["items"] == []
    assert (await auth_client.post(other_path, json={
        "kind": "task", "title": "Other task", "milestone_id": milestone["id"],
    })).status_code == 422
    assert (await auth_client.put(f"{other_path}/{first['id']}", json=first)).status_code == 404
    assert (await auth_client.post(path, json={"kind": "task", "title": "   "})).status_code == 422
    second_path = f"{path}/{second['id']}"
    active_update = await auth_client.put(second_path, json={
        **second, "state": "in_progress", "checkpoint": "Continue with browser verification",
    })
    assert active_update.status_code == 200, active_update.text
    active = active_update.json()
    assert active["revision"] == 2
    assert (await auth_client.put(second_path, json=second)).status_code == 409
    assert (await auth_client.delete(second_path, params={"revision": 1})).status_code == 409
    assert (await auth_client.get(path)).json()["next_task"] == active
    completion = await auth_client.put(second_path, json={**active, "state": "done"})
    plan = await auth_client.get(path)
    assert plan.headers["cache-control"] == "no-store"
    assert plan.json()["done"] == 1
    assert plan.json()["last_completed"] == completion.json()
    assert plan.json()["next_task"] == first

    export_path = f"/api/projects/{project['id']}/export"
    assert "plan" not in (await auth_client.get(export_path)).json()
    snapshot = (await auth_client.get(export_path, params={"include_source_text": True})).json()
    assert len(snapshot["plan"]) == 3
    bad_link = {**snapshot["plan"][1], "milestone_id": "000000000000"}
    bad_snapshot = {**snapshot, "plan": [snapshot["plan"][0], bad_link, snapshot["plan"][2]]}
    assert (await auth_client.post("/api/projects/import", json=bad_snapshot)).status_code == 422
    imported = await auth_client.post("/api/projects/import", json=snapshot)
    assert imported.status_code == 201, imported.text
    assert imported.json()["plan_items"] == 3
    restored = (await auth_client.get(f"/api/projects/{imported.json()['project']['id']}/plan")).json()
    assert restored["done"] == 1
    assert restored["next_task"]["title"] == first["title"]
    assert restored["next_task"]["id"] != first["id"]
    assert restored["last_completed"]["checkpoint"] == "Continue with browser verification"
    assert restored["next_task"]["milestone_id"] == restored["items"][0]["id"]

    deleted = await auth_client.delete(f"{path}/{milestone['id']}", params={"revision": milestone["revision"]})
    assert deleted.status_code == 204
    assert (await auth_client.put(f"{path}/{first['id']}", json=first)).status_code == 409
    detached = (await auth_client.get(path)).json()["next_task"]
    assert detached["milestone_id"] is None
    assert detached["revision"] == 2
    async with AsyncSessionLocal() as db:
        foreign_user = User(id="000000000071", username="foreign_plan_owner", password_hash="unused", password_salt="unused")
        db.add(foreign_user)
        await db.flush()
        db.add(Project(id="000000000072", name="Private plan", user_id=foreign_user.id))
        await db.commit()
    foreign = "/api/projects/000000000072/plan"
    assert (await auth_client.get(foreign)).status_code == 404
    assert (await auth_client.post(foreign, json={"kind": "task", "title": "Foreign task"})).status_code == 404


@pytest.mark.asyncio
async def test_project_reply_saves_one_reusable_document(auth_client):
    project = (await auth_client.post("/api/projects", json={"name": "Project reply fixtures"})).json()
    chat = (await auth_client.post("/api/chats", json={"model": "ollama::test-model"})).json()
    project_path = f"/api/projects/{project['id']}"
    chat_path = f"{project_path}/chats/{chat['id']}"
    content = "# Decision note\n\nOriginal project decision"
    saved = await auth_client.post(f"/api/chats/{chat['id']}/messages", json={"messages": [
        {"role": "user", "content": "Record the decision"},
        {"role": "assistant", "content": content},
    ]})
    user_id, reply_id = saved.json()["message_ids"]
    save_path = f"{chat_path}/replies/{reply_id}/document"
    assert (await auth_client.post(save_path)).status_code == 404
    assert (await auth_client.put(chat_path, json={"include": True})).status_code == 200
    assert (await auth_client.post(f"{chat_path}/replies/{user_id}/document")).status_code == 404
    chat_save = f"/api/chats/{chat['id']}/messages/{reply_id}/document"
    responses = await asyncio.gather(auth_client.post(save_path), auth_client.post(chat_save))
    assert all(response.status_code == 200 for response in responses), [response.text for response in responses]
    document_id = responses[0].json()["id"]
    assert responses[1].json()["id"] == document_id
    document_path = f"/api/artifacts/{document_id}"
    document = (await auth_client.get(document_path)).json()
    assert document["title"] == "Decision note"
    assert document["content"] == content
    edit = await auth_client.put(document_path, json={"content": "Revised decision evidence", "expected_version": 1})
    assert edit.status_code == 200, edit.text
    assert (await auth_client.post(chat_save)).json() == responses[1].json()
    original = await auth_client.get(document_path, params={"revision_id": responses[1].json()["revision_id"]})
    assert original.json()["content"] == content
    assert (await auth_client.post(save_path)).json() == {"id": document_id}
    results = await auth_client.get(f"{project_path}/search", params={"q": "revised decision evidence"})
    assert results.json()["documents"] == [{"id": document_id, "title": "Decision note",
                                            "snippet": "Revised decision evidence"}]
    membership = f"{project_path}/documents/{document_id}"
    assert (await auth_client.put(membership, json={"include": False})).status_code == 200
    assert (await auth_client.post(save_path)).json() == {"id": document_id}
    assert (await auth_client.get(f"{project_path}")).json()["documents"] == [
        {"id": document_id, "title": "Decision note"}]
    branch = await auth_client.post(f"/api/chats/{chat['id']}/branches", json={"message_id": reply_id, "model": "ollama::test-model"})
    assert branch.status_code == 201, branch.text
    branch_path = f"/api/chats/{branch.json()['id']}"
    copied_reply = (await auth_client.get(branch_path)).json()["messages"][-1]["id"]
    assert (await auth_client.post(f"{branch_path}/messages/{copied_reply}/document")).json() == responses[1].json()
    assert (await auth_client.delete(f"/api/chats/{chat['id']}")).status_code == 204
    assert (await auth_client.get(document_path)).json()["content"] == "Revised decision evidence"


@pytest.mark.asyncio
async def test_chat_adopts_existing_project_reply_document(auth_client):
    from backend.models import Artifact, ArtifactVersion, ProjectSavedReply, User
    from sqlalchemy import select

    project = (await auth_client.post("/api/projects", json={"name": "Earlier project saves"})).json()
    chat = (await auth_client.post("/api/chats", json={"model": "ollama::test-model"})).json()
    chat_path = f"/api/chats/{chat['id']}"
    stored = await auth_client.post(f"{chat_path}/messages", json={"messages": [{"role": "assistant", "content": "Original reply"}]})
    message_id = stored.json()["message_ids"][0]
    async with AsyncSessionLocal() as db:
        owner = await db.scalar(select(User.id))
        artifact = Artifact(id="art-000000000081", user_id=owner, title="Earlier project save", type="doc")
        artifact.versions.extend([
            ArtifactVersion(id="ver-000000000001", version=1, content="Original reply"),
            ArtifactVersion(id="ver-000000000002", version=2, content="Edited in Documents"),
        ])
        db.add(artifact)
        await db.flush()
        db.add(ProjectSavedReply(project_id=project["id"], message_id=message_id, artifact_id=artifact.id))
        await db.commit()

    saved = await auth_client.post(f"{chat_path}/messages/{message_id}/document")
    assert saved.json() == {"id": "art-000000000081", "revision_id": "ver-000000000001"}
    assert (await auth_client.get("/api/artifacts/art-000000000081")).json()["content"] == "Edited in Documents"


@pytest.mark.asyncio
async def test_project_instructions_and_membership_are_scoped(auth_client, monkeypatch):
    from backend import llm
    from backend.models import (
        Artifact,
        Notebook,
        NotebookNote,
        NotebookSource,
        Project,
        UploadedFile,
        User,
    )
    from backend.response_events import ResponseEventBuilder

    model = "ollama::test-model"
    chat = (await auth_client.post("/api/chats", json={"model": model})).json()
    another_chat = (await auth_client.post("/api/chats", json={"model": model})).json()
    created = await auth_client.post("/api/projects", json={"name": "Editorial", "instructions": "Use the project glossary."})
    assert created.status_code == 201, created.text
    project = created.json()
    path = f"/api/projects/{project['id']}"
    # FIX39-D light list (recorded pre-existing failure, SAFE-0
    # 14a): create/detail return memory + settings_revision whole;
    # the list deliberately omits both (and trims instructions to
    # its first line). Pin the exact light projection — including
    # the omission — instead of whole-dict equality with create.
    def light(row):
        return {k: v for k, v in row.items()
                if k not in ("memory", "settings_revision")}

    assert "memory" in project and "settings_revision" in project
    assert (await auth_client.get("/api/projects")).json()["projects"] == [light(project)]
    assert (await auth_client.put(f"{path}/chats/{chat['id']}", json={"include": True})).status_code == 200
    matches = await auth_client.get("/api/chats", params={"project_id": project["id"]})
    assert [row["id"] for row in matches.json()] == [chat["id"]]
    async with AsyncSessionLocal() as db:
        db.add(UploadedFile(id="000000000093", filename="glossary.txt", stored_path="unused",
                            extension="txt", size_bytes=1, extracted_text="A project reference with 100% coverage"))
        db.add(UploadedFile(id="000000000096", filename="unlinked.txt", stored_path="unused",
                            extension="txt", size_bytes=1, extracted_text="A project reference"))
        db.add(UploadedFile(id="000000000098", filename="webpage.txt", stored_path="",
                            extension="txt", size_bytes=1, extracted_text="Verified webpage snapshot text"))
        db.add(User(id="000000000094", username="other_fixture", password_hash="unused", password_salt="unused"))
        await db.flush()
        db.add(Project(id="000000000095", user_id="000000000094", name="Other fixture"))
        db.add(Artifact(id="art-000000000097", user_id="000000000094", title="Foreign document", type="doc"))
        db.add(Notebook(id="nb-000000000097", user_id="000000000094", name="Other notes"))
        await db.flush()
        db.add(NotebookNote(id="nbn-000000000097", notebook_id="nb-000000000097", user_id="000000000094",
                            title="Foreign note", content="A project notebook reference"))
        db.add(NotebookSource(id="src-000000000097", notebook_id="nb-000000000097", user_id="000000000094",
                              kind="url", ref="https://foreign.example/page", file_id="000000000098"))
        await db.commit()
    assert (await auth_client.get("/api/projects")).json()["projects"] == [light(project)]
    assert (await auth_client.get("/api/projects/000000000095/export")).status_code == 404
    assert (await auth_client.get("/api/projects/000000000095/search", params={"q": "fixture"})).status_code == 404
    assert (await auth_client.put(f"/api/projects/000000000095/chats/{chat['id']}",
                                  json={"include": True})).status_code == 404
    link = f"{path}/files/000000000093"
    for _ in range(2):
        assert (await auth_client.put(link, json={"include": True})).status_code == 200
    assert (await auth_client.get(path)).json()["files"] == [{"id": "000000000093", "filename": "glossary.txt"}]
    document = (await auth_client.post("/api/artifacts", json={
        "type": "doc", "title": "Editorial notes", "content": "Obsolete search phrase",
    })).json()
    by_title = await auth_client.get("/api/artifacts", params={"type": "doc", "q": "EDITORIAL"})
    assert [row["id"] for row in by_title.json()["artifacts"]] == [document["id"]]
    assert not (await auth_client.get("/api/artifacts", params={"q": "Foreign document"})).json()["artifacts"]
    document_link = f"{path}/documents/{document['id']}"
    assert (await auth_client.put(f"{path}/documents/art-000000000097", json={"include": True})).status_code == 404
    for _ in range(2):
        assert (await auth_client.put(document_link, json={"include": True})).status_code == 200
    assert (await auth_client.put(f"/api/artifacts/{document['id']}", json={
        "content": "Latest project document marker", "expected_version": 1,
    })).status_code == 200
    for phrase, expected in (("LATEST PROJECT DOCUMENT", [document["id"]]), ("obsolete search phrase", [])):
        response = await auth_client.get("/api/artifacts", params={"q": phrase, "search_content": True})
        assert response.status_code == 200
        assert [row["id"] for row in response.json()["artifacts"]] == expected
    matching_documents = [{"id": document["id"], "title": "Editorial notes"}]
    # A body match carries its matched window; a title-only match
    # needs no explanation, so its snippet stays None.
    for phrase, snippet in (("latest project document", "Latest project document marker"),
                            ("editorial notes", None)):
        found = await auth_client.get(f"{path}/search", params={"q": phrase})
        assert found.json()["documents"] == [
            {"id": document["id"], "title": "Editorial notes", "snippet": snippet}]
    assert not (await auth_client.get(f"{path}/search", params={"q": "obsolete search phrase"})).json()["documents"]
    notebook = (await auth_client.post("/api/notebooks", json={"name": "Editorial notebook"})).json()
    note = (await auth_client.post(f"/api/notebooks/{notebook['id']}/notes", json={
        "title": "Notebook reference", "content": "A project notebook reference",
    })).json()
    note_link = f"{path}/notes/{note['id']}"
    assert (await auth_client.put(f"{path}/notes/nbn-000000000097", json={"include": True})).status_code == 404
    candidates = (await auth_client.get(f"{path}/note-options", params={"q": "editorial notebook"})).json()
    assert [row["id"] for row in candidates["notes"]] == [note["id"]]
    assert not (await auth_client.get(f"{path}/search", params={"q": "project notebook reference"})).json()["notes"]
    assert (await auth_client.put(note_link, json={"include": True})).status_code == 200
    assert not (await auth_client.get(f"{path}/note-options")).json()["notes"]
    # Search rows add the matched window; option rows do not.
    assert (await auth_client.get(f"{path}/search", params={"q": "project notebook reference"})).json()["notes"] == [
        {**candidates["notes"][0], "snippet": "A project notebook reference"}]
    async with AsyncSessionLocal() as db:
        owner_id = (await db.get(Notebook, notebook["id"])).user_id
        db.add(NotebookSource(id="src-000000000098", notebook_id=notebook["id"], user_id=owner_id,
                              kind="url", ref="https://example.com/brief", file_id="000000000098"))
        await db.commit()
    webpage_link = f"{path}/webpages/src-000000000098"
    assert (await auth_client.put(f"{path}/webpages/src-000000000097", json={"include": True})).status_code == 404
    webpages = (await auth_client.get(f"{path}/webpage-options", params={"q": "editorial notebook"})).json()["webpages"]
    assert [row["id"] for row in webpages] == ["src-000000000098"]
    assert (await auth_client.put(webpage_link, json={"include": True})).status_code == 200
    assert not (await auth_client.get(f"{path}/webpage-options")).json()["webpages"]
    assert (await auth_client.get(f"{path}/search", params={"q": "snapshot text"})).json()["webpages"] == [
        {**webpages[0], "snippet": "Verified webpage snapshot text"}]
    settings = {"source_priority": "preferred", "source_trusted": True}
    configured = {
        "documents": document["id"], "notes": note["id"], "webpages": "src-000000000098", "files": "000000000093",
    }
    for kind, source_id in configured.items():
        response = await auth_client.put(f"{path}/source-settings/{kind}/{source_id}", json=settings)
        assert response.status_code == 200 and response.json() == settings
    saved_settings = (await auth_client.get(path)).json()["source_settings"]
    assert saved_settings == {kind: {source_id: settings} for kind, source_id in configured.items()}
    assert (await auth_client.put(f"{path}/source-settings/files/000000000096", json=settings)).status_code == 404
    assert (await auth_client.put(f"{path}/source-settings/documents/art-000000000097", json=settings)).status_code == 404
    assert (await auth_client.put("/api/projects/000000000095/source-settings/files/000000000093", json=settings)).status_code == 404

    prompts = []

    async def stream_fixture(**request):
        prompts.append(request["messages"])
        builder = ResponseEventBuilder("ollama", model, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Fixture answer"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    for saved in (chat, another_chat):
        response = await auth_client.post("/api/chat/stream", json={
            "chat_id": saved["id"], "model": model,
            "messages": [{"role": "user", "content": "Explain the editorial terminology in one sentence."}],
        })
        assert (None, "[DONE]") in _sse_frames(response.text), response.text
    assert any("Use the project glossary." in item["content"] for item in prompts[0])
    assert all("Use the project glossary." not in item["content"] for item in prompts[1])
    assert all("A project reference" not in item["content"] for item in prompts[0])
    searched = await auth_client.get(f"{path}/search", params={"q": "EDITORIAL TERMINOLOGY"})
    assert searched.status_code == 200
    assert searched.headers["cache-control"] == "no-store"
    assert [row["id"] for row in searched.json()["chats"]] == [chat["id"]]
    assert searched.json()["files"] == []
    assert searched.json()["truncated"] is False
    files = await auth_client.get(f"{path}/search", params={"q": "project reference"})
    assert files.json() == {"chats": [], "files": [{"id": "000000000093", "filename": "glossary.txt",
                            "snippet": "A project reference with 100% coverage"}],
                            "documents": [], "notes": [], "webpages": [],
                            "truncated": False}
    assert (await auth_client.get(f"{path}/search", params={"q": "%"})).json() == files.json()
    assert (await auth_client.get(f"{path}/search", params={"q": "  "})).status_code == 422
    conversation_instructions = "Explain the terminology using the project glossary."
    saved = await auth_client.put(f"/api/chats/{chat['id']}/instructions", json={
        "instructions": conversation_instructions, "expected_instructions": None,
    })
    assert saved.status_code == 200
    exported = await auth_client.get(f"{path}/export")
    assert exported.status_code == 200
    assert exported.headers["cache-control"] == "no-store"
    snapshot = exported.json()
    assert snapshot["version"] == 1
    assert [row["id"] for row in snapshot["conversations"]] == [chat["id"]]
    # Project-export messages now carry the shared transcript shape
    # (REF-11 / D-REF-11-A7: id/model/created_at/file_ids/media alongside
    # role/content), so match on role+content instead of the whole dict.
    assert any(row["role"] == "assistant" and row["content"] == "Fixture answer"
               for row in snapshot["conversations"][0]["messages"])
    assert snapshot["files"] == [{"id": "000000000093", "filename": "glossary.txt"}]
    assert snapshot["documents"] == matching_documents
    assert snapshot["notes"] == candidates["notes"]
    assert snapshot["webpages"] == webpages
    portable = await auth_client.get(f"{path}/export", params={"include_source_text": True})
    assert portable.status_code == 200, portable.text
    bundle = portable.json()
    assert bundle["version"] == 2
    assert bundle["documents"][0]["content"] == "Latest project document marker"
    assert bundle["notes"][0]["content"] == "A project notebook reference"
    assert bundle["files"][0]["content"] == "A project reference with 100% coverage"
    assert bundle["webpages"][0]["content"] == "Verified webpage snapshot text"
    assert all(bundle[kind][0]["source_priority"] == "preferred" and bundle[kind][0]["source_trusted"]
               for kind in configured)
    invalid_page = {**bundle["webpages"][0], "url": "file:///private.txt"}
    invalid_bundle = {**bundle, "webpages": [invalid_page]}
    assert (await auth_client.post("/api/projects/import", json=invalid_bundle)).status_code == 422
    with monkeypatch.context() as lowered_limits:
        lowered_limits.setattr("backend.api_routes.projects_routes.MAX_SOURCE_TEXT_BYTES", 32)
        assert (await auth_client.post("/api/projects/import", json=bundle)).status_code == 413
        assert (await auth_client.get(f"{path}/export", params={"include_source_text": True})).status_code == 413
        assert (await auth_client.get(f"{path}/export")).status_code == 200
    assert "stored_path" not in exported.text
    prompt = {"role": "user", "content": "Use the selected reference in one short sentence."}

    async def ask_with_source(kind=None, source_id=None, *, saved_chat=chat, selected_project=project):
        body = {"model": model, "messages": [prompt]}
        if saved_chat:
            body["chat_id"] = saved_chat["id"]
        if kind:
            body["project_source"] = {"project_id": selected_project["id"], "kind": kind, "id": source_id}
        return await auth_client.post("/api/chat/stream", json=body)

    async with AsyncSessionLocal() as db:
        file = await db.get(UploadedFile, "000000000093")
        file.extracted_text = "Project file marker " + "é" * 2_000 + " beyond the excerpt"
        await db.commit()
    sources = (
        ("files", "000000000093", "Project file marker"),
        ("documents", document["id"], "Latest project document marker"),
        ("notes", note["id"], "A project notebook reference"),
        ("webpages", "src-000000000098", "Verified webpage snapshot text"),
    )
    for kind, source_id, marker in sources:
        response = await ask_with_source(kind, source_id)
        assert (None, "[DONE]") in _sse_frames(response.text), response.text
        assert prompts[-1][-1]["role"] == "user"
        # SG-0143/SG-0144: the project source is now wrapped in untrusted
        # delimiters, so the JSON is no longer the message's last line —
        # find the JSON line inside the delimited block instead.
        lines = prompts[-1][-1]["content"].splitlines()
        source_json = next(line for line in reversed(lines)
                           if line.startswith("{") and line.endswith("}"))
        excerpt = json.loads(source_json)["excerpt"]
        assert excerpt.startswith(marker)
        assert len(excerpt) == (2_000 if kind == "files" else len(marker))
        assert all(other not in excerpt for _, _, other in sources if other != marker)
    response = await ask_with_source()
    assert (None, "[DONE]") in _sse_frames(response.text), response.text
    assert prompts[-1][-1]["content"] == prompt["content"]
    history = (await auth_client.get(f"/api/chats/{chat['id']}")).json()
    assert [message["content"] for message in history["messages"] if message["role"] == "user"][-5:] == [prompt["content"]] * 5

    calls = len(prompts)
    assert (await ask_with_source("documents", document["id"], saved_chat=None)).status_code == 422
    assert (await ask_with_source("documents", document["id"], saved_chat=another_chat)).status_code == 409
    assert (await ask_with_source("documents", "art-000000000097")).status_code == 404
    assert (await ask_with_source("files", "000000000096")).status_code == 404
    assert (await ask_with_source("webpages", "src-000000000097")).status_code == 404
    assert (await ask_with_source("documents", document["id"], selected_project={"id": "000000000095"})).status_code == 409
    assert len(prompts) == calls
    assert (await auth_client.put(link, json={"include": False})).status_code == 200
    assert (await auth_client.get(path)).json()["source_settings"].get("files") is None
    stale_source = await ask_with_source("files", "000000000093")
    assert stale_source.status_code == 404
    assert stale_source.json()["detail"]["code"] == "project_source_unavailable"
    assert len(prompts) == calls
    assert (await auth_client.get(path)).json()["files"] == []
    assert (await auth_client.get(f"{path}/search", params={"q": "project reference"})).json()["files"] == []
    assert (await auth_client.put(document_link, json={"include": False})).status_code == 200
    assert (await auth_client.get(path)).json()["documents"] == []
    assert (await auth_client.get(f"/api/artifacts/{document['id']}")).status_code == 200
    assert (await auth_client.put(note_link, json={"include": False})).status_code == 200
    assert (await auth_client.get(path)).json()["notes"] == []
    assert (await auth_client.get(f"/api/notebooks/{notebook['id']}/notes/{note['id']}")).status_code == 200
    assert (await auth_client.put(webpage_link, json={"include": False})).status_code == 200
    assert (await auth_client.get(path)).json()["webpages"] == []
    archive_path = f"{path}/archive"
    first_archive = await auth_client.put(archive_path, json={"archived": True})
    assert first_archive.status_code == 200
    archived = first_archive.json()
    assert archived["archived_at"]
    assert (await auth_client.put(archive_path, json={"archived": True})).json() == archived
    assert (await auth_client.get("/api/projects")).json()["projects"] == []
    assert (await auth_client.get("/api/projects", params={"archived": True})).json()["projects"] == [light(archived)]
    assert [row["id"] for row in (await auth_client.get(f"{path}/export")).json()["conversations"]] == [chat["id"]]
    assert (await auth_client.put("/api/projects/000000000095/archive", json={"archived": True})).status_code == 404
    assert (await auth_client.put(archive_path, json={"archived": False})).json() == project
    assert (await auth_client.get("/api/projects")).json()["projects"] == [light(project)]
    invalid = await auth_client.post("/api/projects/import", json={**snapshot, "version": 99})
    assert invalid.status_code == 422
    # SB-06: an imported "system" message is demoted to user data
    # (covered in test_sb06_memory_scope), not rejected; a role
    # outside user/assistant/system is still invalid.
    bad_messages = [{"title": "Conversation", "messages": [{"role": "tool", "content": "Invalid role"}]}]
    invalid = await auth_client.post("/api/projects/import", json={**snapshot, "conversations": bad_messages})
    assert invalid.status_code == 422
    excessive = [{"title": "Conversation", "messages": [{"role": "user", "content": "test"}] * 1001}] * 2
    invalid = await auth_client.post("/api/projects/import", json={**snapshot, "conversations": excessive})
    assert invalid.status_code == 413
    assert (await auth_client.get("/api/projects")).json()["projects"] == [light(project)]
    restored = await auth_client.post("/api/projects/import", content=exported.content)
    assert restored.status_code == 201, restored.text
    imported = restored.json()["project"]
    assert imported["id"] != project["id"]
    assert imported["name"] == project["name"]
    assert imported["instructions"] == project["instructions"]
    reexport = (await auth_client.get(f"/api/projects/{imported['id']}/export")).json()
    assert reexport["conversations"][0]["id"] != chat["id"]
    assert reexport["conversations"][0]["instructions"] == conversation_instructions
    # Round-trip preserves the messages' content, not their server-generated
    # identity: import mints new ids/created_at (REF-11 / D-REF-11-A7 —
    # project-export messages now carry the shared transcript shape), so
    # compare role+content rather than the whole dict.
    assert [(m["role"], m["content"]) for m in reexport["conversations"][0]["messages"]] == [
        (m["role"], m["content"]) for m in snapshot["conversations"][0]["messages"]
    ]
    assert all(not reexport[key] for key in ("files", "documents", "notes", "webpages"))
    copied = await auth_client.post("/api/projects/import", content=portable.content)
    assert copied.status_code == 201, copied.text
    assert copied.json()["sources"] == 4
    copied_id = copied.json()["project"]["id"]
    copied_bundle = (await auth_client.get(
        f"/api/projects/{copied_id}/export", params={"include_source_text": True},
    )).json()
    for kind in ("documents", "notes", "files", "webpages"):
        assert copied_bundle[kind][0]["id"] != bundle[kind][0]["id"]
        assert copied_bundle[kind][0]["content"] == bundle[kind][0]["content"]
    assert copied_bundle["notes"][0]["notebook_id"] != bundle["notes"][0]["notebook_id"]
    assert copied_bundle["notes"][0]["notebook_id"] == copied_bundle["webpages"][0]["notebook_id"]
    for kind in configured:
        assert copied_bundle[kind][0]["source_priority"] == "preferred"
        assert copied_bundle[kind][0]["source_trusted"] is True


@pytest.mark.asyncio
async def test_document_followup_reuses_across_providers_same_conversation(auth_client, monkeypatch):
    # SG-0325 (D-DOC-3, 2026-12-05): follow-up file reuse is
    # provider-independent within one conversation. This test previously
    # asserted the old provider-prefix gate (same-provider reuse only);
    # the gate was removed by delegation because a follow-up under a
    # different provider lost the attached files. Reuse stays bounded
    # to the same conversation (the no-chat_id scope still gets nothing).
    from backend import llm
    from backend.models import UploadedFile, User
    from backend.providers.base import ModelInfo
    from backend.response_events import ResponseEventBuilder
    from sqlalchemy import select

    file_id = "000000000092"
    async with AsyncSessionLocal() as db:
        # RAG-only visibility (SG-0094/SG-0147): the chat-stream
        # fallback only stuffs files the caller owns or is linked
        # to, so the fixture file is owned by the test account —
        # an unlinked legacy row would return no chunks and no
        # extracted-text fallback.
        tester = await db.scalar(select(User).where(User.username == "tester"))
        db.add(UploadedFile(id=file_id, filename="private.txt", stored_path="unused",
                            extension="txt", size_bytes=17, extracted_text="Specific document fact",
                            owner_id=tester.id))
        await db.commit()
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.retrieve_relevant_chunks", lambda *_args, **_kw: [])
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda model:
                        ModelInfo(model, "Fixture", model.split("::")[0], "Fixture"))
    prompts = []

    async def stream_fixture(**request):
        prompts.append(request["messages"][-1]["content"])
        builder = ResponseEventBuilder("fixture", "fixture", request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Fixture answer"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    model = "ollama::test-model"
    first_prompt = {"role": "user", "content": "Summarize the attachment in one sentence."}
    first = await auth_client.post("/api/chat/stream", json={
        "model": model, "messages": [first_prompt], "file_ids": [file_id],
    })
    frames = dict(_sse_frames(first.text))
    chat_id = frames["chat_id"]
    messages = [first_prompt, {"role": "assistant", "content": "Fixture answer"},
                {"role": "user", "content": "List key facts in the source document."}]
    for scope in ({"chat_id": chat_id, "model": model},
                  {"chat_id": chat_id, "model": "openrouter::other-model"},
                  {"model": model}):
        result = await auth_client.post("/api/chat/stream", json={**scope, "messages": messages})
        assert (None, "[DONE]") in _sse_frames(result.text), result.text
    assert ["Specific document fact" in prompt for prompt in prompts] == [True, True, True, False]


@pytest.mark.asyncio
async def test_overlapping_replies_keep_their_own_prompt_sources(auth_client, monkeypatch):
    from backend import llm, websearch
    from backend.models import UploadedFile, User
    from backend.providers.base import ModelInfo
    from backend.response_events import ResponseEventBuilder, ResponseEventType
    from sqlalchemy import select

    first_file, second_file = "000000000099", "000000000100"
    async with AsyncSessionLocal() as db:
        # RAG-only visibility (SG-0094/SG-0147): the chat-stream
        # fallback only stuffs files the caller owns or is linked
        # to — see test_document_followup_reuses_only_same_provider_
        # and_conversation above — so both fixture files are owned
        # by the test account.
        tester = await db.scalar(select(User).where(User.username == "tester"))
        db.add_all([
            UploadedFile(id=first_file, filename="first.txt", stored_path="unused",
                         extension="txt", extracted_text="First document evidence",
                         owner_id=tester.id),
            UploadedFile(id=second_file, filename="second.txt", stored_path="unused",
                         extension="txt", extracted_text="Second document evidence",
                         owner_id=tester.id),
        ])
        await db.commit()
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.retrieve_relevant_chunks", lambda *_a, **_k: [])
    monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", lambda model:
                        ModelInfo(model, "Fixture", "ollama", "Fixture"))
    entered = asyncio.Event()
    finish = asyncio.Event()

    async def search_fixture(query, **kwargs):
        assert query == "Find evidence for the first document."
        return [websearch.SearchResult("External result", "https://example.com/evidence", "Search fixture")]

    async def stream_fixture(**request):
        first = "First document evidence" in request["messages"][-1]["content"]
        if first:
            entered.set()
            await asyncio.wait_for(finish.wait(), timeout=20)
        else:
            assert "Second document evidence" in request["messages"][-1]["content"]
        builder = ResponseEventBuilder("fixture", "fixture", request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Evidence fixture reply."):
            yield event
        yield builder.text_end()
        yield builder.event(ResponseEventType.CITATION, content="Reference excerpt",
                            metadata={"index": 1, "title": "Provider citation", "url": "https://example.com/cited"})
        yield builder.message_end()

    monkeypatch.setattr(websearch, "web_search", search_fixture)
    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)

    async def send(which, file_id, search):
        return await auth_client.post("/api/chat/stream", json={
            "model": "ollama::test-model", "file_ids": [file_id], "disable_saved_memory": True,
            "web_search": search, "messages": [{"role": "user", "content": f"Find evidence for the {which} document."}],
        })

    first = asyncio.create_task(send("first", first_file, True))
    try:
        await asyncio.wait_for(entered.wait(), timeout=20)
        second = await send("second", second_file, False)
    finally:
        finish.set()
        first_response = await first

    for response, expected in (
        (first_response, [("document", "first.txt"), ("web_search", "External result")]),
        (second, [("document", "second.txt")]),
    ):
        frames = dict(_sse_frames(response.text))
        assert (None, "[DONE]") in frames.items(), response.text
        records = json.loads(frames["provenance"])["sources"]
        assert [(record["source_type"], record["title"]) for record in records] == expected
        assert all(record["purpose"] == "prompt_context" for record in records)
        if len(records) == 2:
            assert records[1]["url"] == "https://example.com/evidence"
        saved = (await auth_client.get(f"/api/chats/{frames['chat_id']}")).json()["messages"][-1]["citations"]
        assert saved[0]["title"] == "Provider citation" and "purpose" not in saved[0]
        assert saved[1:] == records
        assert all("text" not in record and "content" not in record for record in records)


@pytest.mark.asyncio
async def test_uploaded_file_catalog_and_inert_preview(client, auth_client):
    from backend.models import Project, ProjectFile, UploadedFile, User

    active = await auth_client.post("/api/projects", json={"name": "Files acceptance"})
    assert active.status_code == 201
    project_id = active.json()["id"]
    async with AsyncSessionLocal() as db:
        db.add(UploadedFile(id="000000000090", filename="quote_100%.md", stored_path="unused",
                            extension="md", size_bytes=12, extracted_text="<b>Literal</b>"))
        db.add(UploadedFile(id="000000000091", filename="quoteX1000.md", stored_path="unused",
                            extension="md", size_bytes=1))
        other_account = User(id="000000000097", username="other-files-user",
                             password_hash="unused", password_salt="unused")
        db.add(other_account)
        await db.flush()
        other_project = Project(id="000000000098", user_id=other_account.id, name="Private file project")
        db.add(other_project)
        await db.flush()
        db.add(ProjectFile(project_id=other_project.id, file_id="000000000091"))
        await db.commit()
    matches = await auth_client.get("/api/files", params={"q": "_100%"})
    assert matches.status_code == 200
    assert [file["id"] for file in matches.json()["files"]] == ["000000000090"]
    assert "stored_path" not in matches.json()["files"][0]
    preview = await auth_client.get("/api/files/000000000090/preview")
    assert preview.json()["preview"] == "<b>Literal</b>"
    assert preview.json()["original_download_available"] is False
    assert (await auth_client.get("/api/files/000000000090/download")).status_code == 404
    assert (await auth_client.get("/api/files/000000000092/preview")).status_code == 404
    assert (await auth_client.get("/api/files", params={"offset": -1})).status_code == 422
    scope = {"project_id": project_id, "q": "quote"}
    membership = f"/api/projects/{project_id}/files/000000000090"
    assert (await auth_client.get("/api/files", params=scope)).json() == {"files": [], "has_more": False, "total": 0}
    link = await auth_client.put(membership, json={"include": True})
    assert link.status_code == 200
    assert [entry["id"] for entry in (await auth_client.get("/api/files", params=scope)).json()["files"]] == [
        "000000000090",
    ]
    assert (await auth_client.get("/api/files", params={"project_id": "000000000098"})).status_code == 404
    assert (await auth_client.put(membership, json={"include": False})).status_code == 200
    assert (await auth_client.get("/api/files", params=scope)).json()["files"] == []
    client.cookies.clear()
    assert (await client.get("/api/files")).status_code in (401, 403)


@pytest.mark.asyncio
async def test_original_upload_download_and_retrieval_are_scoped(auth_client, monkeypatch, tmp_path):
    import io
    import secrets
    from pathlib import Path

    from backend import rag
    from backend.api_routes import files_routes
    from backend.auth import _hash_password
    from backend.models import Chat, Message, UploadedFile, User
    from docx import Document

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(files_routes, "index_document", lambda *_, **_kw: 0)
    text = "This document is visible to the uploader."
    document = Document()
    document.add_paragraph(text)
    content = io.BytesIO()
    document.save(content)
    original = content.getvalue()
    filename = "original-fixture.docx"
    uploaded = await auth_client.post("/api/files", files={
        "file": (filename, original, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    })
    assert uploaded.status_code == 200, uploaded.text
    file_id = uploaded.json()["file_id"]
    assert uploaded.json()["preview"] == text
    assert uploaded.json()["original_download_available"] is True
    base = f"/api/files/{file_id}"
    download = await auth_client.get(f"{base}/download")
    assert download.status_code == 200 and download.content == original
    assert download.headers["cache-control"] == "private, no-store"
    assert download.headers["x-content-type-options"] == "nosniff"
    assert download.headers["content-type"] == "application/octet-stream"
    assert download.headers["content-disposition"] == f'attachment; filename="{filename}"'
    assert (await auth_client.get(f"{base}/preview")).json()["original_download_available"] is True

    salt = secrets.token_hex(16)
    credentials = {"username": "other-upload-reader", "password": "ScopedFile123!"}
    async with AsyncSessionLocal() as db:
        db.add(User(username=credentials["username"], password_salt=salt,
                    password_hash=_hash_password(credentials["password"], salt)))
        chat = Chat(title="File attachment fixture")
        db.add(chat)
        await db.flush()
        message = Message(chat_id=chat.id, role="user", content="See document", file_ids=file_id)
        db.add(message)
        await db.commit()
        attachment = f"/api/chats/{chat.id}/messages/{message.id}/attachments/{file_id}"
    assert (await auth_client.get(attachment)).json()["original_download_available"] is True

    calls = []

    def retrieve(_query, ids, *, top_k):
        calls.append(ids)
        return []

    monkeypatch.setattr(rag, "retrieve_hybrid_chunks", retrieve)
    params = {"q": "document", "file_ids": file_id}
    assert (await auth_client.get("/api/knowledge/retrieve", params=params)).status_code == 200
    assert calls and all(ids == [file_id] for ids in calls)
    calls.clear()
    async with AsyncClient(transport=auth_client._transport, base_url="http://test") as other:
        assert (await other.get(f"{base}/download")).status_code == 401
        assert (await other.post("/api/auth/login", json=credentials)).status_code == 200
        other.headers["X-CSRF-Token"] = other.cookies["sangam_csrf"]
        assert (await other.get(f"{base}/download")).status_code == 404
        assert (await other.delete(base)).status_code == 404
        assert (await other.get(f"{base}/preview")).status_code == 404
        assert (await other.get(attachment)).status_code == 404
        assert (await other.get("/api/files", params={"q": filename})).json()["files"] == []
        assert (await other.get("/api/knowledge/search", params={"q": filename})).json()["results"] == []
        assert (await other.get("/api/knowledge/retrieve", params=params)).status_code == 200
        assert not calls
        project = await other.post("/api/projects", json={"name": "Another account's project"})
        assert project.status_code == 201
        assert (await other.put(f"/api/projects/{project.json()['id']}/files/{file_id}",
                                json={"include": True})).status_code == 404
        notebook = await other.post("/api/notebooks", json={"name": "Another account's notebook"})
        assert notebook.status_code == 201, notebook.text
        assert (await other.post(f"/api/notebooks/{notebook.json()['id']}/sources",
                                 json={"kind": "file", "ref": file_id})).status_code == 404

    async with AsyncSessionLocal() as db:
        record = await db.get(UploadedFile, file_id)
        unsafe = tmp_path / Path(record.stored_path).name
        unsafe.write_bytes(b"Must stay outside the upload root.")
        record.stored_path = str(unsafe)
        await db.commit()
    assert (await auth_client.get(f"{base}/download")).status_code == 404


@pytest.mark.asyncio
async def test_owned_upload_deletion_hides_data_until_cleanup_succeeds(auth_client, monkeypatch, tmp_path):
    from pathlib import Path

    from backend.api_routes import files_routes
    from backend.models import UploadedFile

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(files_routes, "index_document", lambda *_, **_kw: 1)
    cleanups = []

    def delete_index(file_id):
        cleanups.append(file_id)
        return len(cleanups) > 1

    monkeypatch.setattr(files_routes, "delete_document_chunks", delete_index)
    project = await auth_client.post("/api/projects", json={"name": "Delete fixture"})
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    upload = await auth_client.post("/api/files", params={"project_id": project_id}, files={
        "file": ("delete-fixture.txt", b"Indexed fixture text", "text/plain"),
    })
    assert upload.status_code == 200, upload.text
    file_id = upload.json()["file_id"]
    file_path = f"/api/files/{file_id}"
    notebook = await auth_client.post("/api/notebooks", json={"name": "Delete fixture notes"})
    assert notebook.status_code == 201, notebook.text
    sources = f"/api/notebooks/{notebook.json()['id']}/sources"
    assert (await auth_client.post(sources, json={"kind": "file", "ref": file_id})).status_code == 201
    async with AsyncSessionLocal() as db:
        stored_path = Path((await db.get(UploadedFile, file_id)).stored_path)
        db.add(UploadedFile(id="00000000eeee", filename="legacy-fixture.txt", stored_path="unowned",
                            extension="txt", extracted_text="Legacy preview"))
        await db.commit()
    assert stored_path.is_file()
    assert (await auth_client.delete("/api/files/00000000eeee")).status_code == 404
    assert not cleanups
    failure = await auth_client.delete(file_path)
    assert failure.status_code == 503, failure.text
    assert failure.json()["detail"]["code"] == "file_cleanup_pending"
    assert stored_path.is_file()
    assert cleanups == [file_id]
    assert (await auth_client.get(f"{file_path}/preview")).status_code == 404
    assert (await auth_client.get(f"{file_path}/download")).status_code == 404
    matches = await auth_client.get("/api/knowledge/search", params={"q": "delete-fixture.txt"})
    assert matches.json()["results"] == []
    listing = await auth_client.get("/api/files", params={"q": "delete-fixture.txt", "project_id": project_id})
    assert [(row["id"], row["can_delete"], row["deletion_pending"]) for row in listing.json()["files"]] == [(file_id, True, True)]
    success = await auth_client.delete(file_path)
    assert success.status_code == 204, success.text
    assert not stored_path.exists()
    assert cleanups == [file_id, file_id]
    assert (await auth_client.get(f"/api/projects/{project_id}")).json()["files"] == []
    assert (await auth_client.get(sources)).json()["sources"] == []
    assert (await auth_client.delete(file_path)).status_code == 404
    assert (await auth_client.get("/api/files/00000000eeee/preview")).json()["preview"] == "Legacy preview"


@pytest.mark.asyncio
async def test_project_upload_cleans_uncommitted_data_if_project_disappears(auth_client, monkeypatch, tmp_path):
    from backend.api_routes import files_routes

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    indexed = []
    cleaned = []
    project = await auth_client.post("/api/projects", json={"name": "Disappearing project"})
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    project_path = f"/api/projects/{project_id}"
    review = (await auth_client.get(f"{project_path}/deletion-review")).json()
    raw_threadpool = files_routes.run_in_threadpool

    async def process(function, *args, **kwargs):
        if function is files_routes.index_document:
            indexed.append(args[0])
            deleted = await auth_client.request("DELETE", project_path, json={
                "review_revision": review["review_revision"], "confirmation_name": review["name"],
            })
            assert deleted.status_code == 200, deleted.text
            assert deleted.json()["ok"] is True
            assert deleted.json()["deleted"] == project_id
            assert deleted.json()["undo_journal_id"]
            return 1
        return await raw_threadpool(function, *args, **kwargs)

    def clean_index(file_id):
        cleaned.append(file_id)
        return True

    monkeypatch.setattr(files_routes, "run_in_threadpool", process)
    monkeypatch.setattr(files_routes, "delete_document_chunks", clean_index)
    upload = await auth_client.post("/api/files", params={"project_id": project_id}, files={
        "file": ("uncommitted-fixture.txt", b"Fixture content", "text/plain"),
    })
    assert upload.status_code == 404 and upload.json()["detail"] == "That project could not be found. It may have been deleted."
    assert len(indexed) == 1 and cleaned == indexed
    assert not list(settings.UPLOAD_DIR.iterdir())
    assert (await auth_client.get("/api/files", params={"q": "uncommitted-fixture.txt"})).json()["files"] == []


@pytest.mark.asyncio
async def test_chat_history_search_and_rename(auth_client):
    from datetime import datetime

    from backend.models import Chat, Message
    from sqlalchemy import insert

    async with AsyncSessionLocal() as db:
        db.add_all([
            Chat(id="000000000081", title="Old matching conversation", model="ollama::test-model",
                 updated_at=datetime(2020, 1, 1)),
            Chat(id="000000000082", title="Recent alternate conversation", model="ollama::test-model"),
        ])
        await db.flush()
        db.add_all([
            Message(chat_id="000000000081", role="assistant", content="Historical outcome is 100% complete.",
                    citations_json='["legacy citation", {"source_id":"source-81","url":"https://example.com/outcome"}]'),
            Message(chat_id="000000000082", role="user", content="A different 1000 complete entries.",
                    citations_json='malformed legacy content'),
        ])
        await db.execute(insert(Chat), [{"title": f"Recent chat {i}"} for i in range(101)])
        await db.commit()
    recent = (await auth_client.get("/api/chats")).json()
    assert len(recent) == 100 and all(chat["id"] != "000000000081" for chat in recent)
    matches = (await auth_client.get("/api/chats", params={"q": "100% COMPLETE"})).json()
    assert [chat["id"] for chat in matches] == ["000000000081"]
    renamed = await auth_client.patch("/api/chats/000000000081", json={"title": "  Renamed history entry  "})
    assert renamed.json() == {"title": "Renamed history entry"}
    assert [chat["id"] for chat in (await auth_client.get("/api/chats", params={"q": "Renamed history"})).json()] == [
        "000000000081",
    ]
    invalid = await auth_client.patch("/api/chats/000000000081", json={"title": "  "})
    assert invalid.status_code == 422
    archive_path = "/api/chats/000000000081/archive"
    archived = await auth_client.put(archive_path, json={"archived": True})
    assert archived.status_code == 200 and archived.json()["archived_at"]
    duplicate = await auth_client.put(archive_path, json={"archived": True})
    assert duplicate.json() == archived.json()
    assert (await auth_client.get("/api/chats", params={"q": "100% complete"})).json() == []
    archived_matches = (await auth_client.get("/api/chats", params={"q": "100% complete", "archived": True})).json()
    assert [chat["id"] for chat in archived_matches] == ["000000000081"]
    restored = await auth_client.put(archive_path, json={"archived": False})
    assert restored.json() == {"archived_at": None}
    assert (await auth_client.get("/api/chats/000000000081")).json()["messages"][0]["content"].endswith("100% complete.")
    grouped = await auth_client.patch("/api/chats/000000000081", json={"group_name": "  Project Alpha  "})
    assert grouped.json() == {"group_name": "Project Alpha"}
    group_matches = (await auth_client.get("/api/chats", params={"group_name": "Project Alpha"})).json()
    assert [chat["id"] for chat in group_matches] == ["000000000081"]
    dated = (await auth_client.get("/api/chats", params={
        "model": "ollama::test-model", "updated_since": "2020-01-01", "updated_through": "2020-01-01",
    })).json()
    assert [chat["id"] for chat in dated] == ["000000000081"]
    bad_dates = await auth_client.get("/api/chats", params={"updated_since": "2026-11-13", "updated_through": "2020-01-01"})
    assert bad_dates.status_code == 422
    cleared = await auth_client.patch("/api/chats/000000000081", json={"group_name": None})
    assert cleared.json() == {"group_name": None}
    old_messages = (await auth_client.get("/api/chats/000000000081")).json()["messages"]
    label_path = f"/api/messages/{old_messages[0]['id']}/labels"
    labels = await auth_client.put(label_path, json={
        "pinned": True, "favorite": True, "tags": [" milestone ", "milestone", "alpha"],
    })
    assert labels.json() == {"pinned": True, "favorite": True, "tags": ["milestone", "alpha"]}
    tagged = (await auth_client.get("/api/chats", params={"tag": "MILESTONE"})).json()
    assert [chat["id"] for chat in tagged] == ["000000000081"]
    reloaded = (await auth_client.get("/api/chats/000000000081")).json()
    assert reloaded["messages"][0]["labels"] == labels.json()
    assert (await auth_client.get("/api/chats", params={"tag": "mile"})).json() == []
    for source in ("source-81", "https://example.com/outcome"):
        cited = (await auth_client.get("/api/chats", params={"source": source, "tag": "milestone"})).json()
        assert [chat["id"] for chat in cited] == ["000000000081"]
    assert (await auth_client.get("/api/chats", params={"source": "source-8"})).json() == []


@pytest.mark.asyncio
async def test_chat_history_pages_keep_filter_scope_and_an_exact_date_boundary(auth_client):
    from datetime import datetime

    from backend.models import Chat, User
    from sqlalchemy import select, text

    ids = [f"{index:012x}" for index in range(105)]
    archived = "aaaaaaaaaaaa"
    wrong_model = "bbbbbbbbbbbb"
    foreign = "cccccccccccc"
    date = datetime(2020, 1, 1, 10)
    async with AsyncSessionLocal() as db:
        owner = await db.scalar(select(User.id).where(User.username == "tester"))
        other_user = User(username="another-history-account", password_salt="fixture", password_hash="fixture")
        db.add(other_user)
        await db.flush()
        db.add_all(Chat(id=id_, title="History fixture", owner_id=owner, model="fixture-model", updated_at=date)
                   for id_ in ids)
        db.add_all([
            Chat(id=archived, title="History fixture", owner_id=owner, model="fixture-model", archived_at=date),
            Chat(id=wrong_model, title="History fixture", owner_id=owner, model="another-model"),
            Chat(id=foreign, title="History fixture", owner_id=other_user.id, model="fixture-model"),
        ])
        await db.flush()
        await db.execute(text("UPDATE chats SET updated_at = '2020-01-01 10:00:00' WHERE updated_at < '2020-02-01'"))
        await db.commit()

    query = {"q": "history fixture", "model": "fixture-model"}
    origin = settings.ALLOWED_ORIGINS[0]
    first = await auth_client.get("/api/chats", params=query, headers={"Origin": origin})
    assert first.status_code == 200, first.text
    assert "X-Sangam-History-Cursor" in first.headers["Access-Control-Expose-Headers"]
    cursor = first.headers["X-Sangam-History-Cursor"]
    assert cursor.startswith("2020-01-01 10:00:00~")
    assert [chat["id"] for chat in first.json()] == ids[:100]
    async with AsyncSessionLocal() as db:
        await db.delete(await db.get(Chat, ids[99]))
        db.add(Chat(title="History fixture", owner_id=owner, model="fixture-model"))
        await db.commit()

    second = await auth_client.get("/api/chats", params={**query, "before": cursor})
    assert second.status_code == 200, second.text
    assert [chat["id"] for chat in second.json()] == ids[100:]
    assert "X-Sangam-History-Cursor" not in second.headers
    assert (await auth_client.get("/api/chats", params={**query, "before": "malformed"})).status_code == 422
    archive = await auth_client.get("/api/chats", params={**query, "archived": True})
    assert [chat["id"] for chat in archive.json()] == [archived]


@pytest.mark.asyncio
async def test_existing_chat_table_accepts_new_nullable_instructions(tmp_path):
    from backend.database import _add_missing_columns
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'migration.db').as_posix()}")
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE chats (id TEXT PRIMARY KEY, title TEXT)"))
            await conn.execute(text("INSERT INTO chats (id, title) VALUES ('old', 'Existing chat')"))
            await _add_missing_columns(conn)
            await _add_missing_columns(conn)
            row = (await conn.execute(text(
                "SELECT title, instructions, archived_at, group_name, use_saved_memory FROM chats WHERE id = 'old'"
            ))).one()
            assert tuple(row) == ("Existing chat", None, None, None, True)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_message_history_index_upgrades_existing_sqlite_database(monkeypatch, tmp_path):
    from backend import database
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE messages (id TEXT PRIMARY KEY, chat_id TEXT, created_at DATETIME)"))
            await conn.execute(text("INSERT INTO messages VALUES ('m1', 'c1', '2026-01-01')"))
            await conn.execute(text("CREATE TABLE projects (id TEXT PRIMARY KEY, user_id TEXT, name TEXT, instructions TEXT)"))
            await conn.execute(text("INSERT INTO projects VALUES ('p1', 'owner', 'Legacy project', NULL)"))
            await conn.execute(text("CREATE TABLE project_documents (project_id TEXT, artifact_id TEXT)"))
            await conn.execute(text("INSERT INTO project_documents VALUES ('p1', 'document')"))
            await conn.execute(text("CREATE TABLE uploaded_files (id TEXT PRIMARY KEY, filename TEXT)"))
            await conn.execute(text("INSERT INTO uploaded_files VALUES ('legacy', 'preserved.txt')"))
        monkeypatch.setattr(database, "engine", engine)
        await database.init_db()
        await database.init_db()
        async with engine.connect() as conn:
            columns = await conn.execute(text("PRAGMA index_info(ix_messages_chat_history)"))
            # P13-PERF covering index: (chat_id, created_at, id).
            assert [row[2] for row in columns] == ["chat_id", "created_at", "id"]
            assert await conn.scalar(text("SELECT id FROM messages WHERE chat_id = 'c1'")) == "m1"
            uploaded = await conn.execute(text("SELECT filename, owner_id, deletion_pending FROM uploaded_files WHERE id = 'legacy'"))
            assert tuple(uploaded.one()) == ("preserved.txt", None, False)
            added_tables = {
                "chat_generated_media", "chat_media_references", "chat_reply_origins",
                "chat_turn_failures", "saved_chat_code",
            }
            stored_tables = set((await conn.scalars(text("SELECT name FROM sqlite_master WHERE type = 'table'"))).all())
            assert added_tables <= stored_tables
            assert await conn.scalar(text("SELECT id FROM projects WHERE archived_at IS NULL")) == "p1"
            project = await conn.execute(text(
                "SELECT default_model, allow_model_tools, memory, use_conversation_memory FROM projects WHERE id='p1'"
            ))
            assert tuple(project.one()) == (None, 1, None, 0)
            link = await conn.execute(text(
                "SELECT artifact_id, source_priority, source_trusted FROM project_documents WHERE project_id='p1'"
            ))
            assert tuple(link.one()) == ("document", "normal", 0)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_saved_chat_instructions_are_scoped_and_conflict_safe(auth_client, monkeypatch):
    from types import SimpleNamespace

    from backend import llm
    from backend.api_routes import chat_stream_routes
    from backend.response_events import ResponseEventBuilder

    model = "ollama::test-model"
    first = (await auth_client.post("/api/chats", json={"model": model})).json()
    second = (await auth_client.post("/api/chats", json={"model": model})).json()
    path = f"/api/chats/{first['id']}/instructions"
    instructions = "Explain tradeoffs in tables."
    assert (await auth_client.get(path)).json() == {
        "instructions": None, "use_saved_memory": True, "archive_retention_days": None,
    }
    assert (await auth_client.get("/api/chats/missing/instructions")).status_code == 404
    saved = await auth_client.put(path, json={"instructions": instructions, "expected_instructions": None})
    assert saved.json() == {"instructions": instructions}
    stale = await auth_client.put(path, json={"instructions": "Discard newer work", "expected_instructions": None})
    assert stale.status_code == 409
    assert (await auth_client.get(path)).json() == {
        "instructions": instructions, "use_saved_memory": True, "archive_retention_days": None,
    }
    assert (await auth_client.get(f"/api/chats/{first['id']}")).json()["instructions"] == instructions
    assert (await auth_client.get(f"/api/chats/{second['id']}")).json()["instructions"] is None
    change = {"instructions": instructions, "expected_instructions": instructions, "use_saved_memory": False}
    assert (await auth_client.put(path, json=change)).status_code == 422
    changed = await auth_client.put(path, json={**change, "expected_use_saved_memory": True})
    assert changed.json() == {"instructions": instructions, "use_saved_memory": False}
    stale = await auth_client.put(path, json={**change, "use_saved_memory": True, "expected_use_saved_memory": True})
    assert stale.status_code == 409

    prompts = []

    async def stream_fixture(**request):
        prompts.append(request["messages"])
        builder = ResponseEventBuilder("ollama", model, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Test reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    saved_memory = "Fixture long-term memory context"
    recall = AsyncMock(return_value=([SimpleNamespace(id="fixture", content=saved_memory, kind="fact")], {}))
    monkeypatch.setattr(chat_stream_routes, "recall_with_status", recall)
    observations = AsyncMock(return_value=("Fixture observation context", []))
    monkeypatch.setattr("backend.memory.observations.observation_context_block", observations)
    extraction = []
    monkeypatch.setattr(chat_stream_routes, "extract_from_turn_background", lambda *_, **kw: extraction.append(kw))
    monkeypatch.setattr(chat_stream_routes, "extract_from_turn_llm_background", lambda *_, **kw: extraction.append(kw))
    body = {"model": model, "messages": [{"role": "user", "content": "Summarize the project requirements in plain language."}]}
    for chat_id in (first["id"], second["id"]):
        response = await auth_client.post("/api/chat/stream", json={**body, "chat_id": chat_id})
        assert (None, "[DONE]") in _sse_frames(response.text), response.text
    assert any(message["role"] == "system" and instructions in message["content"] for message in prompts[0])
    assert all(instructions not in message["content"] for message in prompts[1])
    assert all(saved_memory not in message["content"] and "Fixture observation context" not in message["content"]
               for message in prompts[0])
    assert any(saved_memory in message["content"] for message in prompts[1])
    assert any("Fixture observation context" in message["content"] for message in prompts[1])
    assert recall.await_count == observations.await_count == 1
    assert first["id"] in recall.await_args.kwargs["exclude_chat_ids"]
    assert [item["chat_id"] for item in extraction] == [second["id"], second["id"]]

    first_chat = (await auth_client.get(f"/api/chats/{first['id']}")).json()
    branch = await auth_client.post(f"/api/chats/{first['id']}/branches", json={
        "model": model, "message_id": first_chat["messages"][-1]["id"],
    })
    assert branch.status_code == 201, branch.text
    branch_chat = (await auth_client.get(f"/api/chats/{branch.json()['id']}")).json()
    assert branch_chat["instructions"] == instructions
    assert branch_chat["use_saved_memory"] is False

    cleared = await auth_client.put(path, json={"instructions": "  ", "expected_instructions": instructions})
    assert cleared.json() == {"instructions": None}
    assert (await auth_client.get(path)).json()["use_saved_memory"] is False


@pytest.mark.asyncio
async def test_new_chats_respect_account_default_and_request_opt_out(auth_client, monkeypatch):
    from backend import llm
    from backend.api_routes import chat_stream_routes
    from backend.response_events import ResponseEventBuilder

    model = "ollama::test-model"
    body = {"model": model, "messages": [{"role": "user", "content": "Explain the key design requirements."}]}
    recall = AsyncMock(return_value=([], {}))
    monkeypatch.setattr(chat_stream_routes, "recall_with_status", recall)

    async def fixture(**request):
        builder = ResponseEventBuilder("ollama", model, request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", fixture)
    default_chat = (await auth_client.post("/api/chats", json={"model": model})).json()
    assert default_chat["use_saved_memory"] is True
    refused = await auth_client.post("/api/chat/stream", json={
        **body, "chat_id": default_chat["id"], "disable_saved_memory": True,
    })
    assert refused.status_code == 422

    restricted = await auth_client.post("/api/chat/stream", json={**body, "disable_saved_memory": True})
    events = _sse_frames(restricted.text)
    assert ("chat_saved_memory", "false") in events
    assert (None, "[DONE]") in events

    preferences = {"settings": {"newChatUsesSavedMemory": False}}
    assert (await auth_client.put("/api/user/settings", json=preferences)).status_code == 200
    account_default = await auth_client.post("/api/chat/stream", json=body)
    events = _sse_frames(account_default.text)
    assert ("chat_saved_memory", "false") in events
    assert (None, "[DONE]") in events
    chat_id = next(data for event, data in events if event == "chat_id")
    assert (await auth_client.get(f"/api/chats/{chat_id}")).json()["use_saved_memory"] is False
    created = await auth_client.post("/api/chats", json={"model": model, "disable_saved_memory": False})
    assert created.json()["use_saved_memory"] is False
    assert (await auth_client.get(f"/api/chats/{default_chat['id']}")).json()["use_saved_memory"] is True
    recall.assert_not_awaited()


@pytest.mark.asyncio
async def test_archive_retention_review_respects_scope_dates_and_overrides(auth_client):
    from datetime import UTC, datetime, timedelta

    from backend.models import Chat, Message, Project, User
    from sqlalchemy import select

    project = await auth_client.post("/api/projects", json={"name": "Review project", "archive_retention_days": 10})
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    assert project.json()["archive_retention_days"] == 10
    retained = await auth_client.put(f"/api/projects/{project_id}", json={"name": "Review project updated"})
    assert retained.json()["archive_retention_days"] == 10
    invalid = await auth_client.put(f"/api/projects/{project_id}", json={"name": "Invalid", "archive_retention_days": 0})
    assert invalid.status_code == 422

    now = datetime.now(UTC)
    async with AsyncSessionLocal() as db:
        other = User(username="outside-retention-fixture", password_salt="00", password_hash="fixture")
        db.add(other)
        await db.flush()
        private = Project(user_id=other.id, name="Other account project", archive_retention_days=1)
        db.add(private)
        await db.flush()
        fixtures = [
            ("000000001011", "Old inherited", project_id, 12, None),
            ("000000001012", "New inherited", project_id, 4, None),
            ("000000001013", "Kept indefinitely", project_id, 30, 0),
            ("000000001014", "Due override", project_id, 5, 2),
            ("000000001015", "Longer override", project_id, 12, 30),
            ("000000001016", "Active override", project_id, None, 2),
            ("000000001017", "Standalone due", None, 3, 1),
            ("000000001018", "Other account entry", private.id, 50, None),
        ]
        db.add_all([Chat(id=chat_id, title=title, project_id=pid, model="ollama::test-model",
                         archived_at=now - timedelta(days=age) if age is not None else None,
                         archive_retention_days=days) for chat_id, title, pid, age, days in fixtures])
        await db.flush()
        db.add(Message(chat_id=fixtures[0][0], role="user", content="Conversation content fixture"))
        await db.commit()

    review = await auth_client.get("/api/privacy/archive-review")
    assert review.status_code == 200, review.text
    assert review.headers["cache-control"] == "no-store"
    rows = review.json()["conversations"]
    assert [row["title"] for row in rows] == ["Old inherited", "Due override", "Standalone due"]
    assert rows[0]["project_name"] == "Review project updated"
    assert rows[0]["review_at"].endswith("+00:00")
    assert not review.json()["more"]
    assert "Conversation content fixture" not in review.text
    assert (await auth_client.get(f"/api/chats/{fixtures[0][0]}")).status_code == 200

    path = f"/api/chats/{fixtures[1][0]}/instructions"
    change = {"instructions": None, "expected_instructions": None,
              "archive_retention_days": 2, "expected_archive_retention_days": None}
    updated = await auth_client.put(path, json=change)
    assert updated.json()["archive_retention_days"] == 2
    stale = await auth_client.put(path, json={**change, "archive_retention_days": 0})
    assert stale.status_code == 409
    assert (await auth_client.put(path, json={**change, "expected_archive_retention_days": 2,
                                               "archive_retention_days": None})).status_code == 200
    assert (await auth_client.get(path)).json()["archive_retention_days"] is None
    assert (await auth_client.get(f"/api/chats/{fixtures[-1][0]}/instructions")).status_code == 404

    snapshot = await auth_client.get(f"/api/projects/{project_id}/export", params={"include_source_text": True})
    assert snapshot.json()["project"]["archive_retention_days"] == 10
    copied = await auth_client.post("/api/projects/import", json=snapshot.json())
    assert copied.status_code == 201, copied.text
    copied_id = copied.json()["project"]["id"]
    restored = (await auth_client.get(f"/api/projects/{copied_id}/export", params={"include_source_text": True})).json()
    assert restored["project"]["archive_retention_days"] == 10
    assert next(chat for chat in restored["conversations"] if chat["title"] == "Kept indefinitely")["archive_retention_days"] == 0
    async with AsyncSessionLocal() as db:
        assert await db.scalar(select(Message.content).where(Message.chat_id == fixtures[0][0])) == "Conversation content fixture"


@pytest.mark.asyncio
async def test_project_chat_access_is_scoped_across_workspaces(auth_client):
    from backend.models import Chat, Message, Project, User

    own = await auth_client.post("/api/projects", json={"name": "My workspace"})
    assert own.status_code == 201
    own_id = own.json()["id"]
    visible = "000000001021"
    private = "000000001022"
    reply_id = "000000001023"
    model = "ollama::test-model"
    async with AsyncSessionLocal() as db:
        other = User(username="other-workspace-fixture", password_salt="00", password_hash="fixture")
        db.add(other)
        await db.flush()
        project = Project(user_id=other.id, name="Another workspace")
        db.add(project)
        await db.flush()
        db.add_all([
            Chat(id=visible, title="Search fixture visible", project_id=own_id, model=model),
            Chat(id=private, title="Search fixture restricted", project_id=project.id, model=model),
        ])
        await db.flush()
        db.add_all([
            Message(chat_id=visible, role="user", content="Transcript phrase 100% complete"),
            Message(id=reply_id, chat_id=private, role="assistant", content="Transcript phrase 100% restricted"),
        ])
        await db.commit()

    response = await auth_client.get("/api/chats", params={"q": "search fixture"})
    assert response.status_code == 200
    assert [chat["id"] for chat in response.json()] == [visible]
    search = await auth_client.get("/api/knowledge/search", params={"q": "search fixture"})
    assert search.status_code == 200
    assert [item["id"] for item in search.json()["results"] if item["type"] == "chat"] == [visible]
    content_search = await auth_client.get("/api/knowledge/search", params={"q": "Transcript phrase 100%"})
    assert [item["id"] for item in content_search.json()["results"] if item["type"] == "chat"] == [visible]
    graph = await auth_client.get("/api/knowledge/graph")
    assert graph.status_code == 200 and private not in graph.text
    assert (await auth_client.get(f"/api/chats/{visible}")).status_code == 200

    notebook = await auth_client.post("/api/notebooks", json={"name": "My notebook"})
    assert notebook.status_code == 201
    nb_path = f"/api/notebooks/{notebook.json()['id']}"
    chat_path = f"/api/chats/{private}"
    calls = [
        ("GET", chat_path, None),
        ("GET", f"{chat_path}/summary", None),
        ("GET", f"{chat_path}/export", None),
        ("PATCH", chat_path, {"title": "Changed"}),
        ("PUT", f"{chat_path}/archive", {"archived": True}),
        ("POST", f"{chat_path}/branches", {"model": model, "message_id": reply_id}),
        ("POST", f"{chat_path}/messages", {"messages": [{"role": "user", "content": "Extra message"}]}),
        ("POST", "/api/chat/stream", {"model": model, "chat_id": private,
                                     "messages": [{"role": "user", "content": "Follow-up"}]}),
        ("PUT", f"/api/messages/{reply_id}/labels", {"pinned": True}),
        ("POST", f"/api/messages/{reply_id}/feedback", {"value": "up"}),
        ("PUT", f"/api/projects/{own_id}/chats/{private}", {"include": True}),
        ("POST", f"{nb_path}/sources", {"kind": "chat", "ref": private}),
        ("POST", f"{nb_path}/notes/from-chat", {"chat_id": private, "message_id": reply_id}),
        # DELETE is not in this list: the legacy-chat delete split
        # (SG-0094/SG-0147) gates DELETE on the chat's effective
        # owner, not visibility — and D-STAB7-4 makes a chat
        # effectively owned by another account answer 404, like the
        # visibility-gated routes. Asserted below.
    ]
    for method, path, body in calls:
        response = await auth_client.request(method, path, json=body)
        assert response.status_code == 404, (method, path, response.text)

    response = await auth_client.request("DELETE", chat_path)
    assert response.status_code == 404, ("DELETE", chat_path, response.text)
    assert response.json()["detail"] == "That chat could not be found. It may have been deleted."

    async with AsyncSessionLocal() as db:
        saved = await db.get(Chat, private)
        assert saved.title == "Search fixture restricted" and saved.archived_at is None
        reply = await db.get(Message, reply_id)
        assert reply.feedback is None and reply.labels_json is None


@pytest.mark.asyncio
async def test_edit_branch_copies_only_the_prefix_and_edited_prompt(auth_client):
    from datetime import UTC, datetime, timedelta

    from backend.models import Chat, Message

    source_id = "000000000011"
    content = ["First question", "First answer", "Second question", "Second answer"]
    ids = [f"{number:012d}" for number in range(12, 16)]
    created_at = datetime.now(UTC) - timedelta(minutes=1)
    async with AsyncSessionLocal() as db:
        db.add(Chat(id=source_id, title="Branch source"))
        await db.flush()
        for index, (message_id, text) in enumerate(zip(ids, content, strict=True)):
            db.add(Message(
                id=message_id, chat_id=source_id, role="assistant" if index % 2 else "user",
                content=text, created_at=created_at + timedelta(seconds=index),
                file_ids="000000000016" if index == 2 else None,
            ))
        await db.commit()

    path = f"/api/chats/{source_id}/branches"
    body = {"message_id": ids[2], "content": "Edited second question", "model": "ollama::test-model"}
    rejected = await auth_client.post(path, json={**body, "message_id": ids[1]})
    assert rejected.status_code == 409
    created = await auth_client.post(path, json=body)
    assert created.status_code == 201, created.text
    assert created.json()["file_ids"] == ["000000000016"]
    branch_id = created.json()["id"]
    assert branch_id != source_id
    branch = (await auth_client.get(f"/api/chats/{branch_id}")).json()
    assert [message["content"] for message in branch["messages"]] == [
        "First question", "First answer", "Edited second question",
    ]
    assert not {message["id"] for message in branch["messages"]}.intersection(ids)
    original = (await auth_client.get(f"/api/chats/{source_id}")).json()
    assert [message["content"] for message in original["messages"]] == content
    fork = await auth_client.post(path, json={"message_id": ids[1], "model": "ollama::test-model"})
    assert fork.status_code == 201, fork.text
    forked_chat = (await auth_client.get(f"/api/chats/{fork.json()['id']}")).json()
    assert [message["content"] for message in forked_chat["messages"]] == content[:2]
