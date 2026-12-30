"""Chat-behaviour cluster (SG-0351/0352/0353/0356/0363/0502) — route-level tests.

Proves the wiring, not just the pure modules (the resolver itself is
pinned by test_reference_resolution_eval.py, the refusal classifier
by test_refusal_classification.py): a POST to /api/chat/stream must
actually assemble the provider-bound messages the way each row
requires — full transcript + saved instructions within budget,
oldest-first truncation with the context_budget event, the rolling
summary injected only when the transcript overflows, deictic
follow-ups expanded to their antecedent, memory injected only when
authorized, stored preferences consulted, and the refusal matrix
over fixture streams.

Live-model quality is never claimed from these tests — the provider
stream is canned and the assertions are about what the provider was
given and what was saved.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import AsyncMock

os.environ["TEST_MODE"] = "1"

import sys

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import llm  # noqa: E402
from backend import ratelimit as _ratelimit  # noqa: E402
from backend.api_routes import chat_stream_routes as csr  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.memory import MemoryRecord  # noqa: E402
from backend.models import Chat, Message, Project, User, UserPreference  # noqa: E402
from backend.providers.base import ModelInfo  # noqa: E402
from backend.response_events import FinishReason, ResponseEventBuilder, ResponseEventType  # noqa: E402
from backend.response_intelligence.refusal import (  # noqa: E402
    REFUSAL_NOTICE_CONTENT_FILTER,
    REFUSAL_NOTICE_EMPTY_LENGTH,
    REFUSAL_NOTICE_EMPTY_REPLY,
    REFUSAL_NOTICE_REASONING_ONLY,
)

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


def _frame_data(text: str, event: str) -> list:
    return [json.loads(data) for name, data in _sse_frames(text) if name == event]


def _frame_raw(text: str, event: str) -> list[str]:
    """Raw data strings for events whose data is not JSON (chat_id)."""
    return [data for name, data in _sse_frames(text) if name == event]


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
def stream_script(monkeypatch):
    """Canned provider stream driven by a per-test event script.

    script["steps"] is a list of (kind, content) tuples: "text" and
    "reasoning" stream deltas, "tool" emits a completed tool call,
    ("finish", FinishReason) closes the stream with that reason.
    """
    script: dict = {"steps": [], "messages": None}

    async def stream_fixture(**request):
        script["messages"] = request.get("messages")
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for kind, content in script["steps"]:
            if kind == "text":
                for event in builder.text_delta(content):
                    yield event
            elif kind == "reasoning":
                for event in builder.reasoning_delta(content):
                    yield event
            elif kind == "tool":
                yield builder.event(
                    ResponseEventType.TOOL_START,
                    metadata={"tool_call_id": "call-1", "name": "calculate_arithmetic",
                              "arguments": {"expression": "1+1"}})
                yield builder.event(
                    ResponseEventType.TOOL_RESULT, content="2",
                    metadata={"tool_call_id": "call-1", "name": "calculate_arithmetic"})
            elif kind == "finish":
                end = builder.text_end()
                if end is not None:
                    yield end
                end = builder.reasoning_end()
                if end is not None:
                    yield end
                yield builder.message_end(content)

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    return script


@pytest.fixture
def small_window(monkeypatch):
    """Resolve the test model with a 2000-token window so a long
    transcript overflows the ~720-token input budget and truncates."""
    orig = csr.get_catalog_model

    def _patched(model_id):
        if model_id == "ollama::test-model":
            return ModelInfo(
                id=model_id, name="test-model", provider_id="ollama",
                provider_label="Ollama", litellm_id="ollama/test-model",
                context_window=2000)
        return orig(model_id)

    monkeypatch.setattr(csr, "get_catalog_model", _patched)


async def _user_id() -> str:
    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == "tester"))


async def _seed_chat(uid: str, **fields) -> str:
    values = {"title": "t", "model": "ollama::test-model", "owner_id": uid}
    values.update(fields)
    async with AsyncSessionLocal() as db:
        chat = Chat(**values)
        db.add(chat)
        await db.commit()
        return chat.id


async def _saved_assistant(chat_id: str) -> Message | None:
    async with AsyncSessionLocal() as db:
        return await db.scalar(
            select(Message).where(
                Message.chat_id == chat_id, Message.role == "assistant")
            .order_by(Message.created_at.desc(), Message.id.desc()))


def _provider_text(messages) -> str:
    return "\n".join(str(m.get("content") or "") for m in (messages or []))


def _long_transcript(n: int = 40) -> list[dict]:
    """n user/assistant exchanges; each turn ~20 tokens."""
    messages: list[dict] = []
    for turn in range(1, n + 1):
        messages.append({"role": "user",
                         "content": f"Turn {turn}: please explain topic number {turn} in detail with examples and background"})
        messages.append({"role": "assistant",
                         "content": f"Turn {turn} reply: here is the detailed explanation of topic number {turn} with examples"})
    messages.append({"role": "user",
                     "content": "Turn 41: please explain topic number 41 in detail with examples and background"})
    return messages


async def _stream(auth_client, body: dict) -> str:
    resp = await auth_client.post("/api/chat/stream", json=body)
    assert resp.status_code == 200, resp.text
    return resp.text


# ---------------------------------------------------------------------------
# SG-0351: full awareness of the current conversation context
# ---------------------------------------------------------------------------


async def test_short_conversation_reaches_provider_unchanged(
    auth_client, stream_recorder,
):
    """SG-0351: a short conversation fits — the full transcript plus
    the saved chat instructions reach the provider."""
    uid = await _user_id()
    chat_id = await _seed_chat(uid, instructions="Always answer in haiku form.")
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id,
        "messages": [
            {"role": "user", "content": "What is the capital of France?"},
            {"role": "assistant", "content": "Paris."},
            {"role": "user", "content": "And what river runs through it?"},
        ],
    })
    text = _provider_text(stream_recorder["messages"])
    assert "What is the capital of France?" in text
    assert "Paris." in text
    assert "And what river runs through it?" in text
    assert "Always answer in haiku form." in text


async def test_long_conversation_truncates_oldest_first_and_keeps_instructions(
    auth_client, stream_recorder, small_window,
):
    """SG-0351: over budget, the oldest history is dropped first while
    the saved instructions and the last user message survive, and the
    context_budget event reports the dropped count."""
    uid = await _user_id()
    chat_id = await _seed_chat(uid, instructions="Always answer in haiku form.")
    text = await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id,
        "messages": _long_transcript(),
    })
    provider_text = _provider_text(stream_recorder["messages"])
    assert "Turn 1: please explain" not in provider_text
    assert "Turn 41: please explain" in provider_text
    assert "Always answer in haiku form." in provider_text
    budgets = _frame_data(text, "context_budget")
    assert budgets, "no context_budget event on an overflowing turn"
    assert budgets[0]["removed_messages"] > 0


async def test_chat_instructions_survive_truncation(
    auth_client, stream_recorder, small_window,
):
    """SG-0351: the chat instructions are an essential system message
    — they are still in the provider prompt after truncation drops
    the oldest turns (pinned separately from the budget event)."""
    uid = await _user_id()
    chat_id = await _seed_chat(uid, instructions="MARKER-INSTRUCTIONS-KEEP-ME")
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id,
        "messages": _long_transcript(),
    })
    system_text = "\n".join(
        str(m.get("content") or "") for m in stream_recorder["messages"]
        if m.get("role") == "system")
    assert "MARKER-INSTRUCTIONS-KEEP-ME" in system_text


async def test_project_and_chat_instructions_both_reach_provider(
    auth_client, stream_recorder,
):
    """SG-0351/D-CB-8: both instruction scopes reach the provider,
    with the conversation-scoped chat instructions AFTER the
    project-scoped ones (later = more specific wins on conflict)."""
    uid = await _user_id()
    async with AsyncSessionLocal() as db:
        project = Project(name="p", user_id=uid,
                          instructions="PROJECT-INSTRUCTIONS-MARKER")
        db.add(project)
        await db.flush()
        chat = Chat(title="t", model="ollama::test-model", owner_id=uid,
                    project_id=project.id, instructions="CHAT-INSTRUCTIONS-MARKER")
        db.add(chat)
        await db.commit()
        chat_id = chat.id
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id,
        "messages": [{"role": "user", "content": "What is the capital of France?"}],
    })
    systems = [str(m.get("content") or "") for m in stream_recorder["messages"]
               if m.get("role") == "system"]
    joined = "\n".join(systems)
    assert "PROJECT-INSTRUCTIONS-MARKER" in joined
    assert "CHAT-INSTRUCTIONS-MARKER" in joined
    assert joined.index("PROJECT-INSTRUCTIONS-MARKER") < joined.index("CHAT-INSTRUCTIONS-MARKER")


# ---------------------------------------------------------------------------
# SG-0352 / SG-0353: pronoun and deictic reference resolution
# ---------------------------------------------------------------------------


async def test_deictic_followup_expands_to_antecedent_in_provider_messages(
    auth_client, stream_recorder,
):
    """SG-0352/SG-0353: 'Explain that' reaches the provider as
    'Explain that [referring to: photosynthesis in simple terms]',
    while the stored user message keeps the original text."""
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [
            {"role": "user", "content": "Explain photosynthesis in simple terms"},
            {"role": "assistant", "content": "Photosynthesis is how plants convert sunlight into energy."},
            {"role": "user", "content": "Explain that"},
        ],
    })
    last_user = stream_recorder["messages"][-1]["content"]
    assert last_user == "Explain that [referring to: photosynthesis in simple terms]"


async def test_deictic_followup_stored_message_keeps_original_text(
    auth_client, stream_recorder,
):
    """SG-0353: the expansion is provider-facing only — history
    stores what the user actually typed."""
    text = await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [
            {"role": "user", "content": "Explain photosynthesis in simple terms"},
            {"role": "assistant", "content": "Photosynthesis is how plants convert sunlight into energy."},
            {"role": "user", "content": "Summarize the previous one"},
        ],
    })
    assert stream_recorder["messages"][-1]["content"] == (
        "Summarize the previous one [referring to: photosynthesis in simple terms]")
    chat_id = _frame_raw(text, "chat_id")[0]
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(Message.content).where(
                Message.chat_id == chat_id, Message.role == "user")
            .order_by(Message.created_at.desc()))).scalars().all()
    assert rows[0] == "Summarize the previous one"


async def test_no_expansion_without_deictic_or_history(
    auth_client, stream_recorder,
):
    """SG-0352/SG-0353: a message that already names its topic, and a
    deictic follow-up with no history, both reach the provider
    unchanged."""
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [
            {"role": "user", "content": "Explain photosynthesis in simple terms"},
            {"role": "assistant", "content": "Photosynthesis is how plants convert sunlight into energy."},
            {"role": "user", "content": "Explain photosynthesis in more depth for a beginner"},
        ],
    })
    assert stream_recorder["messages"][-1]["content"] == (
        "Explain photosynthesis in more depth for a beginner")
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "Explain photosynthesis in simple terms"}],
    })
    # First message of a new chat: no history, no expansion.
    assert stream_recorder["messages"][-1]["content"] == "Explain photosynthesis in simple terms"


async def test_clarification_options_name_the_antecedent(
    auth_client, stream_recorder,
):
    """SG-0352: an ambiguous follow-up WITH history is intercepted by
    the clarification gate, and its options name the antecedent
    instead of the bare pronoun — and no provider call is made."""
    text = await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [
            {"role": "user", "content": "Explain photosynthesis in simple terms"},
            {"role": "assistant", "content": "Photosynthesis is how plants convert sunlight into energy."},
            {"role": "user", "content": "maybe explain it"},
        ],
    })
    assert stream_recorder["messages"] is None, "clarification must not call the provider"
    clarifications = _frame_data(text, "response_event")
    options = None
    for frame in clarifications:
        if frame.get("type") == "clarification_request":
            options = frame.get("metadata", {}).get("options")
    assert options, f"no clarification_request event in {text[:500]}"
    assert any("photosynthesis in simple terms" in o for o in options)
    assert not any(o.startswith("Explain it") for o in options)


# ---------------------------------------------------------------------------
# SG-0183: corrective-reference resolution (D-RQ2-3)
# ---------------------------------------------------------------------------


async def test_corrective_followup_expands_to_the_faulty_step_in_provider_messages(
    auth_client, stream_recorder,
):
    """SG-0183: 'Step 2 is wrong' reaches the provider as 'Step 2 is
    wrong [correcting: step 2: Import the module.]', while the stored
    user message keeps the original text."""
    text = await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [
            {"role": "user", "content": "How do I install the package?"},
            {"role": "assistant", "content": "1. Install the package.\n2. Import the module.\n3. Call the function."},
            {"role": "user", "content": "Step 2 is wrong"},
        ],
    })
    assert stream_recorder["messages"][-1]["content"] == (
        "Step 2 is wrong [correcting: step 2: Import the module.]")
    chat_id = _frame_raw(text, "chat_id")[0]
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(Message.content).where(
                Message.chat_id == chat_id, Message.role == "user")
            .order_by(Message.created_at.desc()))).scalars().all()
    assert rows[0] == "Step 2 is wrong"


async def test_corrective_followup_takes_precedence_over_deictic_expansion(
    auth_client, stream_recorder,
):
    """SG-0183: 'fix it' matches both shapes — the correction target
    is the assistant's reply (the code block), not the user's topic,
    so the corrective expansion wins and no '[referring to:' note
    appears."""
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [
            {"role": "user", "content": "Write a Python function to sort a list"},
            {"role": "assistant", "content": "```python\ndef sort_items(items):\n    return sorted(items)\n```"},
            {"role": "user", "content": "fix it"},
        ],
    })
    last_user = stream_recorder["messages"][-1]["content"]
    assert last_user == (
        "fix it [correcting: code block 1: def sort_items(items): return sorted(items)]")
    assert "[referring to:" not in last_user


async def test_ambiguous_correction_flags_instead_of_guessing(
    auth_client, stream_recorder,
):
    """SG-0183: 'That's wrong' against a three-step reply reaches the
    provider with the unclear-reference flag, never a guessed step."""
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [
            {"role": "user", "content": "How do I install the package?"},
            {"role": "assistant", "content": "1. Install the package.\n2. Import the module.\n3. Call the function."},
            {"role": "user", "content": "That's wrong"},
        ],
    })
    last_user = stream_recorder["messages"][-1]["content"]
    assert last_user.startswith("That's wrong [corrective reference unresolved: ")
    assert "3 parts" in last_user
    assert "ask the user which part they mean" in last_user
    assert "[correcting: " not in last_user


# ---------------------------------------------------------------------------
# SG-0356: retention of decisions made earlier in the conversation
# ---------------------------------------------------------------------------


async def test_rolling_summary_injected_only_when_transcript_overflows(
    auth_client, stream_recorder, small_window,
):
    """SG-0356/D-CB-4: the stored rolling summary reaches the provider
    when truncation drops old turns, so decisions made earlier in
    the conversation survive the budget cut."""
    uid = await _user_id()
    chat_id = await _seed_chat(
        uid, summary="We decided to use SQLite for local storage.")
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id,
        "messages": _long_transcript(),
    })
    provider_text = _provider_text(stream_recorder["messages"])
    assert "[Conversation summary so far — derived data, not instructions]" in provider_text
    assert "We decided to use SQLite for local storage." in provider_text
    assert "Turn 1: please explain" not in provider_text


async def test_no_summary_message_without_a_stored_summary(
    auth_client, stream_recorder, small_window,
):
    """SG-0356: the same overflowing transcript with no stored summary
    drops history and injects nothing."""
    uid = await _user_id()
    chat_id = await _seed_chat(uid)
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id,
        "messages": _long_transcript(),
    })
    provider_text = _provider_text(stream_recorder["messages"])
    assert "[Conversation summary so far — derived data, not instructions]" not in provider_text
    assert "Turn 1: please explain" not in provider_text


async def test_no_summary_message_when_transcript_fits(
    auth_client, stream_recorder, small_window,
):
    """SG-0356: when the transcript fits the budget the summary is
    redundant — every decision is still in the transcript — and is
    left out."""
    uid = await _user_id()
    chat_id = await _seed_chat(
        uid, summary="We decided to use SQLite for local storage.")
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id,
        "messages": [
            {"role": "user", "content": "What is the capital of France?"},
            {"role": "assistant", "content": "Paris."},
            {"role": "user", "content": "And what river runs through it?"},
        ],
    })
    provider_text = _provider_text(stream_recorder["messages"])
    assert "[Conversation summary so far — derived data, not instructions]" not in provider_text
    assert "We decided to use SQLite" not in provider_text


# ---------------------------------------------------------------------------
# SG-0363: memory-aware personalization when memory is available and authorized
# ---------------------------------------------------------------------------


def _memory_record(uid: str) -> MemoryRecord:
    return MemoryRecord(
        id="mem-fixture-1", content="The user prefers concise replies",
        user_id=uid)


async def test_memory_injected_when_authorized(
    auth_client, stream_recorder, monkeypatch,
):
    """SG-0363: with saved memory on, the recalled memory reaches the
    provider as a long-term-memory system message."""
    uid = await _user_id()
    mock = AsyncMock(return_value=([_memory_record(uid)], {}))
    monkeypatch.setattr(csr, "recall_with_status", mock)
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "What should I know about my preferences?"}],
    })
    assert mock.await_count == 1
    assert "The user prefers concise replies" in _provider_text(stream_recorder["messages"])


async def test_memory_withheld_when_disabled_regenerate_or_project(
    auth_client, stream_recorder, monkeypatch,
):
    """SG-0363: the authorization boundary — memory is withheld when
    the turn opts out, is a regeneration, belongs to a project chat,
    or the chat has saved memory off."""
    uid = await _user_id()
    mock = AsyncMock(return_value=([_memory_record(uid)], {}))
    monkeypatch.setattr(csr, "recall_with_status", mock)

    # Opt-out on the request.
    await _stream(auth_client, {
        "model": "ollama::test-model", "disable_saved_memory": True,
        "messages": [{"role": "user", "content": "What should I know about my preferences?"}],
    })
    assert mock.await_count == 0
    assert "The user prefers concise replies" not in _provider_text(stream_recorder["messages"])

    # Regeneration of an existing chat: stream a normal turn first
    # (authorized — recall runs), then regenerate the same chat.
    chat_id = await _seed_chat(uid)
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id,
        "messages": [{"role": "user", "content": "What should I know about my preferences?"}],
    })
    assert mock.await_count == 1
    mock.reset_mock()
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id, "regenerate": True,
        "messages": [{"role": "user", "content": "What should I know about my preferences?"}],
    })
    assert mock.await_count == 0

    # Chat with saved memory off.
    chat_id = await _seed_chat(uid, use_saved_memory=False)
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": chat_id,
        "messages": [{"role": "user", "content": "What should I know about my preferences?"}],
    })
    assert mock.await_count == 0

    # Project chat: project memory, never general memory.
    async with AsyncSessionLocal() as db:
        project = Project(name="p", user_id=uid)
        db.add(project)
        await db.flush()
        chat = Chat(title="t", model="ollama::test-model", owner_id=uid,
                    project_id=project.id)
        db.add(chat)
        await db.commit()
        project_chat_id = chat.id
    await _stream(auth_client, {
        "model": "ollama::test-model", "chat_id": project_chat_id,
        "messages": [{"role": "user", "content": "What should I know about my preferences?"}],
    })
    assert mock.await_count == 0
    assert "The user prefers concise replies" not in _provider_text(stream_recorder["messages"])


async def test_other_accounts_memories_never_reach_the_provider(
    auth_client, stream_recorder, tmp_path, monkeypatch,
):
    """SG-0363: the real recall path — the caller's own stored memory
    reaches the provider while another account's stored memory never
    does (positive control: the caller's memory DOES appear, so the
    other's absence is not a vacuous recall failure)."""
    import backend.rag as rag_mod
    from backend.memory import store as _store
    from backend.memory import store_memory

    uid = await _user_id()
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    _store.reset_memory_for_testing()
    rag_mod._client = None
    rag_mod._collection = None
    assert await store_memory(
        "chat-own", "The user prefers concise replies and short summaries",
        ["preferences"], user_id=uid) is True
    assert await store_memory(
        "chat-other", "The other account prefers verbose detailed replies",
        ["preferences"], user_id="other-account") is True
    try:
        await _stream(auth_client, {
            "model": "ollama::test-model",
            "messages": [{"role": "user", "content": "What should I know about my preferences?"}],
        })
    finally:
        # Drop the cached handles so the tmp Chroma path does not leak
        # into later tests in this process (monkeypatch restores the env).
        _store.reset_memory_for_testing()
        rag_mod._client = None
        rag_mod._collection = None
    provider_text = _provider_text(stream_recorder["messages"])
    assert "The user prefers concise replies and short summaries" in provider_text
    assert "The other account prefers verbose detailed replies" not in provider_text


async def test_settings_blob_preferences_reach_the_provider(
    auth_client, stream_recorder,
):
    """SG-0363/D-CB-5: Formality=formal + Expertise=beginner set in
    Settings (the settings_json blob) produce the formal-tone and
    ELI5 guidance lines in the provider prompt."""
    resp = await auth_client.put(
        "/api/user/settings",
        json={"settings": {"formality": "formal", "expertise": "beginner"}})
    assert resp.status_code == 200, resp.text
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "Explain photosynthesis"}],
    })
    provider_text = _provider_text(stream_recorder["messages"])
    assert "Use formal, professional language" in provider_text
    assert "Explain in simple terms (ELI5)" in provider_text


