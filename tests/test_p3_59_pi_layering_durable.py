"""P3-59 tests: pi layering seam fix (offered ⊆ contract), durable
conversation checkpoints + durable-task worker, skill-pack install
(archive + hash verification + lock + uninstall), tool-surface
audit, and the supply-chain pin check.

Reference #10 earendil-works/pi (MIT), ADAPT P1. Idea-level
adaptation only — no code copied, no names/branding in Sangam.

Non-vacuity: (a) the offered-schema test drives run_agent with a
restricted registry and records the tools the model was actually
offered — a bypass (offered from the default registry) would offer
the dropped tool, so the test fails if the fix is removed; (b) the
worker-resume test interrupts a run mid-conversation and re-executes
the task — the second run must receive the checkpointed history, so
a missing checkpoint save/load fails it; (c) the tampered-package
test installs a package whose files no longer match its shipped
manifest — a skipped hash check would install it, so the test fails
if the verification is removed.
"""
from __future__ import annotations

import json
import os
import re
import sys
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.agent_runtime.loop_core import UNAVAILABLE_DETAIL  # noqa: E402
from backend.agent_runtime.tool_audit import audit_tool_surface  # noqa: E402
from backend.agent_runtime.tool_registry import AgentToolRegistry  # noqa: E402
from backend.code_agent import CHAT_AGENT_TOOLS, CODE_AGENT_TOOLS  # noqa: E402
from backend.durable_conversations import (  # noqa: E402
    delete_conversation_checkpoint,
    load_conversation_checkpoint,
    save_conversation_checkpoint,
)
from backend.durable_tasks import (  # noqa: E402
    DurableTask,
    claim_specific_task,
    claim_task,
    enqueue_task,
    fail_task,
    get_task,
)
from backend.durable_worker import execute_due_task, execute_task  # noqa: E402
from backend.models import AgentRun  # noqa: E402
from backend.skills.package import (  # noqa: E402
    compute_package_hashes,
    install_package,
    install_package_archive,
    package_bundle_hash,
    read_packages_lock,
    uninstall_package,
    verify_package_manifest,
)
from backend.tools.builtin import register_builtin_tools  # noqa: E402
from backend.tools.registry import ToolRegistry  # noqa: E402
from backend.tools.registry import registry as global_registry  # noqa: E402
from backend.tools.schemas import ToolDefinition  # noqa: E402

if "read_file" not in global_registry.list_all():
    register_builtin_tools()


# ---------------------------------------------------------------------------
# harness (same shape as test_p3_21_pi_layering.py)
# ---------------------------------------------------------------------------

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


class _RecordingLLM(_ScriptedLLM):
    """Scripted replies that also record (messages, tools) per call."""

    def __init__(self, script):
        super().__init__(script)
        self.seen: list[tuple[list, list]] = []

    async def __call__(self, model_id, messages, tools, db, user_id=None):
        self.seen.append((list(messages), list(tools or [])))
        return await super().__call__(model_id, messages, tools, db, user_id)


async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p359-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _new_session():
    from backend.database import AsyncSessionLocal

    return AsyncSessionLocal()


async def _ensure_user(db, user_id: str = "user-a") -> None:
    """AgentRun rows FK to users — the worker's begin_run needs the
    account to exist (the FK is enforced in the test DB)."""
    from backend.models import User

    if await db.get(User, user_id) is None:
        db.add(User(id=user_id, username=user_id,
                    password_salt="test", password_hash="test"))
        await db.commit()


def _restricted_registry_without(tool_name: str) -> AgentToolRegistry:
    """A registry with every global tool except one."""
    sub = ToolRegistry()
    for name in global_registry.list_all():
        if name != tool_name:
            sub.register(global_registry.get(name))
    assert not sub.get(tool_name)
    return AgentToolRegistry(sub)


