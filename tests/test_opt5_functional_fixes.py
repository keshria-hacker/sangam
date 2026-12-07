"""OPT-5 (F-OPT5 / F-OPT3 / F-OPT4) regression tests: functional fixes I.

- F-OPT5: a failed provider turn drops the user's message. Fixed with a
  fast 400 for unresolvable models (D-OPT5-1, REVISED — see below): the
  route rejects unknown provider prefixes before the turn starts, so an
  unknown-model turn never starts and nothing is lost. Live-provider
  failures keep the designed contract — the turn saves nothing (no chat,
  no message; pinned by test_clarification.py), recovery is
  `last-failed-turn` + in-session retry with `retry_attempt_id`, which
  re-sends the prompt the frontend still holds (no retyping).
  REVISION: the batch first implemented persist-before-generation as
  well, but neighbour verification showed it breaks deliberately pinned
  behaviour — four test_clarification.py tests assert a failed turn
  saves nothing (no chat, history unchanged, oversized-media chat 404s,
  failed new-chat turn leaves the original chat first), and the early
  persist neuters the revision check that serialises concurrent turns
  (both concurrent follow-ups completed instead of exactly one). The
  persist half was reverted; the 400 stands. Reload-after-failure still
  loses the prompt — deliberately left (the pinned no-save contract and
  the failure record's no-prompt rule make reload-retry impossible
  without a contract change; a future decision, not a silent override).
- F-OPT3: agent/code runs never recorded in run history. Fixed (D-OPT5-2):
  the three agent-loop SSE endpoints record a run row at stream start
  (status "running") and close it with its terminal status, mirrored to
  the live run plane — so the Runs tab's "all runs live in Activity"
  claim is true.
- F-OPT4: a phone token is burned when the queue decision fails. Fixed
  (D-OPT5-3): consume -> decide -> release on decide failure, so the
  token survives for retry; single-use after a successful consume kept.

SAFETY: same pattern as test_stab14_phone_roundtrip.py — per-test tmp_path
SQLite file, hard guard against the production DB, TEST_MODE=1 before
backend imports. The mock flags are set per test (never at module import)
so no other test file in the same pytest process sees the mock enabled.
The store paths are pointed at tmp files via monkeypatched env vars so no
test ever touches ``mainfiles/history/``.
HARNESS NOTE: chat turns use the stubbed ``llm.stream_response_events``
fixture, not the mock model — the mock provider registers into the
provider registry only once, at first use, so in a shared pytest process
an earlier file initialises the registry with the mock flags off and mock
chat turns then fail with a litellm error (they pass standalone). The
agent loop does not use the registry, so the F-OPT3 tests keep the real
mock. The real no-key failure path is covered too
(``test_failed_live_model_turn_saves_nothing...``).
"""

import json
import os

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.hook_monitor import ApprovalQueue  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.phone_approval import PhoneApprovalStore  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"
MOCK_MODEL = "mock::smoke-test"
LIVE_MODEL_NO_KEY = "openai::gpt-4o-mini"
STUB_MODEL = "ollama::test-model"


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
def store_paths(tmp_path, monkeypatch):
    """Point both shared stores at tmp files (never mainfiles/history/)."""
    queue_path = tmp_path / "hook_queue.json"
    phone_path = tmp_path / "phone_approval_tokens.json"
    monkeypatch.setenv("SANGAM_HOOK_QUEUE_PATH", str(queue_path))
    monkeypatch.setenv("SANGAM_PHONE_APPROVAL_PATH", str(phone_path))
    return queue_path, phone_path


@pytest.fixture(autouse=True)
def _enable_mock(monkeypatch):
    """Mock provider flags per test (opt2 pattern — never module-level)."""
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")


async def _collect_sse(client, method, url, **kwargs):
    """Consume a full SSE stream; return (status, [data lines], raw text)."""
    events, raw = [], []
    async with client.stream(method, url, timeout=120, **kwargs) as resp:
        status = resp.status_code
        async for line in resp.aiter_lines():
            raw.append(line)
            if line.startswith("data:"):
                events.append(line[5:].strip())
    return status, events, "\n".join(raw)


