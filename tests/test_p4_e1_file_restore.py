"""P4-E1 tests: code-agent file-restore rewind (G-04).

Snapshot taken before the run's first edit; restore of modified /
created / deleted files; conversation-only restore leaves files alone;
non-git workspaces work (git HEAD recorded only when a repo exists).

Non-vacuity: (a) the loop test drives run_agent with a scripted model
that really writes a file through the real write_file tool — removing
the snapshot hook leaves no snapshot row, so the test fails; (b) the
restore test mutates / creates / deletes files after the snapshot and
compares restored bytes with ``cmp``-exact reads — a restore that
writes the post-run bytes (or skips the delete / recreate) fails;
(c) the scope test saves a real P3-59 checkpoint and asserts a
conversation-only restore deletes it while the file bytes stay
untouched — a conversation restore that also touched files fails.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.code_agent import CODE_AGENT_TOOLS  # noqa: E402
from backend.durable_conversations import (  # noqa: E402
    load_conversation_checkpoint,
    save_conversation_checkpoint,
)
from backend.run_file_snapshots import (  # noqa: E402
    MAX_FILE_BYTES,
    RunFileSnapshot,
    restore_run,
    restore_run_files,
    snapshot_before_edit,
)
from backend.tools.builtin import register_builtin_tools  # noqa: E402
from backend.tools.registry import registry as global_registry  # noqa: E402

if "read_file" not in global_registry.list_all():
    register_builtin_tools()


# ---------------------------------------------------------------------------
# harness (same shape as test_p3_59_pi_layering_durable.py)
# ---------------------------------------------------------------------------


def _llm_resp(text="", tool_calls=None, usage=None, finish=None):
    message = SimpleNamespace(
        content=text,
        tool_calls=[
            SimpleNamespace(
                id=call.get("id", f"call-{i + 1}"),
                type="function",
                function=SimpleNamespace(
                    name=call["name"], arguments=json.dumps(call.get("arguments", {}))
                ),
            )
            for i, call in enumerate(tool_calls or [])
        ],
    )
    return SimpleNamespace(
        id="resp-1",
        model="mock::smoke-test",
        choices=[
            SimpleNamespace(
                message=message,
                finish_reason=finish or ("tool_calls" if tool_calls else "stop"),
                index=0,
            )
        ],
        usage=(
            SimpleNamespace(prompt_tokens=usage or 0, completion_tokens=0, total_tokens=usage or 0)
            if usage is not None
            else None
        ),
    )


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


async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p4e1-test.db")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _new_session():
    from backend.database import AsyncSessionLocal

    return AsyncSessionLocal()


async def _ensure_user(db, user_id: str = "user-a") -> None:
    """Rows FK to users — the loop's journal + snapshot need the
    account to exist (the FK is enforced in the test DB)."""
    from backend.models import User

    if await db.get(User, user_id) is None:
        db.add(User(id=user_id, username=user_id, password_salt="test", password_hash="test"))
        await db.commit()


async def _snapshot_rows(db, run_id):
    from sqlalchemy import select

    return (
        (
            await db.execute(
                select(RunFileSnapshot)
                .where(RunFileSnapshot.run_id == run_id)
                .order_by(RunFileSnapshot.path)
            )
        )
        .scalars()
        .all()
    )


# ---------------------------------------------------------------------------
# (a) snapshot before the first edit, via the real loop + real tool
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_snapshot_taken_before_first_edit_via_loop(tmp_path, monkeypatch):
    """NON-VACUITY (D-P4-E1-2): the scripted model really writes the
    file through the real write_file tool (twice — the second write
    must NOT overwrite the snapshot). Removing the run_agent hook
    leaves no snapshot row, so this fails."""
    await _setup_db_async(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    target = ws / "notes.txt"
    target.write_bytes(b"BEFORE\n")
    from backend import code_agent

    llm = _ScriptedLLM(
        [
            _llm_resp(
                tool_calls=[
                    {
                        "id": "call-1",
                        "name": "write_file",
                        "arguments": {"path": "notes.txt", "content": "AFTER\n"},
                    }
                ]
            ),
            _llm_resp(
                tool_calls=[
                    {
                        "id": "call-2",
                        "name": "write_file",
                        "arguments": {"path": "notes.txt", "content": "AFTER-2\n"},
                    }
                ]
            ),
        ]
    )
    monkeypatch.setattr(code_agent, "_llm_with_tools", llm)
    async with _new_session() as db:
        await _ensure_user(db)
        steps = []
        async for step in code_agent.run_agent(
            "write notes.txt",
            "mock::smoke-test",
            db,
            user_id="user-a",
            run_id="run-p4e1-loop",
            tool_names=CODE_AGENT_TOOLS,
            max_tools_per_turn=0,
            approval_policy="automatic",
        ):
            steps.append(step)
        assert any(s.kind in ("answer", "done") for s in steps), [s.kind for s in steps]
        assert target.read_bytes() == b"AFTER-2\n"
        rows = await _snapshot_rows(db, "run-p4e1-loop")
    assert len(rows) == 1, "one row per (run, path) — first edit wins"
    row = rows[0]
    assert row.path == "notes.txt"
    assert row.existed is True
    assert row.content == b"BEFORE\n"
    assert row.sha256 == hashlib.sha256(b"BEFORE\n").hexdigest()
    assert row.too_large is False
    # A read-only run takes no snapshot at all.
    llm2 = _ScriptedLLM(
        [
            _llm_resp(
                tool_calls=[
                    {"id": "call-1", "name": "read_file", "arguments": {"path": "notes.txt"}}
                ]
            ),
        ]
    )
    monkeypatch.setattr(code_agent, "_llm_with_tools", llm2)
    async with _new_session() as db:
        async for _ in code_agent.run_agent(
            "read notes.txt",
            "mock::smoke-test",
            db,
            user_id="user-a",
            run_id="run-p4e1-readonly",
            tool_names=CODE_AGENT_TOOLS,
            max_tools_per_turn=0,
            approval_policy="automatic",
        ):
            pass
        assert await _snapshot_rows(db, "run-p4e1-readonly") == []


# ---------------------------------------------------------------------------
# (a2) the code-agent runner checkpoints the conversation (D-P4-E1-7)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_code_agent_runner_saves_conversation_checkpoint(tmp_path, monkeypatch):
    """D-P4-E1-7: a plain code-agent run must leave a P3-59 checkpoint
    behind — without it the run-detail conversation restore would
    always be a no-op for exactly these runs."""
    await _setup_db_async(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    (ws / "notes.txt").write_bytes(b"BEFORE\n")
    from backend import code_agent

    llm = _ScriptedLLM(
        [
            _llm_resp(
                tool_calls=[
                    {
                        "id": "call-1",
                        "name": "write_file",
                        "arguments": {"path": "notes.txt", "content": "AFTER\n"},
                    }
                ]
            ),
        ]
    )
    monkeypatch.setattr(code_agent, "_llm_with_tools", llm)
    async with _new_session() as db:
        await _ensure_user(db)
        steps = []
        async for step in code_agent.run_code_agent(
            "write notes.txt",
            "mock::smoke-test",
            db,
            user_id="user-a",
            run_id="run-p4e1-ckpt",
            approval_policy="automatic",
            persist_conversation=True,
        ):
            steps.append(step)
        assert any(s.kind in ("answer", "done") for s in steps)
        saved = await load_conversation_checkpoint(db, run_id="run-p4e1-ckpt", user_id="user-a")
    assert saved, "no checkpoint saved by the code-agent runner"
    assert saved[0]["role"] == "system"
    assert any(m.get("role") == "user" for m in saved)
    # And the snapshot was taken by the same run.
    async with _new_session() as db:
        rows = await _snapshot_rows(db, "run-p4e1-ckpt")
    assert len(rows) == 1 and rows[0].content == b"BEFORE\n"


# ---------------------------------------------------------------------------
# (b) restore: modified / created / deleted, then idempotent re-restore
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_restore_modified_created_deleted(tmp_path, monkeypatch):
    """NON-VACUITY (D-P4-E1-3): files are mutated / created / deleted
    after the snapshot and restore must bring back the exact pre-run
    bytes (cmp-exact) — writing post-run bytes, skipping the delete,
    or skipping the recreate all fail here."""
    await _setup_db_async(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    (ws / "a.txt").write_bytes(b"AAA")
    (ws / "b.txt").write_bytes(b"BBB")
    async with _new_session() as db:
        await _ensure_user(db)
        assert (
            await snapshot_before_edit(
                db, run_id="run-p4e1-restore", user_id="user-a", path="a.txt"
            )
        )["snapshotted"] is True
        assert (
            await snapshot_before_edit(
                db, run_id="run-p4e1-restore", user_id="user-a", path="b.txt"
            )
        )["snapshotted"] is True
        assert (
            await snapshot_before_edit(
                db, run_id="run-p4e1-restore", user_id="user-a", path="c.txt"
            )
        )["snapshotted"] is True  # did not exist
        # The run's edits: modify a, delete b, create c.
        (ws / "a.txt").write_bytes(b"AAA-CHANGED")
        (ws / "b.txt").unlink()
        (ws / "c.txt").write_bytes(b"CCC")
        result = await restore_run_files(db, run_id="run-p4e1-restore", user_id="user-a")
    assert (ws / "a.txt").read_bytes() == b"AAA"
    assert (ws / "b.txt").read_bytes() == b"BBB"
    assert not (ws / "c.txt").exists()
    by_path = {e["path"]: e["action"] for e in result["restored"]}
    assert by_path == {"a.txt": "restored", "b.txt": "recreated", "c.txt": "deleted"}, result
    assert result["skipped"] == []
    # Idempotent: a second restore changes nothing and says so.
    async with _new_session() as db:
        again = await restore_run_files(db, run_id="run-p4e1-restore", user_id="user-a")
    by_path = {e["path"]: e["action"] for e in again["restored"]}
    assert by_path == {
        "a.txt": "already_at_snapshot",
        "b.txt": "already_at_snapshot",
        "c.txt": "already_gone",
    }, again


# ---------------------------------------------------------------------------
# (c) restore scopes: conversation-only leaves files alone
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_restore_scopes_conversation_leaves_files_alone(tmp_path, monkeypatch):
    """NON-VACUITY (D-P4-E1-4): a real P3-59 checkpoint is saved and a
    conversation-only restore must delete it while the file bytes
    stay untouched — a conversation restore that also touched files
    fails here."""
    await _setup_db_async(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    target = ws / "notes.txt"
    target.write_bytes(b"BEFORE\n")
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "do it"},
        {"role": "assistant", "content": "done"},
    ]
    async with _new_session() as db:
        await _ensure_user(db)
        await snapshot_before_edit(db, run_id="run-p4e1-scope", user_id="user-a", path="notes.txt")
        assert await save_conversation_checkpoint(
            db, run_id="run-p4e1-scope", user_id="user-a", messages=messages
        )
        target.write_bytes(b"AFTER\n")
        # Conversation-only: file untouched, checkpoint gone.
        out = await restore_run(db, run_id="run-p4e1-scope", user_id="user-a", scope="conversation")
        assert target.read_bytes() == b"AFTER\n"
        assert out["conversation_restored"] is True
        assert out["files"]["restored"] == []
        assert (
            await load_conversation_checkpoint(db, run_id="run-p4e1-scope", user_id="user-a")
            is None
        )
        # Code-only: file restored, checkpoint (re-saved) kept.
        assert await save_conversation_checkpoint(
            db, run_id="run-p4e1-scope", user_id="user-a", messages=messages
        )
        out = await restore_run(db, run_id="run-p4e1-scope", user_id="user-a", scope="code")
        assert target.read_bytes() == b"BEFORE\n"
        assert out["files_restored"] == 1
        assert out["conversation_restored"] is False
        assert (
            await load_conversation_checkpoint(db, run_id="run-p4e1-scope", user_id="user-a")
            == messages
        )
        # Both: file restored + checkpoint deleted.
        target.write_bytes(b"AFTER-2\n")
        out = await restore_run(db, run_id="run-p4e1-scope", user_id="user-a", scope="both")
        assert target.read_bytes() == b"BEFORE\n"
        assert out["conversation_restored"] is True
        assert (
            await load_conversation_checkpoint(db, run_id="run-p4e1-scope", user_id="user-a")
            is None
        )
    with pytest.raises(ValueError, match="Unknown restore scope"):
        async with _new_session() as db:
            await restore_run(db, run_id="run-p4e1-scope", user_id="user-a", scope="bogus")


# ---------------------------------------------------------------------------
# (d) first-edit-wins, too-large, outside-workspace refusal
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_snapshot_first_edit_wins_and_too_large(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    target = ws / "a.txt"
    target.write_bytes(b"v1")
    big = ws / "big.bin"
    big.write_bytes(b"x" * (MAX_FILE_BYTES + 1))
    async with _new_session() as db:
        await _ensure_user(db)
        await snapshot_before_edit(db, run_id="run-p4e1-caps", user_id="user-a", path="a.txt")
        target.write_bytes(b"v2")
        again = await snapshot_before_edit(
            db, run_id="run-p4e1-caps", user_id="user-a", path="a.txt"
        )
        assert again["reason"].startswith("already snapshotted")
        rows = await _snapshot_rows(db, "run-p4e1-caps")
        assert [r.content for r in rows if r.path == "a.txt"] == [b"v1"]
        big_row = await snapshot_before_edit(
            db, run_id="run-p4e1-caps", user_id="user-a", path="big.bin"
        )
        assert big_row["snapshotted"] is True
        assert big_row["too_large"] is True
        rows = await _snapshot_rows(db, "run-p4e1-caps")
        big_saved = [r for r in rows if r.path == "big.bin"][0]
        assert big_saved.content is None
        assert big_saved.sha256 == hashlib.sha256(b"x" * (MAX_FILE_BYTES + 1)).hexdigest()
        # Restore skips the too-large file honestly; the small file
        # still comes back.
        big.write_bytes(b"y" * (MAX_FILE_BYTES + 1))
        result = await restore_run_files(db, run_id="run-p4e1-caps", user_id="user-a")
        assert target.read_bytes() == b"v1"
        assert big.read_bytes() == b"y" * (MAX_FILE_BYTES + 1)
        assert {e["path"]: e["action"] for e in result["skipped"]} == {
            "big.bin": "skipped_too_large"
        }


@pytest.mark.asyncio
async def test_restore_refuses_outside_workspace(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"KEEP-ME")
    async with _new_session() as db:
        await _ensure_user(db)
        # A snapshot row pointing outside (hand-built: the hook can
        # never create one — the tools refuse outside paths first).
        db.add(
            RunFileSnapshot(
                run_id="run-p4e1-evil",
                user_id="user-a",
                path="../outside.txt",
                sha256="x",
                existed=True,
                size_bytes=7,
                content=b"PWNED",
                too_large=False,
            )
        )
        await db.commit()
        result = await restore_run_files(db, run_id="run-p4e1-evil", user_id="user-a")
    assert outside.read_bytes() == b"KEEP-ME"
    assert result["restored"] == []
    assert result["skipped"][0]["action"] == "refused_outside_workspace"
    # The hook itself refuses an outside path too.
    async with _new_session() as db:
        out = await snapshot_before_edit(
            db, run_id="run-p4e1-evil", user_id="user-a", path="../outside.txt"
        )
        assert out["snapshotted"] is False
        assert out["reason"] == "path outside workspace"


# ---------------------------------------------------------------------------
# (e) non-git workspace works; git repo records HEAD (D-P4-E1-5)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_non_git_workspace_and_git_head(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    (ws / "plain.txt").write_bytes(b"plain")
    async with _new_session() as db:
        await _ensure_user(db)
        out = await snapshot_before_edit(
            db, run_id="run-p4e1-nogit", user_id="user-a", path="plain.txt"
        )
        assert out["snapshotted"] is True
        rows = await _snapshot_rows(db, "run-p4e1-nogit")
        assert rows[0].git_head is None  # no .git anywhere above
        (ws / "plain.txt").write_bytes(b"changed")
        result = await restore_run_files(db, run_id="run-p4e1-nogit", user_id="user-a")
        assert (ws / "plain.txt").read_bytes() == b"plain"
        assert result["restored"][0]["action"] == "restored"
    if shutil.which("git") is None:
        pytest.skip("git not available")
    subprocess.run(["git", "init", "-q", str(ws)], check=True)
    subprocess.run(["git", "-C", str(ws), "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", str(ws), "config", "user.name", "t"], check=True)
    subprocess.run(["git", "-C", str(ws), "add", "."], check=True)
    subprocess.run(["git", "-C", str(ws), "commit", "-qm", "init"], check=True)
    head = subprocess.run(
        ["git", "-C", str(ws), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    async with _new_session() as db:
        await snapshot_before_edit(db, run_id="run-p4e1-git", user_id="user-a", path="plain.txt")
        rows = await _snapshot_rows(db, "run-p4e1-git")
        assert rows[0].git_head == head


# ---------------------------------------------------------------------------
# (f) endpoint: restore + GET enrichment + guards
# ---------------------------------------------------------------------------


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p4e1-api-test.db"
    )
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "p4e1_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_restore_endpoint(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    (ws / "notes.txt").write_bytes(b"BEFORE\n")

    async def _seed():
        async with _new_session() as db:
            from backend.models import User
            from sqlalchemy import select

            user_id = (
                (await db.execute(select(User).where(User.username == "p4e1_user")))
                .scalars()
                .first()
                .id
            )
            await snapshot_before_edit(db, run_id="run-p4e1-api", user_id=user_id, path="notes.txt")
            await save_conversation_checkpoint(
                db,
                run_id="run-p4e1-api",
                user_id=user_id,
                messages=[{"role": "user", "content": "hi"}],
            )
            return user_id

    asyncio.run(_seed())
    # The run row itself (recorded finished, as the stream would).
    r = client.post(
        "/api/runs",
        json={"kind": "code-agent", "title": "P4-E1 task", "status": "done"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]

    # Re-point the seeded snapshot/checkpoint at the real run id.
    async def _repoint():
        from sqlalchemy import select

        async with _new_session() as db:
            rows = (
                (
                    await db.execute(
                        select(RunFileSnapshot).where(RunFileSnapshot.run_id == "run-p4e1-api")
                    )
                )
                .scalars()
                .all()
            )
            for row in rows:
                row.run_id = run_id
            from backend.durable_conversations import DurableConversation

            convo = await db.get(DurableConversation, "run-p4e1-api")
            if convo is not None:
                convo.run_id = run_id
            await db.commit()

    asyncio.run(_repoint())
    (ws / "notes.txt").write_bytes(b"AFTER\n")

    got = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert got["file_snapshot"]["count"] == 1
    assert got["file_snapshot"]["files"][0]["path"] == "notes.txt"
    assert got["has_conversation_checkpoint"] is True

    # Guards: unknown scope, unknown run.
    assert (
        client.post(
            f"/api/runs/{run_id}/restore", json={"scope": "bogus"}, headers=headers
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/runs/run-nope/restore", json={"scope": "code"}, headers=headers
        ).status_code
        == 404
    )

    # Conversation-only: file untouched, checkpoint gone.
    r = client.post(f"/api/runs/{run_id}/restore", json={"scope": "conversation"}, headers=headers)
    assert r.status_code == 200, r.text
    assert (ws / "notes.txt").read_bytes() == b"AFTER\n"
    assert r.json()["conversation_restored"] is True
    got = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert got["has_conversation_checkpoint"] is False
    assert any(s.get("kind") == "restore" for s in got["steps"])

    # Code-only: file back to pre-run bytes.
    r = client.post(f"/api/runs/{run_id}/restore", json={"scope": "code"}, headers=headers)
    assert r.status_code == 200, r.text
    assert (ws / "notes.txt").read_bytes() == b"BEFORE\n"
    assert r.json()["files_restored"] == 1

    # A running run cannot be restored.
    r = client.post(
        "/api/runs",
        json={"kind": "code-agent", "title": "running task", "status": "running"},
        headers=headers,
    )
    running_id = r.json()["id"]
    assert (
        client.post(
            f"/api/runs/{running_id}/restore", json={"scope": "code"}, headers=headers
        ).status_code
        == 409
    )