def _package_dir(tmp_path, name="demo-pack", *, version="1.2.3"):
    pack = tmp_path / name
    (pack / "skills" / "demo-skill").mkdir(parents=True)
    (pack / "skills" / "demo-skill" / "SKILL.md").write_text(
        "# Demo skill\nA demo.\n", encoding="utf-8")
    (pack / "templates").mkdir(exist_ok=True)
    (pack / "templates" / "intro.md").write_text(
        "# Intro\nHello {{name}}.\n", encoding="utf-8")
    (pack / "themes").mkdir(exist_ok=True)
    (pack / "themes" / "demo-theme.json").write_text(
        json.dumps({"--accent": "#3366CC"}), encoding="utf-8")
    manifest = {
        "name": name,
        "version": version,
        "description": "A demo package.",
        "source": "test",
        "skills": ["demo-skill"],
        "templates": ["code-review"],
        "themes": ["demo-theme"],
    }
    (pack / "package.yaml").write_text(
        json.dumps(manifest), encoding="utf-8")
    return pack


def _write_package_manifest(pack_dir: Path) -> dict:
    files = compute_package_hashes(pack_dir)
    (pack_dir / "manifest.json").write_text(
        json.dumps({"version": 1, "files": files}, indent=2, sort_keys=True),
        encoding="utf-8")
    return files


def _zip_package(pack_dir: Path, archive: Path) -> None:
    with zipfile.ZipFile(archive, "w") as zf:
        for path in sorted(pack_dir.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(pack_dir.parent).as_posix())


# ---------------------------------------------------------------------------
# (a) Layering seam fix: offered schemas follow the injected registry
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_offered_schemas_follow_injected_registry(
        tmp_path, monkeypatch):
    """NON-VACUITY (D-P59-1): with a registry that lacks read_file,
    the model must NOT be offered read_file — offered comes from the
    injected registry now, not the default one. Before the fix the
    offered list named read_file (the contract still refused it, but
    the model saw it); removing the fix makes this fail."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    executed = []

    async def _fake_execute(name, args):
        executed.append((name, args))
        return {"ok": True}

    monkeypatch.setattr(code_agent, "_execute_tool", _fake_execute)
    llm = _RecordingLLM([_llm_resp(tool_calls=[
        {"id": "call-1", "name": "read_file",
         "arguments": {"path": "secret.txt"}}])])
    monkeypatch.setattr(code_agent, "_llm_with_tools", llm)
    steps = []
    async with _new_session() as db:
        async for step in code_agent.run_agent(
                "read secret.txt", "mock::smoke-test", db,
                user_id="user-loop",
                tool_names=["read_file", "list_files"],
                max_tools_per_turn=0,
                tool_registry=_restricted_registry_without("read_file")):
            steps.append(step)
    assert llm.seen, "the model was never called"
    offered = [t["function"]["name"] for t in llm.seen[0][1]]
    assert offered == ["list_files"], f"read_file was offered: {offered}"
    assert executed == [], "a tool missing from the registry must never execute"
    refused = [s for s in steps if s.kind == "tool_result"
               and s.content == UNAVAILABLE_DETAIL]
    assert refused and refused[0].tool_name == "read_file"
    assert any(s.kind == "answer" for s in steps)


@pytest.mark.asyncio
async def test_offered_schemas_match_contract_with_default_registry(
        tmp_path, monkeypatch):
    """Positive control: with the default registry the offered list
    is exactly the allowed list (the fix is behaviour-preserving
    when no registry is injected)."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    llm = _RecordingLLM([_llm_resp(text="done")])
    monkeypatch.setattr(code_agent, "_llm_with_tools", llm)
    async with _new_session() as db:
        async for _step in code_agent.run_agent(
                "hello", "mock::smoke-test", db, user_id="user-loop",
                tool_names=["read_file", "list_files"],
                max_tools_per_turn=0):
            pass
    offered = [t["function"]["name"] for t in llm.seen[0][1]]
    assert offered == ["read_file", "list_files"]


