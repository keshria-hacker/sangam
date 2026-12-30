"""P3-21 tests: pi layering (provider adapter → loop core → tool registry),
durable task queue + document runtime, and the Sangam package model.

Reference #10 earendil-works/pi (MIT), ADAPT P1. Idea-level adaptation
only — no code copied, no names/branding in Sangam.

Non-vacuity: the loop-core test drives ``run_agent`` with a scripted
LLM that calls ``read_file`` while the injected registry does NOT have
``read_file`` — the run must refuse the call with the legacy message
and never execute it. A bypass of the seam (the old ``in allowed_tools``
test) would execute it, so this test fails if the wiring is removed.
The durable-task test proves a task survives a restart: a document
task is claimed, its progress checkpointed, the claim is reconciled
back to ``queued`` (simulated restart), and the progress is still
there for the next claim.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.agent_runtime.loop_core import UNAVAILABLE_DETAIL, LoopCore  # noqa: E402
from backend.agent_runtime.provider import (  # noqa: E402
    LiteLLMAdapter,
    MockAdapter,
    resolve_adapter,
)
from backend.agent_runtime.tool_registry import (  # noqa: E402
    AgentToolRegistry,
    default_registry,
)
from backend.code_agent import CHAT_AGENT_TOOLS, CODE_AGENT_TOOLS  # noqa: E402
from backend.durable_tasks import (  # noqa: E402
    cancel_task,
    claim_task,
    complete_task,
    enqueue_task,
    fail_task,
    get_task,
    list_tasks,
    load_document_progress,
    reconcile_stale_tasks,
    retry_task,
    save_document_progress,
    task_out,
)
from backend.skills.package import (  # noqa: E402
    install_package,
    list_packages,
    load_package,
    validate_package,
)
from backend.tools.builtin import register_builtin_tools  # noqa: E402
from backend.tools.registry import ToolRegistry  # noqa: E402
from backend.tools.registry import registry as global_registry  # noqa: E402

if "read_file" not in global_registry.list_all():
    register_builtin_tools()


# ---------------------------------------------------------------------------
# (a) Provider adapter seam
# ---------------------------------------------------------------------------

def test_resolve_adapter_mock_when_flags_on(monkeypatch):
    """The mock model id resolves to the MockAdapter when the test
    flags are on — no key is ever consulted."""
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    adapter = resolve_adapter("mock::smoke-test")
    assert isinstance(adapter, MockAdapter)


def test_resolve_adapter_mock_refuses_when_flags_off(monkeypatch):
    """The mock stays unreachable when the flags are off — the same
    ValueError ``_resolve_model`` raised before the seam existed."""
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.delenv("SANGAM_MOCK_PROVIDER", raising=False)
    with pytest.raises(ValueError, match="explicit test mode"):
        resolve_adapter("mock::smoke-test")


def test_resolve_adapter_invalid_model_id():
    with pytest.raises(ValueError, match="Invalid model ID"):
        resolve_adapter("not-a-model-id")


def test_resolve_adapter_live_is_litellm():
    adapter = resolve_adapter("openai::gpt-4o")
    assert isinstance(adapter, LiteLLMAdapter)
    assert adapter.provider_id == "openai"
    assert adapter.litellm_id == "gpt-4o"


@pytest.mark.asyncio
async def test_mock_adapter_answers_without_a_key(monkeypatch):
    """The mock adapter answers a plain message with no key, no db,
    no live network — the adapter returns the raw mock response."""
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    adapter = resolve_adapter("mock::smoke-test")
    resp = await adapter.complete_with_tools(
        "mock::smoke-test",
        [{"role": "user", "content": "hello"}],
        [])
    text = resp.choices[0].message.content
    assert isinstance(text, str) and text.strip()


@pytest.mark.asyncio
async def test_llm_with_tools_delegates_to_adapter(monkeypatch):
    """``code_agent._llm_with_tools`` is a thin delegate to the
    provider seam: a patched ``resolve_adapter`` decides the answer,
    so the loop never touches a provider SDK directly."""
    from backend import code_agent
    from backend.agent_runtime import provider as provider_mod

    sentinel = SimpleNamespace(choices=[SimpleNamespace(
        message=SimpleNamespace(content="via adapter", tool_calls=[]),
        finish_reason="stop")])

    class _FakeAdapter:
        def __init__(self):
            self.seen = None

        async def complete_with_tools(self, model_id, messages, tools):
            self.seen = (model_id, messages, tools)
            return sentinel

    fake = _FakeAdapter()
    monkeypatch.setattr(provider_mod, "resolve_adapter",
                        lambda *_args, **_kwargs: fake)
    resp = await code_agent._llm_with_tools(
        "openai::gpt-4o", [{"role": "user", "content": "hi"}],
        [{"type": "function"}], db=None, user_id="u1")
    assert resp is sentinel
    assert fake.seen[0] == "openai::gpt-4o"
    assert fake.seen[1][0]["content"] == "hi"


# ---------------------------------------------------------------------------
# (b) Tool registry seam
# ---------------------------------------------------------------------------

def test_registry_schemas_match_legacy_shape():
    """Schemas are the same OpenAI function entries the loop always
    sent; unknown names are skipped, never invented."""
    entries = default_registry.schemas(CHAT_AGENT_TOOLS)
    assert [e["function"]["name"] for e in entries] == CHAT_AGENT_TOOLS
    for entry in entries:
        assert entry["type"] == "function"
        assert entry["function"]["description"]
        assert entry["function"]["parameters"]["type"] == "object"
    assert default_registry.schemas(["no_such_tool_xyz"]) == []
    assert default_registry.schema("no_such_tool_xyz") is None


def test_registry_has_and_enabled():
    assert default_registry.has("read_file")
    assert default_registry.is_enabled("read_file")
    assert not default_registry.has("no_such_tool_xyz")
    assert set(CHAT_AGENT_TOOLS) <= set(default_registry.names())
    assert set(CODE_AGENT_TOOLS) <= set(default_registry.names())


def test_tools_schema_delegates_to_registry():
    """``code_agent._tools_schema`` is the registry's answer, not a
    second copy — the delegate and the seam agree exactly."""
    from backend import code_agent

    assert code_agent._tools_schema(CHAT_AGENT_TOOLS) == \
        default_registry.schemas(CHAT_AGENT_TOOLS)


@pytest.mark.asyncio
async def test_registry_executes_a_pure_tool():
    """The registry executes a real tool through the executor + hook
    layer: exact rational arithmetic, no I/O, no mock."""
    result = await default_registry.execute(
        "calculate_arithmetic", {"expression": "2+3"})
    assert result == {"expression": "2+3", "exact_result": "5"}


@pytest.mark.asyncio
async def test_registry_execute_unknown_tool_is_an_error_dict():
    """An unknown tool never raises out of the registry — it comes
    back as the ``{"error": ...}`` dict the loop consumes."""
    result = await default_registry.execute("no_such_tool_xyz", {})
    assert isinstance(result, dict) and "error" in result
    assert "Unknown tool" in result["error"]


# ---------------------------------------------------------------------------
# (c) Loop core + run_agent wiring (incl. the non-vacuity test)
# ---------------------------------------------------------------------------

def test_loop_core_freezes_offered_from_registry():
    """offered = allowed ∩ registered: a tool the loop allows but
    the registry does not have is not offered, so the TurnContract
    invariant (required ⊆ offered ⊆ executable) holds by
    construction."""
    core = LoopCore()
    contract = core.begin_turn(["read_file", "no_such_tool_xyz"])
    assert contract.offered == ["read_file"]
    assert contract.executable == ["read_file"]
    assert contract.required == []
    assert core.offered_tools() == ["read_file"]


def test_loop_core_refusal_uses_legacy_message():
    core = LoopCore()
    core.begin_turn(["read_file"])
    assert core.check_tool_call("read_file")[0] == "ok"
    status, _detail = core.check_tool_call("no_such_tool_xyz")
    assert status == "denied"
    assert core.refusal_for("no_such_tool_xyz") == {
        "error": UNAVAILABLE_DETAIL}
    assert UNAVAILABLE_DETAIL == \
        "This tool is unavailable for the current Agent run."
    assert core.refusal_for("read_file") is None


def test_loop_core_check_before_begin_turn_raises():
    core = LoopCore()
    with pytest.raises(RuntimeError, match="before begin_turn"):
        core.check_tool_call("read_file")
    assert core.offered_tools() == []


def test_loop_core_plan_calls_orders_dependencies():
    core = LoopCore()
    groups = core.plan_calls([
        {"id": "a", "name": "read_file", "args": {}},
        {"id": "b", "name": "edit_file", "args": {}, "reads": ["a"]},
        {"id": "c", "name": "list_files", "args": {}},
    ])
    assert [[c.id for c in g] for g in groups] == [["a", "c"], ["b"]]


def test_loop_core_plan_calls_accepts_attribute_style_calls():
    """Regression: the loop receives LiteLLM-style tool calls
    (attribute-style objects, name under ``function.name``), not
    dicts — planning must normalise them instead of raising."""
    core = LoopCore()
    calls = [
        SimpleNamespace(
            id="call-1", type="function",
            function=SimpleNamespace(
                name="read_file", arguments='{"path": "a.txt"}')),
        SimpleNamespace(
            id="call-2", type="function",
            function=SimpleNamespace(
                name="edit_file", arguments='{"path": "a.txt"}')),
    ]
    groups = core.plan_calls(calls)
    assert [[c.id for c in g] for g in groups] == [["call-1", "call-2"]]
    assert [c.name for c in groups[0]] == ["read_file", "edit_file"]


def test_loop_core_plan_calls_falls_back_on_error():
    """Planning is ordering-only: a duplicate id falls back to the
    original order instead of gating the turn."""
    core = LoopCore()
    calls = [
        {"id": "a", "name": "read_file", "args": {}},
        {"id": "a", "name": "read_file", "args": {}},
    ]
    groups = core.plan_calls(calls)
    assert len(groups) == 1 and [c.id for c in groups[0]] == ["a", "a"]


def _llm_resp(text="", tool_calls=None, usage=None, finish=None):
    message = SimpleNamespace(
        content=text,
        tool_calls=[
            SimpleNamespace(
                id=call.get("id", f"call-{i + 1}"),
                type="function",
                function=SimpleNamespace(
                    name=call["name"],
                    arguments=json.dumps(call.get("arguments", {}))))
            for i, call in enumerate(tool_calls or [])])
    return SimpleNamespace(
        id="resp-1", model="mock::smoke-test",
        choices=[SimpleNamespace(
            message=message,
            finish_reason=finish or ("tool_calls" if tool_calls else "stop"),
            index=0)],
        usage=(SimpleNamespace(prompt_tokens=usage or 0,
                               completion_tokens=0,
                               total_tokens=usage or 0)
               if usage is not None else None))


class _ScriptedLLM:
    """One scripted reply per call; afterwards a final text answer."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    async def __call__(self, model_id, messages, tools, db, user_id=None):  # noqa: ARG002 — fake must keep the real _llm_with_tools signature
        self.calls += 1
        if self.script:
            return self.script.pop(0)
        return _llm_resp(text="Scripted final answer.")


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p321-test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p321-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _new_session():
    from backend.database import AsyncSessionLocal

    return AsyncSessionLocal()