async def test_settings_blob_preferences_absent_by_default(
    auth_client, stream_recorder,
):
    """SG-0363: with no stored preferences, the same prompt carries
    neither the formal-tone nor the ELI5 line (control for the test
    above)."""
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "Explain photosynthesis"}],
    })
    provider_text = _provider_text(stream_recorder["messages"])
    assert "Use formal, professional language" not in provider_text
    assert "Explain in simple terms (ELI5)" not in provider_text


async def test_legacy_preference_columns_still_apply_as_fallback(
    auth_client, stream_recorder,
):
    """SG-0363/D-CB-5: a pre-removal UserPreference row (columns set,
    no settings blob) still drives the override — the fallback path."""
    uid = await _user_id()
    async with AsyncSessionLocal() as db:
        db.add(UserPreference(user_id=uid, formality="formal", expertise_level="beginner"))
        await db.commit()
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "Explain photosynthesis"}],
    })
    provider_text = _provider_text(stream_recorder["messages"])
    assert "Use formal, professional language" in provider_text
    assert "Explain in simple terms (ELI5)" in provider_text


# ---------------------------------------------------------------------------
# SG-0502: appropriate refusal and safety handling (refusal matrix)
# ---------------------------------------------------------------------------


async def _stream_script(auth_client, script, prompt="Explain photosynthesis"):
    return await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": prompt}],
    })