async def _chat_messages(client, chat_id):
    resp = await client.get(f"/api/chats/{chat_id}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    return body.get("messages", []), body.get("history_revision")


async def _make_chat(auth_client, model=STUB_MODEL):
    resp = await auth_client.post(
        "/api/chats", json={"title": "opt5", "model": model})
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


def _history(messages):
    return [{"role": m["role"], "content": m["content"]} for m in messages]


@pytest.fixture
def stream_fixture(monkeypatch):
    """Stub ``llm.stream_response_events`` (test_clarification.py pattern).

    The mock provider is registered into the provider registry only
    once, at first use — in a shared pytest process an earlier file
    (e.g. test_clarification.py) initialises the registry with the
    mock flags off, and no later per-test env change re-registers it,
    so mock CHAT turns fail with a litellm error there (they pass
    standalone and in a two-file run). The agent loop does not use the
    registry, so the F-OPT3 tests keep the real mock; chat turns use
    this stub instead. ``state["fail"]`` flips the stub between a
    successful reply and a rate-limit failure.
    """
    from backend import llm
    from backend.response_events import (
        NormalizedError, ResponseEventBuilder, UsageInfo)

    state = {"fail": False}

    async def _fake_stream(**request):
        builder = ResponseEventBuilder(
            "ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        if state["fail"]:
            yield builder.usage(UsageInfo(input_tokens=11, output_tokens=0))
            yield builder.error(NormalizedError(
                category="rate_limit", message="Provider account detail"))
            return
        for event in builder.text_delta("Recovered reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", _fake_stream)
    return state


# ------------------------------------------------------------------ F-OPT5


@pytest.mark.asyncio
async def test_unknown_model_stream_returns_400_and_creates_no_chat(auth_client):
    status, _events, _raw = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"model": "nope::nope",
              "messages": [{"role": "user", "content": "hello"}]})
    assert status == 400
    resp = await auth_client.get("/api/chats")
    assert resp.status_code == 200, resp.text
    assert resp.json() == []


@pytest.mark.asyncio
async def test_unknown_provider_prefix_rejected_on_existing_chat(auth_client):
    chat_id = await _make_chat(auth_client)
    # llm._resolve_model's on-the-fly fallback would still build a
    # ModelInfo for this id (pinned by test_resolve_handles_missing_curated);
    # the stream route must reject the unroutable provider anyway.
    status, _events, _raw = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": "unknown::some/model",
              "messages": [{"role": "user", "content": "hello"}]})
    assert status == 400
    messages, _rev = await _chat_messages(auth_client, chat_id)
    assert messages == []


@pytest.mark.asyncio
async def test_failed_live_model_turn_saves_nothing_but_records_attempt(auth_client):
    # The designed contract (pinned by test_clarification.py): a failed
    # turn saves NOTHING — no message, history revision unchanged — and
    # recovery is last-failed-turn + in-session retry. The fast 400
    # covers unresolvable models; this covers a live-provider failure.
    chat_id = await _make_chat(auth_client)
    messages_before, rev_before = await _chat_messages(auth_client, chat_id)
    status, _events, raw = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": LIVE_MODEL_NO_KEY,
              "messages": [{"role": "user", "content": "hello"}]})
    assert status == 200
    assert "failed_turn" in raw
    messages, rev_after = await _chat_messages(auth_client, chat_id)
    assert messages == messages_before
    assert rev_after == rev_before
    resp = await auth_client.get(
        "/api/chat/last-failed-turn", params={"chat_id": chat_id})
    assert resp.status_code == 200, resp.text
    assert (resp.json().get("attempt") or {}).get("id")


@pytest.mark.asyncio
async def test_retry_after_failed_turn_works_without_retyping(auth_client, stream_fixture):
    # In-session retry: the failed turn saved nothing, so the revision
    # is unchanged and the retry re-sends the prompt the frontend still
    # holds (retry_attempt_id) — no retyping, no duplicate, no 409.
    # The retry also switches model (failed stub turn -> openai id,
    # still stubbed, so no live call) — the realistic retry shape.
    chat_id = await _make_chat(auth_client)
    status, _e, _r = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": STUB_MODEL,
              "messages": [{"role": "user", "content": "hello"}]})
    assert status == 200
    messages, rev_before_fail = await _chat_messages(auth_client, chat_id)
    assert rev_before_fail
    # Failing turn: the stub fails. Nothing is persisted.
    stream_fixture["fail"] = True
    status, _e, raw = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": STUB_MODEL,
              "messages": [*_history(messages),
                           {"role": "user", "content": "second question"}]})
    assert status == 200 and "failed_turn" in raw
    messages, rev_after_fail = await _chat_messages(auth_client, chat_id)
    assert len(messages) == 2
    assert rev_after_fail == rev_before_fail
    resp = await auth_client.get(
        "/api/chat/last-failed-turn", params={"chat_id": chat_id})
    attempt_id = (resp.json().get("attempt") or {}).get("id")
    assert attempt_id
    # Retry with the (unchanged) revision and a switched model: the
    # prompt is re-sent, not retyped, and lands exactly once.
    stream_fixture["fail"] = False
    status, _e, _r = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": LIVE_MODEL_NO_KEY,
              "messages": [*_history(messages),
                           {"role": "user", "content": "second question"}],
              "retry_attempt_id": attempt_id,
              "expected_history_revision": rev_before_fail})
    assert status == 200
    messages, _rev = await _chat_messages(auth_client, chat_id)
    user_msgs = [m for m in messages if m["role"] == "user"]
    asst_msgs = [m for m in messages if m["role"] == "assistant"]
    assert len(user_msgs) == 2
    assert len(asst_msgs) == 2