def _restricted_registry_without(tool_name: str) -> AgentToolRegistry:
    """A registry with every global tool except one — the seam the
    non-vacuity test injects."""
    sub = ToolRegistry()
    for name in global_registry.list_all():
        if name != tool_name:
            sub.register(global_registry.get(name))
    assert not sub.get(tool_name)
    return AgentToolRegistry(sub)


@pytest.mark.asyncio
async def test_run_agent_refuses_tool_missing_from_registry(
        tmp_path, monkeypatch):
    """NON-VACUITY: the model calls ``read_file`` — which IS in
    ``CHAT_AGENT_TOOLS`` — but the injected registry does not have
    it. The loop must refuse with the legacy message and never
    execute. The old ``fname not in allowed_tools`` test would have
    executed it, so this test fails if the contract seam is bypassed."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    executed = []

    async def _fake_execute(name, args):
        executed.append((name, args))
        return {"ok": True}

    monkeypatch.setattr(code_agent, "_execute_tool", _fake_execute)
    monkeypatch.setattr(
        code_agent, "_llm_with_tools",
        _ScriptedLLM([_llm_resp(tool_calls=[
            {"id": "call-1", "name": "read_file",
             "arguments": {"path": "secret.txt"}}])]))
    steps = []
    async with _new_session() as db:
        async for step in code_agent.run_agent(
                "read secret.txt", "mock::smoke-test", db,
                user_id="user-loop",
                tool_registry=_restricted_registry_without("read_file")):
            steps.append(step)
    assert executed == [], "a tool missing from the registry must never execute"
    refused = [s for s in steps if s.kind == "tool_result"
               and s.content == UNAVAILABLE_DETAIL]
    assert refused, f"no legacy refusal in {[(s.kind, s.content[:60]) for s in steps]}"
    assert refused[0].tool_name == "read_file"
    assert any(s.kind == "answer" for s in steps)


@pytest.mark.asyncio
async def test_run_agent_executes_tool_present_in_registry(
        tmp_path, monkeypatch):
    """Positive control for the test above: with the default registry
    the same call executes (via the monkeypatched executor seam) and
    the loop yields its result."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    executed = []

    async def _fake_execute(name, args):
        executed.append((name, args))
        return {"ok": True, "content": "file contents here"}

    monkeypatch.setattr(code_agent, "_execute_tool", _fake_execute)
    monkeypatch.setattr(
        code_agent, "_llm_with_tools",
        _ScriptedLLM([_llm_resp(tool_calls=[
            {"id": "call-1", "name": "read_file",
             "arguments": {"path": "notes.txt"}}])]))
    steps = []
    async with _new_session() as db:
        async for step in code_agent.run_agent(
                "read notes.txt", "mock::smoke-test", db,
                user_id="user-loop"):
            steps.append(step)
    assert executed == [("read_file", {"path": "notes.txt"})]
    assert any(s.kind == "tool_result" and "file contents here" in s.content
               for s in steps)