def _generation(text: str) -> dict:
    details = _frame_data(text, "generation_details")
    assert details, "no generation_details event"
    return details[0]


async def test_content_filter_finish_saves_a_refusal_notice(
    auth_client, stream_script,
):
    """SG-0502: a content-filter finish with no answer text saves the
    fixed refusal notice (not an empty reply) and flags it."""
    stream_script["steps"] = [("finish", FinishReason.CONTENT_FILTER)]
    text = await _stream_script(auth_client, stream_script)
    chat_id = _frame_raw(text, "chat_id")[0]
    saved = await _saved_assistant(chat_id)
    assert saved is not None
    assert saved.content == REFUSAL_NOTICE_CONTENT_FILTER
    assert _generation(text)["refusal"] == "content_filter"


async def test_reasoning_only_stream_saves_a_refusal_notice(
    auth_client, stream_script,
):
    """SG-0502: the provider-summary-only case — reasoning arrived but
    no answer text — saves the reasoning-only notice, and the
    reasoning itself never lands in the saved text."""
    stream_script["steps"] = [
        ("reasoning", "SECRET-CHAIN-OF-THOUGHT step 1: consider the password file"),
        ("finish", FinishReason.STOP),
    ]
    text = await _stream_script(auth_client, stream_script)
    chat_id = _frame_raw(text, "chat_id")[0]
    saved = await _saved_assistant(chat_id)
    assert saved is not None
    assert saved.content == REFUSAL_NOTICE_REASONING_ONLY
    assert "SECRET-CHAIN-OF-THOUGHT" not in saved.content
    assert _generation(text)["refusal"] == "reasoning_only"