@pytest.mark.asyncio
async def test_retry_with_genuinely_changed_history_still_409s(auth_client, stream_fixture):
    chat_id = await _make_chat(auth_client)
    status, _e, _r = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": STUB_MODEL,
              "messages": [{"role": "user", "content": "hello"}]})
    assert status == 200
    messages, rev_before_fail = await _chat_messages(auth_client, chat_id)
    stream_fixture["fail"] = True
    status, _e, raw = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": STUB_MODEL,
              "messages": [*_history(messages),
                           {"role": "user", "content": "second question"}]})
    assert status == 200 and "failed_turn" in raw
    resp = await auth_client.get(
        "/api/chat/last-failed-turn", params={"chat_id": chat_id})
    attempt_id = (resp.json().get("attempt") or {}).get("id")
    # A different turn succeeds meanwhile, so the latest message is no
    # longer the retried user message: the retry is a real conflict.
    stream_fixture["fail"] = False
    status, _e, _r = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": STUB_MODEL,
              "messages": [*_history((await _chat_messages(auth_client, chat_id))[0]),
                           {"role": "user", "content": "a third question"}]})
    assert status == 200
    status, _e, _r = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": STUB_MODEL,
              "messages": [{"role": "user", "content": "second question"}],
              "retry_attempt_id": attempt_id,
              "expected_history_revision": rev_before_fail})
    assert status == 409


@pytest.mark.asyncio
async def test_fresh_identical_send_still_inserts(auth_client, stream_fixture):
    chat_id = await _make_chat(auth_client)
    for _ in range(2):
        status, _e, _r = await _collect_sse(
            auth_client, "POST", "/api/chat/stream",
            json={"chat_id": chat_id, "model": STUB_MODEL,
                  "messages": [{"role": "user", "content": "same text"}]})
        assert status == 200
        messages, _rev = await _chat_messages(auth_client, chat_id)
    # Two fresh sends of identical text: two user messages.
    user_msgs = [m for m in messages if m["role"] == "user"]
    assert len(user_msgs) == 2


@pytest.mark.asyncio
async def test_regenerate_does_not_duplicate_user_message(auth_client, stream_fixture):
    chat_id = await _make_chat(auth_client)
    status, _e, _r = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": STUB_MODEL,
              "messages": [{"role": "user", "content": "hello"}]})
    assert status == 200
    messages, _rev = await _chat_messages(auth_client, chat_id)
    assert len(messages) == 2
    # Regenerate re-sends the history WITHOUT the reply being replaced
    # (the frontend slices the last assistant message off), so the
    # final message is the user turn — the schema requires that.
    status, _e, _r = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"chat_id": chat_id, "model": STUB_MODEL,
              "messages": [{"role": "user", "content": "hello"}],
              "regenerate": True})
    assert status == 200
    messages, _rev = await _chat_messages(auth_client, chat_id)
    user_msgs = [m for m in messages if m["role"] == "user"]
    asst_msgs = [m for m in messages if m["role"] == "assistant"]
    assert len(user_msgs) == 1
    assert len(asst_msgs) == 2


@pytest.mark.asyncio
async def test_new_chat_failed_turn_creates_no_chat(auth_client):
    # No chat_id: the turn creates the chat, then the provider fails.
    # The designed contract (pinned by test_clarification.py): a failed
    # turn saves nothing — the new chat is deleted again, and recovery
    # is last-failed-turn (slot "new") + in-session retry.
    status, _e, raw = await _collect_sse(
        auth_client, "POST", "/api/chat/stream",
        json={"model": LIVE_MODEL_NO_KEY,
              "messages": [{"role": "user", "content": "hello new chat"}]})
    assert status == 200 and "failed_turn" in raw
    resp = await auth_client.get("/api/chats")
    assert resp.status_code == 200, resp.text
    assert resp.json() == []
    resp = await auth_client.get("/api/chat/last-failed-turn")
    assert resp.status_code == 200, resp.text
    assert (resp.json().get("attempt") or {}).get("id")