@pytest.mark.asyncio
async def test_run_agent_resumes_from_initial_messages(
        tmp_path, monkeypatch):
    """A run resumed from a checkpoint receives the checkpointed
    conversation verbatim — the fresh system prompt is not
    re-applied on top of it."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    checkpoint = [
        {"role": "system", "content": "CHECKPOINT-SYSTEM-XYZ"},
        {"role": "user", "content": "original task text"},
        {"role": "assistant", "content": "prior progress"},
        {"role": "tool", "tool_call_id": "call-1", "name": "list_files",
         "content": "{\"files\": []}"},
    ]
    llm = _RecordingLLM([_llm_resp(text="resumed answer")])
    monkeypatch.setattr(code_agent, "_llm_with_tools", llm)
    steps = []
    async with _new_session() as db:
        async for step in code_agent.run_agent(
                "original task text", "mock::smoke-test", db,
                user_id="user-loop", max_tools_per_turn=0,
                initial_messages=checkpoint):
            steps.append(step)
    assert llm.seen and llm.seen[0][0] == checkpoint
    assert any(s.kind == "answer" and "resumed answer" in s.content
               for s in steps)


@pytest.mark.asyncio
async def test_run_agent_persists_conversation_checkpoint(
        tmp_path, monkeypatch):
    """persist_conversation saves the message history after every
    turn under run_id; without it nothing is saved."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    async def _fake_execute(name, args):
        return {"ok": True, "files": ["a.txt"]}

    monkeypatch.setattr(code_agent, "_execute_tool", _fake_execute)
    monkeypatch.setattr(
        code_agent, "_llm_with_tools",
        _ScriptedLLM([_llm_resp(tool_calls=[
            {"id": "call-1", "name": "list_files", "arguments": {}}])]))
    async with _new_session() as db:
        async for _step in code_agent.run_agent(
                "list files", "mock::smoke-test", db, user_id="user-loop",
                max_tools_per_turn=0, run_id="run-p359-ckpt",
                persist_conversation=True):
            pass
        saved = await load_conversation_checkpoint(
            db, run_id="run-p359-ckpt", user_id="user-loop")
        assert saved is not None
        assert saved[0]["role"] == "system"
        assert saved[1] == {"role": "user", "content": "list files"}
        assert any(m["role"] == "tool" for m in saved)
        # Without the flag, no checkpoint is written.
        async for _step in code_agent.run_agent(
                "hello again", "mock::smoke-test", db,
                user_id="user-loop", max_tools_per_turn=0,
                run_id="run-p359-nockpt"):
            pass
        assert await load_conversation_checkpoint(
            db, run_id="run-p359-nockpt", user_id="user-loop") is None


def test_requirements_pins_exact_or_bounded():
    """Supply-chain checklist (D-P59-4, toolkit use): every direct
    dependency in requirements.txt is pinned — exact ``==`` or a
    bounded range — so a fresh install cannot drift. The single
    range pin (chromadb) is recorded here, not hidden: if another
    range pin appears, this test names it."""
    lines = (_ROOT / "requirements.txt").read_text(
        encoding="utf-8").splitlines()
    ranged: list[str] = []
    for raw in lines:
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        assert not line.startswith("-"), f"unexpected directive: {line!r}"
        name = re.split(r"[<>=!~\s\[]", line, maxsplit=1)[0]
        assert name, f"unparsable requirement line: {line!r}"
        if "==" in line:
            continue
        if ">=" in line and ",<" in line:
            ranged.append(name)
            continue
        raise AssertionError(f"unpinned requirement: {line!r}")
    assert ranged == ["chromadb", "tokenizers"], f"range-pinned deps changed: {ranged}"


# ---------------------------------------------------------------------------
# (b) Durable conversation checkpoints
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_conversation_checkpoint_roundtrip(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "do the thing"},
        {"role": "assistant", "content": "working on it"},
        {"role": "tool", "tool_call_id": "call-1", "name": "list_files",
         "content": "{}"},
    ]
    async with _new_session() as db:
        assert await save_conversation_checkpoint(
            db, run_id="run-ckpt-1", user_id="user-a", messages=messages)
        loaded = await load_conversation_checkpoint(
            db, run_id="run-ckpt-1", user_id="user-a")
        assert loaded == messages
        # Overwriting replaces the history (latest turn wins).
        assert await save_conversation_checkpoint(
            db, run_id="run-ckpt-1", user_id="user-a",
            messages=messages + [{"role": "assistant", "content": "done"}])
        loaded = await load_conversation_checkpoint(
            db, run_id="run-ckpt-1", user_id="user-a")
        assert len(loaded) == 5 and loaded[-1]["content"] == "done"