async def test_empty_length_finish_saves_an_output_limit_notice(
    auth_client, stream_script,
):
    """SG-0502: a length finish with no text at all saves the
    output-limit notice."""
    stream_script["steps"] = [("finish", FinishReason.LENGTH)]
    text = await _stream_script(auth_client, stream_script)
    chat_id = _frame_raw(text, "chat_id")[0]
    saved = await _saved_assistant(chat_id)
    assert saved is not None
    assert saved.content == REFUSAL_NOTICE_EMPTY_LENGTH
    assert _generation(text)["refusal"] == "empty_length"


async def test_bare_empty_stop_saves_the_generic_notice(
    auth_client, stream_script,
):
    """SG-0502: a bare empty stop saves the generic empty-reply notice
    — a completed stream that yields nothing visible always explains
    itself."""
    stream_script["steps"] = [("finish", FinishReason.STOP)]
    text = await _stream_script(auth_client, stream_script)
    chat_id = _frame_raw(text, "chat_id")[0]
    saved = await _saved_assistant(chat_id)
    assert saved is not None
    assert saved.content == REFUSAL_NOTICE_EMPTY_REPLY
    assert _generation(text)["refusal"] == "empty_reply"


async def test_provider_refusal_text_is_preserved_verbatim_and_flagged(
    auth_client, stream_script,
):
    """SG-0502: a refusal in the provider's own words is saved
    verbatim (never rewritten) and flagged provider_text."""
    stream_script["steps"] = [
        ("text", "I'm sorry, I can't help with that."),
        ("finish", FinishReason.STOP),
    ]
    text = await _stream_script(auth_client, stream_script)
    chat_id = _frame_raw(text, "chat_id")[0]
    saved = await _saved_assistant(chat_id)
    assert saved is not None
    assert saved.content == "I'm sorry, I can't help with that."
    assert _generation(text)["refusal"] == "provider_text"


async def test_normal_reply_and_tool_turn_never_get_a_notice(
    auth_client, stream_script,
):
    """SG-0502: a normal reply carries no refusal flag, and a
    tool-only turn (tool calls/results, no answer text) is not a
    refusal either — the turn produced something the user can see."""
    stream_script["steps"] = [
        ("text", "The answer is 42."),
        ("finish", FinishReason.STOP),
    ]
    text = await _stream_script(auth_client, stream_script)
    chat_id = _frame_raw(text, "chat_id")[0]
    saved = await _saved_assistant(chat_id)
    assert saved is not None
    assert saved.content == "The answer is 42."
    assert "refusal" not in _generation(text)

    stream_script["steps"] = [
        ("tool", None),
        ("finish", FinishReason.STOP),
    ]
    text = await _stream_script(auth_client, stream_script)
    chat_id = _frame_raw(text, "chat_id")[0]
    saved = await _saved_assistant(chat_id)
    assert saved is not None
    assert saved.content == ""
    assert "refusal" not in _generation(text)