# ------------------------------------------------------------------ F-OPT3


async def _make_agent(auth_client, **overrides):
    body = {"name": "opt5 agent", "model_id": MOCK_MODEL,
            "tool_names": ["list_files"], "max_steps": 4}
    body.update(overrides)
    resp = await auth_client.post("/api/agents", json=body)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_mock_agent_run_recorded_done(auth_client):
    agent_id = await _make_agent(auth_client)
    status, events, _raw = await _collect_sse(
        auth_client, "POST", f"/api/agents/{agent_id}/run",
        json={"task": "Say hello in one word.", "model": MOCK_MODEL})
    assert status == 200
    assert any('"kind": "end"' in e or '"end"' in e for e in events)
    resp = await auth_client.get("/api/runs")
    runs = resp.json().get("runs", [])
    assert len(runs) == 1
    row = runs[0]
    assert row["kind"] == "agent" and row["status"] == "done"
    assert row["model"] == MOCK_MODEL
    resp = await auth_client.get(f"/api/runs/{row['id']}")
    assert resp.status_code == 200, resp.text
    assert len(resp.json().get("steps", [])) >= 1


@pytest.mark.asyncio
async def test_mock_code_agent_run_recorded_done(auth_client):
    status, _events, _raw = await _collect_sse(
        auth_client, "POST", "/api/code-agent/run",
        json={"task": "List the files in the current directory.",
              "model": MOCK_MODEL, "max_iterations": 4})
    assert status == 200
    resp = await auth_client.get("/api/runs", params={"kind": "code-agent"})
    runs = resp.json().get("runs", [])
    assert len(runs) == 1
    assert runs[0]["kind"] == "code-agent" and runs[0]["status"] == "done"


@pytest.mark.asyncio
async def test_mock_chat_agent_run_recorded_done(auth_client):
    # The /agent/run tool gate rejects the mock unless the run is
    # tool-free (explicit empty tool list) — that is the exercised path.
    status, _events, _raw = await _collect_sse(
        auth_client, "POST", "/api/agent/run",
        json={"message": "Say hello in one word.", "model": MOCK_MODEL,
              "tools": [], "max_steps": 4})
    assert status == 200
    resp = await auth_client.get("/api/runs")
    runs = resp.json().get("runs", [])
    assert len(runs) == 1
    assert runs[0]["kind"] == "agent" and runs[0]["status"] == "done"


@pytest.mark.asyncio
async def test_failing_agent_run_recorded_error(auth_client):
    agent_id = await _make_agent(auth_client)
    status, _events, raw = await _collect_sse(
        auth_client, "POST", f"/api/agents/{agent_id}/run",
        json={"task": "Say hello.", "model": LIVE_MODEL_NO_KEY})
    assert status == 200
    assert '"error"' in raw
    resp = await auth_client.get("/api/runs")
    runs = resp.json().get("runs", [])
    assert len(runs) == 1
    assert runs[0]["status"] == "error"
    assert runs[0]["error"]
    resp = await auth_client.get("/api/runs/live")
    live = resp.json().get("runs", [])
    assert any(r["state"] == "failed" for r in live)


@pytest.mark.asyncio
async def test_runs_search_and_kind_filter(auth_client):
    agent_id = await _make_agent(auth_client)
    await _collect_sse(
        auth_client, "POST", f"/api/agents/{agent_id}/run",
        json={"task": "Say hello in one word.", "model": MOCK_MODEL})
    await _collect_sse(
        auth_client, "POST", "/api/code-agent/run",
        json={"task": "List the files in the current directory.",
              "model": MOCK_MODEL, "max_iterations": 4})
    resp = await auth_client.get("/api/runs", params={"q": "Say hello"})
    assert len(resp.json().get("runs", [])) == 1
    resp = await auth_client.get("/api/runs", params={"kind": "code-agent"})
    assert len(resp.json().get("runs", [])) == 1
    resp = await auth_client.get("/api/runs", params={"kind": "team"})
    assert resp.json().get("runs", []) == []


@pytest.mark.asyncio
async def test_manual_post_runs_unchanged(auth_client):
    resp = await auth_client.post("/api/runs", json={
        "kind": "team", "title": "manual ledger entry", "status": "done"})
    assert resp.status_code == 201, resp.text
    resp = await auth_client.get("/api/runs")
    assert len(resp.json().get("runs", [])) == 1