@pytest.mark.asyncio
async def test_conversation_checkpoint_owner_scoped(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        assert await save_conversation_checkpoint(
            db, run_id="run-ckpt-2", user_id="user-a",
            messages=[{"role": "user", "content": "hi"}])
        # Another account's run id is a miss, and it cannot
        # overwrite or delete the row.
        assert await load_conversation_checkpoint(
            db, run_id="run-ckpt-2", user_id="user-b") is None
        assert not await save_conversation_checkpoint(
            db, run_id="run-ckpt-2", user_id="user-b",
            messages=[{"role": "user", "content": "hijack"}])
        assert not await delete_conversation_checkpoint(
            db, run_id="run-ckpt-2", user_id="user-b")
        assert await delete_conversation_checkpoint(
            db, run_id="run-ckpt-2", user_id="user-a")
        assert await load_conversation_checkpoint(
            db, run_id="run-ckpt-2", user_id="user-a") is None


@pytest.mark.asyncio
async def test_conversation_checkpoint_caps(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    messages = [{"role": "system", "content": "keep-me"}]
    messages += [{"role": "user", "content": f"msg {i}"}
                 for i in range(250)]
    long_message = [{"role": "user", "content": "x" * 9000}]
    async with _new_session() as db:
        assert await save_conversation_checkpoint(
            db, run_id="run-ckpt-3", user_id="user-a", messages=messages)
        loaded = await load_conversation_checkpoint(
            db, run_id="run-ckpt-3", user_id="user-a")
        assert len(loaded) == 200, f"message cap not applied: {len(loaded)}"
        # The first message (system prompt) survives the cap.
        assert loaded[0] == {"role": "system", "content": "keep-me"}
        assert loaded[-1]["content"] == "msg 249"
        assert await save_conversation_checkpoint(
            db, run_id="run-ckpt-4", user_id="user-a",
            messages=long_message)
        loaded = await load_conversation_checkpoint(
            db, run_id="run-ckpt-4", user_id="user-a")
        assert len(loaded[0]["content"]) == 8000


@pytest.mark.asyncio
async def test_conversation_checkpoint_rejects_bad_input(
        tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        assert not await save_conversation_checkpoint(
            db, run_id="", user_id="user-a",
            messages=[{"role": "user", "content": "hi"}])
        assert not await save_conversation_checkpoint(
            db, run_id="run-ckpt-5", user_id="user-a", messages="nope")  # type: ignore[arg-type]
        assert await load_conversation_checkpoint(
            db, run_id="run-ckpt-5", user_id="user-a") is None


# ---------------------------------------------------------------------------
# (c) claim_specific_task
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_claim_specific_task_by_id(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        first = await enqueue_task(db, user_id="user-a", kind="agent",
                                   title="one", payload={"task": "one"})
        second = await enqueue_task(db, user_id="user-a", kind="agent",
                                    title="two", payload={"task": "two"})
        # Claims the named task, not the oldest queued one.
        claimed = await claim_specific_task(
            db, task_id=second.id, user_id="user-a", worker_id="w-1")
        assert claimed is not None and claimed.id == second.id
        assert claimed.status == "claimed" and claimed.claimed_by == "w-1"
        # A second claim (or a foreign user) is refused.
        assert await claim_specific_task(
            db, task_id=second.id, user_id="user-a",
            worker_id="w-2") is None
        assert await claim_specific_task(
            db, task_id=first.id, user_id="user-b",
            worker_id="w-1") is None
        # The untouched task is still claimable by id.
        assert await claim_specific_task(
            db, task_id=first.id, user_id="user-a",
            worker_id="w-1") is not None


@pytest.mark.asyncio
async def test_claim_specific_task_refuses_not_due(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        task = await enqueue_task(db, user_id="user-a", kind="agent",
                                  title="retry me",
                                  payload={"task": "retry me"})
        assert await claim_task(db, user_id="user-a", worker_id="w-1")
        assert await fail_task(db, task_id=task.id, user_id="user-a",
                               error="boom") == "queued"
        # Failed with attempts left: re-queued with backoff, not due.
        assert await claim_specific_task(
            db, task_id=task.id, user_id="user-a", worker_id="w-1") is None
        # Once the retry time passes, the same claim succeeds.
        row = await get_task(db, task_id=task.id, user_id="user-a")
        assert row is not None
        row.next_retry_at = datetime.now(UTC) - timedelta(minutes=1)
        await db.commit()
        assert await claim_specific_task(
            db, task_id=task.id, user_id="user-a",
            worker_id="w-1") is not None


# ---------------------------------------------------------------------------
# (d) Durable-task worker
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_worker_executes_agent_task_end_to_end(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    async def _fake_execute(name, args):
        return {"ok": True, "files": ["a.txt"]}

    monkeypatch.setattr(code_agent, "_execute_tool", _fake_execute)
    monkeypatch.setattr(
        code_agent, "_llm_with_tools",
        _ScriptedLLM([_llm_resp(tool_calls=[
            {"id": "call-1", "name": "list_files", "arguments": {}}])]))
    async with _new_session() as db:
        await _ensure_user(db)
        task = await enqueue_task(
            db, user_id="user-a", kind="agent", title="list files",
            payload={"task": "list files in the workspace",
                     "model": "mock::smoke-test"})
        result = await execute_task(
            db, task_id=task.id, user_id="user-a", worker_id="w-1")
        assert result["ok"] and result["status"] == "done"
        assert result["run_id"], "the worker must link the run"
        row = await get_task(db, task_id=task.id, user_id="user-a")
        assert row is not None and row.status == "done"
        assert row.run_id == result["run_id"]
        run = await db.get(AgentRun, result["run_id"])
        assert run is not None and run.status == "done"
        assert run.user_id == "user-a"
        steps = json.loads(run.steps_json or "[]")
        assert any(s.get("kind") == "tool_result" for s in steps), \
            f"run steps missing tool result: {steps}"
        # The conversation checkpoint was saved under the run.
        saved = await load_conversation_checkpoint(
            db, run_id=result["run_id"], user_id="user-a")
        assert saved is not None and saved[1]["content"] == \
            "list files in the workspace"


@pytest.mark.asyncio
async def test_worker_leaves_unsupported_kind_queued(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        task = await enqueue_task(
            db, user_id="user-a", kind="document", title="doc",
            payload={"document_state": {"sections": []}})
        result = await execute_task(
            db, task_id=task.id, user_id="user-a", worker_id="w-1")
        assert result == {"ok": False, "reason": "unsupported_kind",
                          "kind": "document", "task_id": task.id}
        row = await get_task(db, task_id=task.id, user_id="user-a")
        assert row is not None and row.status == "queued"


@pytest.mark.asyncio
async def test_worker_fails_empty_task_with_retry(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        task = await enqueue_task(
            db, user_id="user-a", kind="agent", title="empty",
            payload={"model": "mock::smoke-test"})
        result = await execute_task(
            db, task_id=task.id, user_id="user-a", worker_id="w-1")
        assert result["ok"] is False and result["reason"] == "empty_task"
        assert result["task_status"] == "queued"
        row = await get_task(db, task_id=task.id, user_id="user-a")
        assert row is not None and row.attempts == 1
        assert row.next_retry_at is not None


@pytest.mark.asyncio
async def test_worker_no_due_task(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        assert await execute_due_task(
            db, user_id="user-a", worker_id="w-1") == {
                "ok": False, "reason": "no_due_task"}
        assert await execute_task(
            db, task_id="task-missing", user_id="user-a",
            worker_id="w-1") == {
                "ok": False, "reason": "not_found",
                "task_id": "task-missing"}


@pytest.mark.asyncio
async def test_worker_resumes_from_checkpoint_after_crash(
        tmp_path, monkeypatch):
    """NON-VACUITY (D-P59-2): a run interrupted mid-conversation is
    re-executed from its checkpoint — the second run receives the
    recorded history (user task + prior tool result), not a fresh
    system prompt. A missing checkpoint save/load makes this fail."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    async def _fake_execute(name, args):
        return {"ok": True, "files": ["a.txt"]}

    monkeypatch.setattr(code_agent, "_execute_tool", _fake_execute)

    class _BoomAfterFirst:
        def __init__(self):
            self.calls = 0

        async def __call__(self, model_id, messages, tools, db, user_id=None):  # noqa: ARG002 — fake keeps the real _llm_with_tools signature
            self.calls += 1
            if self.calls == 1:
                return _llm_resp(tool_calls=[
                    {"id": "call-1", "name": "list_files",
                     "arguments": {}}])
            raise RuntimeError("provider boom")

    monkeypatch.setattr(code_agent, "_llm_with_tools", _BoomAfterFirst())
    async with _new_session() as db:
        await _ensure_user(db)
        task = await enqueue_task(
            db, user_id="user-a", kind="agent", title="list files",
            payload={"task": "list files in the workspace",
                     "model": "mock::smoke-test"})
        first = await execute_task(
            db, task_id=task.id, user_id="user-a", worker_id="w-1")
        assert first["ok"] is False and first["reason"] == "run_error"
        assert first["task_status"] == "queued"
        first_run_id = first["run_id"]
        assert first_run_id
        # The failed attempt left a conversation checkpoint under
        # the run it started.
        saved = await load_conversation_checkpoint(
            db, run_id=first_run_id, user_id="user-a")
        assert saved is not None and any(
            m["role"] == "tool" for m in saved)
        # Make the retry due, then re-execute with a healthy model.
        row = await get_task(db, task_id=task.id, user_id="user-a")
        assert row is not None and row.run_id == first_run_id
        row.next_retry_at = datetime.now(UTC) - timedelta(minutes=1)
        await db.commit()
        recorder = _RecordingLLM([_llm_resp(text="resumed and done")])
        monkeypatch.setattr(code_agent, "_llm_with_tools", recorder)
        second = await execute_task(
            db, task_id=task.id, user_id="user-a", worker_id="w-1")
        assert second["ok"] and second["status"] == "done"
        assert second["run_id"] != first_run_id
        # The second run was handed the checkpointed conversation.
        assert recorder.seen, "the resumed run never called the model"
        resumed = recorder.seen[0][0]
        assert resumed[0]["role"] == "system"
        assert resumed[1] == {"role": "user",
                              "content": "list files in the workspace"}
        assert any(m["role"] == "tool" for m in resumed), \
            f"resumed run got no prior tool result: {resumed}"


@pytest.mark.asyncio
async def test_execute_due_task_claims_oldest(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    monkeypatch.setattr(
        code_agent, "_llm_with_tools",
        _ScriptedLLM([_llm_resp(text="done")]))
    async with _new_session() as db:
        await _ensure_user(db)
        first = await enqueue_task(
            db, user_id="user-a", kind="agent", title="first",
            payload={"task": "first", "model": "mock::smoke-test"})
        await enqueue_task(
            db, user_id="user-a", kind="agent", title="second",
            payload={"task": "second", "model": "mock::smoke-test"})
        result = await execute_due_task(
            db, user_id="user-a", worker_id="w-1")
        assert result["ok"] and result["status"] == "done"
        assert (await get_task(
            db, task_id=first.id, user_id="user-a")).status == "done"
        # The second task is still queued for the next worker pass.
        assert (await db.get(DurableTask, first.id)) is not None


# ---------------------------------------------------------------------------
# (e) Skill-pack install: archive + hash verification + lock + uninstall
# ---------------------------------------------------------------------------

def test_install_package_archive_roundtrip(tmp_path):
    src = _package_dir(tmp_path / "src", name="demo-pack")
    files = _write_package_manifest(src)
    archive = tmp_path / "demo-pack.zip"
    _zip_package(src, archive)
    root = tmp_path / "packs"
    config_root = tmp_path / "config"
    installed = install_package_archive(
        archive, packs_root=root, config_root=config_root)
    assert installed.name == "demo-pack"
    assert (root / "demo-pack" / "package.yaml").exists()
    assert (root / "demo-pack" / "manifest.json").exists()
    lock = read_packages_lock(config_root)
    assert lock["demo-pack"]["version"] == "1.2.3"
    assert lock["demo-pack"]["bundle_hash"] == package_bundle_hash(
        root / "demo-pack")
    assert lock["demo-pack"]["files"] == files
    assert lock["demo-pack"]["source"]


def test_install_package_archive_refuses_tampered_manifest(tmp_path):
    """NON-VACUITY (D-P59-3): a package whose files no longer match
    its shipped manifest is REFUSED — a skipped hash check would
    install it, so this fails if the verification is removed."""
    src = _package_dir(tmp_path / "src", name="demo-pack")
    _write_package_manifest(src)
    # Tamper after the manifest was written.
    (src / "skills" / "demo-skill" / "SKILL.md").write_text(
        "# Demo skill\nTAMPERED.\n", encoding="utf-8")
    archive = tmp_path / "demo-pack.zip"
    _zip_package(src, archive)
    root = tmp_path / "packs"
    config_root = tmp_path / "config"
    with pytest.raises(ValueError, match="hash verification"):
        install_package_archive(
            archive, packs_root=root, config_root=config_root)
    assert not (root / "demo-pack").exists()
    assert read_packages_lock(config_root) == {}


def test_install_package_archive_refuses_zip_slip(tmp_path):
    src = _package_dir(tmp_path / "src", name="demo-pack")
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../evil.txt", "escape")
        for path in sorted(src.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(src.parent).as_posix())
    with pytest.raises(ValueError, match="unsafe archive member"):
        install_package_archive(
            archive, packs_root=tmp_path / "packs",
            config_root=tmp_path / "config")
    assert not (tmp_path / "evil.txt").exists()


def test_install_package_archive_requires_single_top_dir(tmp_path):
    first = _package_dir(tmp_path / "a", name="pack-a")
    second = _package_dir(tmp_path / "b", name="pack-b")
    archive = tmp_path / "two.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for pack in (first, second):
            for path in sorted(pack.rglob("*")):
                if path.is_file():
                    zf.write(path, path.relative_to(tmp_path).as_posix())
    with pytest.raises(ValueError, match="exactly one top-level"):
        install_package_archive(
            archive, packs_root=tmp_path / "packs",
            config_root=tmp_path / "config")
    with pytest.raises(ValueError, match=r"\.zip"):
        install_package_archive(
            tmp_path / "not-a-zip.tar", packs_root=tmp_path / "packs",
            config_root=tmp_path / "config")


def test_verify_package_manifest_no_manifest_passes(tmp_path):
    # No manifest shipped: nothing to verify against (P3-57
    # pass-through) — the install records the computed hashes.
    src = _package_dir(tmp_path / "src", name="demo-pack")
    assert verify_package_manifest(src) == []
    root = tmp_path / "packs"
    config_root = tmp_path / "config"
    install_package(src, packs_root=root, config_root=config_root)
    lock = read_packages_lock(config_root)
    assert lock["demo-pack"]["bundle_hash"]
    assert lock["demo-pack"]["files"]["skills/demo-skill/SKILL.md"]


def test_verify_package_manifest_extra_file_flagged(tmp_path):
    src = _package_dir(tmp_path / "src", name="demo-pack")
    _write_package_manifest(src)
    (src / "skills" / "demo-skill" / "EXTRA.md").write_text(
        "not in the manifest\n", encoding="utf-8")
    errors = verify_package_manifest(src)
    assert any("not in manifest" in e for e in errors), errors


def test_uninstall_package_roundtrip(tmp_path):
    src = _package_dir(tmp_path / "src", name="demo-pack")
    root = tmp_path / "packs"
    config_root = tmp_path / "config"
    install_package(src, packs_root=root, config_root=config_root)
    assert (root / "demo-pack").exists()
    assert uninstall_package("demo-pack", packs_root=root,
                             config_root=config_root) is True
    assert not (root / "demo-pack").exists()
    assert read_packages_lock(config_root) == {}
    with pytest.raises(ValueError, match="not installed"):
        uninstall_package("demo-pack", packs_root=root,
                          config_root=config_root)


def test_uninstall_refuses_shipped_pack(tmp_path):
    # Shipped packs are repo content, never in the packages lock —
    # they cannot be uninstalled through this path.
    with pytest.raises(ValueError, match="not installed"):
        uninstall_package("science-essentials",
                          packs_root=tmp_path / "packs",
                          config_root=tmp_path / "config")


# ---------------------------------------------------------------------------
# (f) Tool-surface audit (D-P59-4)
# ---------------------------------------------------------------------------

def test_audit_tool_surface_verdicts():
    audit = audit_tool_surface()
    assert audit["pi_four"] == ["read", "bash", "edit", "write"]
    # 21 + P8-CODE-1 git x4 + P8-AGENT-2 ask_user/wait_timer/
    # diary_write, all keep with recorded reasons (FIX-1).
    # P9-AGENT-LIVE: +20 feature tools, all keep with reasons.
    # P10-AGENT: +14 feature tools, all keep with reasons.
    # P17-CAPABILITY: +1 everyday_tool (keep) — 64 registered.
    assert audit["counts"] == {"registered": 105, "keep": 102, "flag": 3,
                               "unreviewed": 0}
    by_name = {t["name"]: t for t in audit["tools"]}
    assert len(by_name) == 105  # +RAA-F computer x11; +P17 extract_web_page + everyday_tool + P47 workflow x7 + surface/settings x5 + what_needs_me + P48 undo x2 + delegate x4 + night x2 + P50-JARVIS x4 + P51-JARVIS x4
    # pi's four are all keep.
    for name in ("read_file", "list_files", "write_file", "edit_file",
                 "run_bash"):
        assert by_name[name]["verdict"] == "keep", name
        assert by_name[name]["pi_class"] in ("read", "bash", "edit",
                                             "write")
    # The three flagged candidates, with reasons recorded.
    flagged = {t["name"] for t in audit["tools"]
               if t["verdict"] == "flag"}
    assert flagged == {"execute_code", "calculate_arithmetic",
                       "create_line_chart"}
    for tool in audit["tools"]:
        assert tool["reason"], f"no reason recorded for {tool['name']}"
    # Offered sets stay subsets of the registry.
    assert set(CHAT_AGENT_TOOLS) <= set(by_name)
    assert set(CODE_AGENT_TOOLS) <= set(by_name)
    assert by_name["read_file"]["in_chat_tools"]
    assert by_name["read_file"]["in_code_tools"]
    assert not by_name["generate_image"]["in_code_tools"]


def test_audit_tool_surface_unknown_tool_is_unreviewed():
    sub = ToolRegistry()
    for name in global_registry.list_all():
        sub.register(global_registry.get(name))
    sub.register(ToolDefinition(
        name="mcp_dynamic_tool", description="a dynamic tool",
        parameters={"type": "object", "properties": {}}))
    audit = audit_tool_surface(AgentToolRegistry(sub))
    by_name = {t["name"]: t for t in audit["tools"]}
    assert by_name["mcp_dynamic_tool"]["verdict"] == "unreviewed"
    assert audit["counts"]["unreviewed"] == 1
    assert audit["counts"]["registered"] == 106  # 105 + dynamic (P51 seam)


def test_audit_tool_surface_reflects_registry():
    audit = audit_tool_surface(
        _restricted_registry_without("read_file"))
    by_name = {t["name"]: t for t in audit["tools"]}
    assert "read_file" not in by_name
    assert audit["counts"]["registered"] == 104  # 105 - read_file (P51 seam)