@pytest.mark.asyncio
async def test_run_agent_uses_injected_provider_adapter(
        tmp_path, monkeypatch):
    """The injected provider adapter answers the loop instead of the
    ``_llm_with_tools`` delegate — the DI seam is live."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    class _Adapter:
        def __init__(self):
            self.calls = 0

        async def complete_with_tools(self, model_id, messages, tools):  # noqa: ARG002 — fake keeps the adapter signature; it answers from a script
            self.calls += 1
            return _llm_resp(text="adapter answered")

    adapter = _Adapter()

    def _boom(*args, **kwargs):
        raise AssertionError("_llm_with_tools must not be called "
                             "when an adapter is injected")

    monkeypatch.setattr(code_agent, "_llm_with_tools", _boom)
    steps = []
    async with _new_session() as db:
        async for step in code_agent.run_agent(
                "hello", "mock::smoke-test", db, user_id="user-loop",
                provider_adapter=adapter):
            steps.append(step)
    assert adapter.calls == 1
    assert any(s.kind == "answer" and "adapter answered" in s.content
               for s in steps)


# ---------------------------------------------------------------------------
# (d) Durable task queue + document runtime (service level)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_durable_task_enqueue_claim_complete(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="agent",
                                 title="do the thing",
                                 payload={"task": "x"})
        assert row.status == "queued"
        assert row.attempts == 0 and row.max_attempts == 3
        out = task_out(row)
        assert out["payload"] == {"task": "x"} and out["kind"] == "agent"
        claimed = await claim_task(db, user_id="u1", worker_id="w1")
        assert claimed is not None and claimed.id == row.id
        assert claimed.status == "claimed" and claimed.claimed_by == "w1"
        # Nothing left to claim while it is held.
        assert await claim_task(db, user_id="u1", worker_id="w2") is None
        assert await complete_task(db, task_id=row.id, user_id="u1",
                                   run_id="run-abc")
        done = await get_task(db, task_id=row.id, user_id="u1")
        assert done.status == "done" and done.run_id == "run-abc"
        # A done task cannot be completed, cancelled, or retried.
        assert not await complete_task(db, task_id=row.id, user_id="u1")
        assert not await cancel_task(db, task_id=row.id, user_id="u1")
        assert not await retry_task(db, task_id=row.id, user_id="u1")


@pytest.mark.asyncio
async def test_durable_task_owner_scoping(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="general",
                                 title="mine")
        assert await get_task(db, task_id=row.id, user_id="u2") is None
        assert await claim_task(db, user_id="u2", worker_id="w1") is None
        assert (await list_tasks(db, user_id="u2")) == []
        assert len(await list_tasks(db, user_id="u1")) == 1
        assert len(await list_tasks(db, user_id="u1", status="queued")) == 1
        assert (await list_tasks(db, user_id="u1", status="done")) == []


@pytest.mark.asyncio
async def test_durable_task_validation(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        with pytest.raises(ValueError, match="unknown task kind"):
            await enqueue_task(db, user_id="u1", kind="nope", title="t")
        with pytest.raises(ValueError, match="max_attempts"):
            await enqueue_task(db, user_id="u1", kind="general", title="t",
                               max_attempts=0)
        with pytest.raises(ValueError, match="unknown task status"):
            await list_tasks(db, user_id="u1", status="nope")
        with pytest.raises(ValueError, match="unknown task kind"):
            await list_tasks(db, user_id="u1", kind="nope")


@pytest.mark.asyncio
async def test_durable_task_fail_retries_with_backoff_then_fails(
        tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="agent",
                                 title="flaky", max_attempts=2)
        claimed = await claim_task(db, user_id="u1", worker_id="w1")
        # First failure: re-queued with a future retry time, and NOT
        # claimable until that time (the backoff is real).
        status = await fail_task(db, task_id=row.id, user_id="u1",
                                 error="boom")
        assert status == "queued"
        after = await get_task(db, task_id=row.id, user_id="u1")
        assert after.attempts == 1 and after.next_retry_at is not None
        # Datetimes round-trip aware through the store.
        assert after.next_retry_at > datetime.now(UTC)
        assert await claim_task(db, user_id="u1", worker_id="w1") is None
        # Once due, it is claimable again; the second failure exhausts
        # attempts and the task is terminally failed.
        from backend.durable_tasks import DurableTask
        from sqlalchemy import update

        await db.execute(update(DurableTask).where(
            DurableTask.id == row.id).values(
            next_retry_at=datetime.now(UTC) - timedelta(seconds=1)))
        await db.commit()
        claimed = await claim_task(db, user_id="u1", worker_id="w1")
        assert claimed is not None and claimed.id == row.id
        status = await fail_task(db, task_id=row.id, user_id="u1",
                                 error="boom again")
        assert status == "failed"
        after = await get_task(db, task_id=row.id, user_id="u1")
        assert after.status == "failed" and after.next_retry_at is None
        assert after.last_error == "boom again"
        # A manual retry re-queues with attempts reset.
        assert await retry_task(db, task_id=row.id, user_id="u1")
        after = await get_task(db, task_id=row.id, user_id="u1")
        assert after.status == "queued" and after.attempts == 0
        assert await claim_task(db, user_id="u1", worker_id="w1") is not None


@pytest.mark.asyncio
async def test_durable_task_claim_oldest_first(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        first = await enqueue_task(db, user_id="u1", kind="general",
                                   title="first")
        await enqueue_task(db, user_id="u1", kind="general", title="second")
        claimed = await claim_task(db, user_id="u1", worker_id="w1")
        assert claimed.id == first.id


@pytest.mark.asyncio
async def test_document_progress_survives_restart_reconcile(
        tmp_path, monkeypatch):
    """NON-VACUITY (durable): a document task's checkpointed sections
    survive a simulated restart — claim, checkpoint, reconcile the
    stale claim back to queued, and the progress is still there for
    the next claim."""
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="document",
                                 title="draft the guide",
                                 payload={"topic": "layering"})
        claimed = await claim_task(db, user_id="u1", worker_id="w1")
        assert claimed.id == row.id
        sections = [
            {"heading": "Intro", "content": "why layers matter"},
            {"heading": "Seams", "content": "provider, core, registry"},
        ]
        assert await save_document_progress(
            db, task_id=row.id, user_id="u1", sections=sections,
            target_id="art-1", title="Layering guide")
        # Progress on a non-document task is refused, never stored.
        agent_row = await enqueue_task(db, user_id="u1", kind="agent",
                                       title="not a doc")
        assert not await save_document_progress(
            db, task_id=agent_row.id, user_id="u1", sections=sections)
        assert await load_document_progress(
            db, task_id=agent_row.id, user_id="u1") is None
        # Simulate the restart: the claim is now stale (2h old).
        from backend.durable_tasks import DurableTask
        from sqlalchemy import update

        await db.execute(update(DurableTask).where(
            DurableTask.id == row.id).values(
            claimed_at=datetime.now(UTC) - timedelta(hours=2)))
        await db.commit()
    # A fresh claim is NOT reconciled (inside the staleness window),
    # so reconcile with the default window only returns the stale one.
    assert await reconcile_stale_tasks() == 1
    async with _new_session() as db:
        again = await get_task(db, task_id=row.id, user_id="u1")
        assert again.status == "queued" and again.claimed_by is None
        assert "restart" in (again.last_error or "")
        state = await load_document_progress(db, task_id=row.id, user_id="u1")
        assert state is not None
        assert state["target_id"] == "art-1"
        assert [s["heading"] for s in state["sections"]] == ["Intro", "Seams"]
        assert state["sections"][0]["content"] == "why layers matter"
        # And the task is claimable again, from its checkpoint.
        claimed = await claim_task(db, user_id="u1", worker_id="w2")
        assert claimed is not None and claimed.id == row.id


@pytest.mark.asyncio
async def test_reconcile_leaves_fresh_claims_alone(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="general",
                                 title="live")
        await claim_task(db, user_id="u1", worker_id="w1")
    assert await reconcile_stale_tasks() == 0
    async with _new_session() as db:
        assert (await get_task(db, task_id=row.id, user_id="u1")).status \
            == "claimed"


# ---------------------------------------------------------------------------
# (e) Durable tasks API
# ---------------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app())


def _auth_headers(client):
    return _headers_for(client, "p321_user")


def _headers_for(client, username):
    """Register-or-login headers for one account. Register refuses
    while another account's session cookies are held (403), so the
    cookies are cleared first — the Bearer headers already issued
    keep working, they are not cookie-based."""
    client.cookies.clear()
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_durable_tasks_api_crud(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    # Create + read.
    r = client.post("/api/durable-tasks", json={
        "kind": "document", "title": "draft it",
        "payload": {"topic": "x"}}, headers=headers)
    assert r.status_code == 201, r.text
    task = r.json()
    assert task["status"] == "queued" and task["kind"] == "document"
    task_id = task["id"]
    assert client.get(f"/api/durable-tasks/{task_id}",
                      headers=headers).json()["id"] == task_id
    assert client.get("/api/durable-tasks", headers=headers).json()["tasks"]
    # Unknown kind / unknown id.
    assert client.post("/api/durable-tasks", json={
        "kind": "nope", "title": "t"}, headers=headers).status_code == 422
    assert client.get("/api/durable-tasks/nope",
                      headers=headers).status_code == 404
    # Document progress round-trips through the API.
    r = client.post(f"/api/durable-tasks/{task_id}/document-progress",
                    json={"sections": [{"heading": "A", "content": "b"}],
                          "target_id": "art-9"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["document_state"]["sections"][0]["heading"] == "A"
    assert r.json()["document_state"]["target_id"] == "art-9"
    # Cancel, then retry re-queues.
    assert client.post(f"/api/durable-tasks/{task_id}/cancel",
                       headers=headers).status_code == 200
    assert client.get(f"/api/durable-tasks/{task_id}",
                      headers=headers).json()["status"] == "cancelled"
    # A cancelled task cannot be cancelled again (409).
    assert client.post(f"/api/durable-tasks/{task_id}/cancel",
                       headers=headers).status_code == 409
    r = client.post(f"/api/durable-tasks/{task_id}/retry", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "queued"
    # A queued task cannot be retried (409).
    assert client.post(f"/api/durable-tasks/{task_id}/retry",
                       headers=headers).status_code == 409


def test_durable_tasks_api_document_progress_requires_document(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/durable-tasks", json={
        "kind": "agent", "title": "not a doc"}, headers=headers)
    task_id = r.json()["id"]
    assert client.post(
        f"/api/durable-tasks/{task_id}/document-progress",
        json={"sections": []}, headers=headers).status_code == 422


def test_durable_tasks_api_owner_scoped(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/durable-tasks", json={
        "kind": "general", "title": "mine"}, headers=headers)
    task_id = r.json()["id"]
    # Sangam is single-user: registration 403s once any account
    # exists, so the second account is created directly in the test
    # DB and then signs in through the API like a real second user.
    import secrets

    from backend.auth import _hash_password
    from backend.models import User

    async def _make_second_user():
        salt = secrets.token_hex(16)
        async with _new_session() as db:
            db.add(User(username="p321_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_make_second_user())
    other_headers = _headers_for(client, "p321_other")
    # A second account sees nothing: its list is empty and the id 404s.
    assert client.get("/api/durable-tasks",
                      headers=other_headers).json()["tasks"] == []
    assert client.get(f"/api/durable-tasks/{task_id}",
                      headers=other_headers).status_code == 404


# ---------------------------------------------------------------------------
# (f) Sangam package model
# ---------------------------------------------------------------------------

def _package_dir(tmp_path, name="demo-pack", *, version="1.2.3",
                skills=("demo-skill",), templates=("code-review",),
                themes=("demo-theme",), manifest_name="package.yaml",
                bad_theme=False, unknown_template=False):
    pack = tmp_path / name
    (pack / "skills" / "demo-skill").mkdir(parents=True)
    (pack / "skills" / "demo-skill" / "SKILL.md").write_text(
        "# Demo skill\nA demo.\n", encoding="utf-8")
    (pack / "templates").mkdir(exist_ok=True)
    (pack / "templates" / "intro.md").write_text(
        "# Intro\nHello {{name}}.\n", encoding="utf-8")
    (pack / "themes").mkdir(exist_ok=True)
    token_value = "not-a-colour" if bad_theme else "#3366CC"
    (pack / "themes" / "demo-theme.json").write_text(
        json.dumps({"--accent": token_value}), encoding="utf-8")
    manifest_templates = ["no-such-template"] if unknown_template \
        else list(templates)
    manifest = {
        "name": name,
        "version": version,
        "description": "A demo package.",
        "source": "test",
        "skills": list(skills),
        "templates": manifest_templates,
        "themes": list(themes),
    }
    (pack / manifest_name).write_text(
        json.dumps(manifest), encoding="utf-8")
    return pack


def test_bundled_packs_validate_as_packages():
    """The seven bundled skill packs load as packages — the package
    model is additive, not a second pack system. Coordinator
    re-base (2026-12-10): P3-22 grew science-essentials 5 -> 15
    skills (version 1.0.0 -> 1.1.0) and added template_files, so
    the pinned skill list and the template_files assertion below
    follow the current pack.yaml."""
    packages = list_packages()
    assert len(packages) == 7
    by_name = {p.name: p for p in packages}
    assert by_name["science-essentials"].skills == [
        "literature-review", "data-analysis", "citation-hygiene",
        "science-lit-review", "citation-verify",
        "statistical-analysis", "network-analysis",
        "publication-figures", "large-scale-processing",
        "exploratory-data-analysis", "hypothesis-generation",
        "scientific-brainstorming", "evidence-traceable-writing",
        "citation-management", "scientific-document-processing"]
    assert by_name["science-essentials"].template_files == [
        "literature-synthesis", "research-report"]
    for pkg in packages:
        assert pkg.templates == [] and pkg.themes == []
        if pkg.name != "science-essentials":
            assert pkg.template_files == []


def test_validate_package_rejects_bad_packages(tmp_path):
    good = _package_dir(tmp_path / "good", name="good")
    assert validate_package(good) == []
    # No manifest.
    bare = tmp_path / "bare"
    bare.mkdir()
    assert any("no package.yaml" in e for e in validate_package(bare))
    # Bad semver.
    bad_version = _package_dir(tmp_path / "badver", name="badver",
                               version="1.2")
    assert any("invalid version" in e
               for e in validate_package(bad_version))
    # Name mismatch with the directory (build, then rename the dir —
    # the helper names the directory after the manifest).
    mismatch_src = _package_dir(tmp_path / "mismatch-src", name="demo-pack")
    mismatch = tmp_path / "other-name"
    mismatch_src.rename(mismatch)
    assert any("does not match directory" in e
               for e in validate_package(mismatch))
    # Listed skill missing on disk.
    missing_skill = _package_dir(tmp_path / "miss-skill",
                                 name="miss-skill", skills=("ghost-skill",))
    assert any("ghost-skill" in e
               for e in validate_package(missing_skill))
    # Unknown template reference.
    unknown = _package_dir(tmp_path / "unk-tpl", name="unk-tpl",
                           unknown_template=True)
    assert any("not a known agent task template" in e
               for e in validate_package(unknown))
    # Bad theme token value.
    bad_theme = _package_dir(tmp_path / "bad-theme", name="bad-theme",
                             bad_theme=True)
    assert any("theme demo-theme.json" in e
               for e in validate_package(bad_theme))
    # Empty shipped template file.
    empty_tpl = _package_dir(tmp_path / "empty-tpl", name="empty-tpl")
    (empty_tpl / "templates" / "intro.md").write_text("", encoding="utf-8")
    assert any("intro.md is empty" in e
               for e in validate_package(empty_tpl))
    # Not a directory at all.
    assert validate_package(tmp_path / "nope") == [
        f"not a directory: {tmp_path / 'nope'}"]


def test_load_package_and_install_roundtrip(tmp_path):
    src = _package_dir(tmp_path / "src", name="demo-pack")
    pkg = load_package(src)
    assert pkg.name == "demo-pack" and pkg.version == "1.2.3"
    assert pkg.skills == ["demo-skill"]
    assert pkg.templates == ["code-review"]
    assert pkg.themes == ["demo-theme"]
    assert pkg.template_files == ["intro"]
    root = tmp_path / "packs"
    # P3-59: install records the packages lock — redirect it into
    # the test's tmp tree so the neighbour run never writes the
    # real skills config dir.
    config_root = tmp_path / "config"
    installed = install_package(src, packs_root=root,
                                config_root=config_root)
    assert installed.name == "demo-pack"
    assert (root / "demo-pack" / "package.yaml").exists()
    assert (root / "demo-pack" / "themes" / "demo-theme.json").exists()
    assert load_package(root / "demo-pack").to_dict() == pkg.to_dict()
    # A second install without overwrite is refused; with overwrite
    # it replaces the directory.
    with pytest.raises(ValueError, match="already installed"):
        install_package(src, packs_root=root, config_root=config_root)
    assert install_package(src, packs_root=root, overwrite=True,
                           config_root=config_root).name == "demo-pack"
    # list_packages over the installed root finds it.
    assert [p.name for p in list_packages(packs_root=root)] == ["demo-pack"]


def test_install_package_refuses_invalid(tmp_path):
    bad = _package_dir(tmp_path / "bad", name="bad", bad_theme=True)
    with pytest.raises(ValueError, match="invalid package"):
        install_package(bad, packs_root=tmp_path / "packs")
    assert not (tmp_path / "packs").exists()


def test_packs_to_dict_carries_templates_and_themes(tmp_path):
    """``SkillPack.to_dict`` (the existing packs surface) carries the
    new package members — additive fields, no new endpoint."""
    from backend.skills.packs import list_packs

    pack = next(p for p in list_packs() if p.name == "science-essentials")
    data = pack.to_dict()
    assert data["templates"] == [] and data["themes"] == []
    assert data["skills"]


# ---------------------------------------------------------------------------
# (g) Skill index packages section + tool-surface design check
# ---------------------------------------------------------------------------

def test_skill_index_lists_packages():
    """index.json carries the packages section (name + version +
    skills + templates + themes) from the same generator."""
    index = json.loads(
        (_ROOT / "mainfiles" / "backend" / "skills" / "index.json")
        .read_text(encoding="utf-8"))
    assert index["generated_by"] == "scripts/check_skill_index.py"
    assert len(index["packages"]) == 7
    for pkg in index["packages"]:
        assert {"name", "version", "skills", "templates", "themes",
                "template_files"} <= set(pkg)
    by_name = {p["name"]: p for p in index["packages"]}
    assert by_name["engineering"]["skills"]


def test_skill_index_check_passes():
    """scripts/check_skill_index.py exits 0 when index.json is fresh
    (skills AND packages — a stale packages section fails the check)."""
    proc = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "check_skill_index.py")],
        check=False, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_tool_surface_minimalism_check():
    """D-P321-5: pi ships four built-in tools; Sangam ships 64.
    No tool is stripped — but the loops' offered sets must stay
    subsets of the registry, and the registry count is recorded
    here so the surface cannot grow silently past review."""
    # P3-56: the count moves 12 -> 13 — P3-41 added render_motion_scene
    # (the chat motion tool, already in CHAT_AGENT_TOOLS, which this
    # test asserts is a subset) without moving the pin. Reviewed: all
    # 13 names are legitimate Sangam tools, no silent growth.
    # P7-8: 13 -> 17 — calendar_list/create/update/delete_event
    # (personal-workspace calendar; writes ask-tier). Reviewed.
    # P7-9: 17 -> 20 — email_list/read/create_draft (inbox; all
    # ask-tier, deliberately no send tool). Reviewed.
    # P7-10: 20 -> 21 — run_programmatic_tools (sandboxed multi-tool
    # program, safe tools only from a model call). Reviewed P7-19.
    # P8-CODE-1: 21 -> 25 — typed git_status/git_diff/git_log/
    # git_commit (argv-only, contained; commit ask-tier).
    # P8-AGENT-2: 25 -> 28 — ask_user/wait_timer/diary_write
    # (agent-in-chat; diary ask-tier). Reviewed Phase 8 FIX-1:
    # result schemas, audit verdicts, capability routing and
    # permission tiers registered for all seven.
    # P9-AGENT-LIVE: 28 -> 48 — twenty feature tools so any capable
    # model performs every Sangam area live (memory, knowledge,
    # notes, artifacts/diagrams/design, automations, life, budgets,
    # models, connectors, agents/skills, voice, publish, evals);
    # reads owner-scoped allow-tier, writes ask-tier, schemas/audit/
    # routing registered for all twenty. Reviewed.
    # P10-AGENT: 48 -> 62 — fourteen feature tools (read/update/
    # delete existing work, automation on/off, projects/goals/
    # tasks); deletes ask-tier + chat-approval-gated, undo spec for
    # every mutating tool. Reviewed.
    # P16-LEFTOVERS: 62 -> 63 — edit_photo, local photo finishing
    # (ask-tier, original kept, undo deletes the copy; email still
    # has no send tool). Reviewed.
    # P17-CAPABILITY: 63 -> 64 — everyday_tool, read-only bill split
    # + data format (allow-tier, stores nothing, passwords refused).
    names = set(default_registry.names())
    assert len(names) == 105  # +P17 extract_web_page + everyday_tool + P47 workflow x7 + surface/settings x5 + what_needs_me + P48 undo x2 + delegate x4 + night x2 + P50-JARVIS x4 + P51-JARVIS x4 + RAA-F computer x11
    assert set(CHAT_AGENT_TOOLS) <= names
    assert set(CODE_AGENT_TOOLS) <= names
    assert set(CHAT_AGENT_TOOLS) | set(CODE_AGENT_TOOLS) <= names