# ------------------------------------------------------------------ F-OPT4


@pytest.mark.asyncio
async def test_phone_consume_failed_decide_does_not_burn_token(auth_client, store_paths):
    queue_path, _phone_path = store_paths
    resp = await auth_client.post("/api/teams/hooks/phone/issue", json={
        "approval_id": "opt5-approval", "tool": "shell",
        "command_preview": "echo hi", "session_id": "opt5-session"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    body = {"token": token, "approval_id": "opt5-approval", "tool": "shell",
            "command_preview": "echo hi", "decision": "allow",
            "session_id": "opt5-session"}
    first = await auth_client.post("/api/teams/hooks/phone/consume", json=body)
    assert first.status_code == 400
    assert "queue empty" in first.text
    # The failed attempt must NOT consume the token: the repeat fails
    # the same way instead of answering "token already used".
    second = await auth_client.post("/api/teams/hooks/phone/consume", json=body)
    assert second.status_code == 400
    assert "queue empty" in second.text
    assert "already used" not in second.text
    # Once an approval with that id is queued, the SAME token works.
    queue = ApprovalQueue(str(queue_path))
    item = queue.enqueue(session_id="opt5-session", agent="opt5",
                         tool="shell", command_preview="echo hi")
    # Merge note (OPT-5 + OPT-9): ApprovalQueue._persist() no longer
    # exists — OPT-9 replaced it with the locked json_store path.
    # Rename the queued id through the same locked read-modify-write
    # the queue itself uses, so the race fix stays intact.
    from backend.json_store import atomic_update

    def _rename(raw):
        items = [dict(q) for q in (raw or [])]
        for q in items:
            if q.get("id") == item.id:
                q["id"] = "opt5-approval"
        return items, None

    atomic_update(str(queue_path), _rename, default=[])
    third = await auth_client.post("/api/teams/hooks/phone/consume", json=body)
    assert third.status_code == 200, third.text
    assert third.json().get("ok") is True
    # Single-use still holds after a successful consume.
    replay = await auth_client.post("/api/teams/hooks/phone/consume", json=body)
    assert replay.status_code == 400
    assert "already used" in replay.text


def test_phone_release_unit(tmp_path):
    store = PhoneApprovalStore(str(tmp_path / "tokens.json"))
    assert store.release("bogus-token") is False
    issued = store.issue("a-1", "shell", "echo hi", "s-1")
    assert store.release(issued["token"]) is False  # unused: nothing to undo
    ok = store.consume(issued["token"], "a-1", "shell", "echo hi", "allow", "s-1")
    assert ok["ok"] is True
    assert store.release(issued["token"]) is True
    # The released token is usable again, exactly once.
    ok2 = store.consume(issued["token"], "a-1", "shell", "echo hi", "allow", "s-1")
    assert ok2["ok"] is True
    assert store.release(issued["token"]) is True
    assert store.release(issued["token"]) is False  # already unused: nothing to undo
    assert store.consume(issued["token"], "a-1", "shell", "echo hi",
                         "allow", "s-1")["ok"] is True


# ------------------------------------------------------- run_history helpers


@pytest.mark.asyncio
async def test_begin_finish_run_roundtrip(auth_client):
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun, User
    from backend.run_history import RunOutcome, append_step, begin_run, finish_run
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        user_id = (await db.scalar(select(User.id))).strip()
    assert user_id

    run_id = await begin_run(user_id=user_id, kind="agent",
                             title="helper run", model=MOCK_MODEL)
    assert run_id
    steps: list[dict] = []
    append_step(steps, {"kind": "thought", "content": "thinking"})
    append_step(steps, {"kind": "usage", "content": ""})  # not a step
    append_step(steps, {"kind": "tool_call", "content": "list_files()",
                        "tool": "list_files"})
    await finish_run(run_id=run_id, user_id=user_id,
                     outcome=RunOutcome(status="done", steps=steps,
                                        tokens=7, cost_usd=0.0))
    async with AsyncSessionLocal() as db:
        row = await db.get(AgentRun, run_id)
        assert row is not None
        assert row.status == "done"
        assert row.tokens == 7
        assert len(json.loads(row.steps_json)) == 2


@pytest.mark.asyncio
async def test_finish_run_rejects_unknown_status():
    from backend.run_history import RunOutcome, finish_run

    with pytest.raises(ValueError, match="Unknown terminal run status"):
        await finish_run(run_id="run-x", user_id="u-1",
                         outcome=RunOutcome(status="weird"))
