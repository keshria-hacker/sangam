"""P48-UNDO: the persistent undo journal (REQ-C §7/§10).

Real restore beyond per-tool undo: settings/model previous value,
note/document/workflow create-update-delete (soft-delete snapshots,
same id back), automation/workflow on-off, file pre-write snapshots
with a conflict guard — owner-scoped, exactly-once, secrets never
journaled, plain-words errors. Agent tools list_undoable /
undo_action (ask-tier + chat gate) and API list / undo-one /
undo-last.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

DEFN = {"nodes": [
    {"id": "start", "type": "trigger", "config": {"kind": "manual"}},
    {"id": "say", "type": "text",
     "config": {"template": "Hello {{input.name}}"}},
], "edges": [{"from": "start", "to": "say"}]}


def _api_client(tmp_path, monkeypatch, db_name="p48undo.db"):
    from backend.config import settings
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    # The fixture crosses asyncio.run, TestClient and the tool loop.
    # Keep the file database but close connections on each check-in.
    monkeypatch.setenv("SANGAM_DB_POOL", "0")
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        async def _seed():
            from backend.auth import _hash_password
            from backend.database import AsyncSessionLocal
            from backend.models import User
            from sqlalchemy import select

            async with AsyncSessionLocal() as db:
                exists = (await db.execute(select(User).where(
                    User.username == username))).scalars().first()
                if exists is None:
                    db.add(User(username=username, password_salt="00",
                                password_hash=_hash_password(
                                    "StrongPass123!", "00")))
                    await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _owner_id(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def _lookup():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            return user.id

    return asyncio.run(_lookup())


def _run_as(owner_id, coro):
    from backend.auth import tool_owner_id

    async def _wrap():
        token = tool_owner_id.set(owner_id)
        try:
            return await coro
        finally:
            tool_owner_id.reset(token)

    return asyncio.run(_wrap())


def _setup(tmp_path, monkeypatch, db_name, username="undo_user"):
    client = _api_client(tmp_path, monkeypatch, db_name)
    headers = _auth(client, username)
    return client, headers, _owner_id(username)


# ---------------------------------------------------------------------------
# Registration + approval rules
# ---------------------------------------------------------------------------

def test_tools_registered_with_approval_rules():
    from backend.capability_manifest import TOOL_SURFACE
    from backend.capability_orchestration import BUILTIN_TOOL_NAMES
    from backend.code_agent import CHAT_AGENT_TOOLS
    from backend.permission_policy import DEFAULT_APPROVAL_TOOLS, PERMISSION_MATRIX
    from backend.providers import CHAT_APPROVAL_TOOLS
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS
    from backend.tools.undo import UNDO_SPECS, undo_descriptor

    names = set(registry.list_all())
    assert {"list_undoable", "undo_action"} <= names
    assert len(names) == 105  # P48 merged: undo x2 + delegate x4 + night x2 + P50-JARVIS x4 + P51-JARVIS x4 + RAA-F computer x11
    assert set(TOOL_SURFACE) == names
    assert TOOL_SURFACE["undo_action"] == "core"
    assert frozenset(names) == BUILTIN_TOOL_NAMES
    assert set(PERMISSION_MATRIX) == names
    assert set(TOOL_RESULT_SCHEMAS) == names
    assert {"list_undoable", "undo_action"} <= set(CHAT_AGENT_TOOLS)
    assert PERMISSION_MATRIX["list_undoable"] == "allow"
    assert registry.get("list_undoable").read_only is True
    assert PERMISSION_MATRIX["undo_action"] == "ask"
    assert "undo_action" in DEFAULT_APPROVAL_TOOLS
    assert "undo_action" in CHAT_APPROVAL_TOOLS
    assert registry.get("undo_action").requires_confirmation is True
    # Mutating set == undo specs, and the journal descriptor is a
    # real one-click POST; without a journal id it degrades honestly.
    mutating = {n for n in names if not registry.get(n).read_only}
    assert mutating == set(UNDO_SPECS)
    assert undo_descriptor(
        "delete_note", {"ok": True, "undo_journal_id": "abc"}) == {
        "kind": "restore", "path": "/undo/abc", "method": "POST",
        "label": "Undo", "reason": "Kept in the undo journal."}
    assert undo_descriptor("delete_note", {"ok": True})["kind"] == "none"
    assert undo_descriptor("undo_action", {"ok": True})["kind"] == "none"


# ---------------------------------------------------------------------------
# Secret scrubbing (unit)
# ---------------------------------------------------------------------------

def test_scrub_never_journals_secrets():
    from backend.undo_journal import file_snapshot_payload, scrub_payload

    payload = scrub_payload({
        "key": "theme", "previous": "light",
        "api_key": ('sk-live-' + 'a' * 16),
        "nested": {"webhook_secret": "whsec_x", "Authorization": "Bearer abc",
                   "name": "Flow"},
        "note": {"body": "my password is in this note text"},
        "bare": ('sk-1234' + 'b' * 16),
    })
    encoded = json.dumps(payload)
    assert "sk-live" not in encoded
    assert "whsec_x" not in encoded
    assert "Bearer abc" not in encoded
    assert "sk-1234" not in encoded
    assert payload["previous"] == "light"
    assert payload["nested"]["name"] == "Flow"
    # The user's own note text is content, kept whole.
    assert "my password" in payload["note"]["body"]
    # Secret-shaped files are never snapshotted.
    assert file_snapshot_payload(
        Path("/ws/.env"), Path("/ws"), existed=True,
        previous_content="KEY=1", after_content="KEY=2") is None
    assert file_snapshot_payload(
        Path("/ws/id_rsa"), Path("/ws"), existed=True,
        previous_content="x", after_content="y") is None
    assert file_snapshot_payload(
        Path("/ws/app.py"), Path("/ws"), existed=True,
        previous_content="x" * 1_000_001,
        after_content="y") is None


# ---------------------------------------------------------------------------
# Settings + notes: journal, restore, exactly-once, owner isolation
# ---------------------------------------------------------------------------

def test_setting_and_note_undo_exactly_once(tmp_path, monkeypatch):
    client, headers, owner = _setup(tmp_path, monkeypatch, "a.db")
    from backend.tools.feature_tools import (
        create_note_handler,
        delete_note_handler,
        update_note_handler,
    )
    from backend.tools.surface_tools import get_setting_handler, set_setting_handler
    from backend.tools.undo_tools import list_undoable_handler, undo_action_handler

    async def flow():
        changed = await set_setting_handler("theme", "dark")
        assert changed["ok"] and changed["undo_journal_id"]
        assert (await get_setting_handler("theme"))["value"] == "dark"
        undone = await undo_action_handler(changed["undo_journal_id"])
        assert undone["ok"], undone
        assert (await get_setting_handler("theme"))["value"] != "dark"
        # Exactly once: second undo refused in plain words.
        again = await undo_action_handler(changed["undo_journal_id"])
        assert "already undone" in again["error"]

        created = await create_note_handler("Shopping", "milk")
        note_id = created["note"]["id"]
        updated = await update_note_handler(note_id, body="milk, eggs")
        assert updated["undo_journal_id"]
        assert (await undo_action_handler())["ok"]  # undo last = edit
        listed = await list_undoable_handler()
        labels = [e["label"] for e in listed["entries"]]
        assert any("Created note" in label for label in labels)
        deleted = await delete_note_handler(note_id)
        assert deleted["undo_journal_id"]
        assert "Undo can bring it back" in deleted["note"]
        restored = await undo_action_handler(deleted["undo_journal_id"])
        assert restored["ok"], restored
        return note_id

    note_id = _run_as(owner, flow())
    # Restored note: same id, previous (pre-delete) body.
    notes = client.get("/api/quick-notes", headers=headers).json()["notes"]
    mine = [n for n in notes if n["id"] == note_id]
    assert mine and mine[0]["body"] == "milk"

    # Owner isolation: another account sees nothing, undoes nothing.
    other_headers = _auth(client, "undo_other")
    other = _owner_id("undo_other")
    assert client.get("/api/undo", headers=other_headers).json()[
        "entries"] == []
    entries = client.get("/api/undo?pending_only=false",
                         headers=headers).json()["entries"]
    assert entries
    resp = client.post(f"/api/undo/{entries[0]['id']}",
                       headers=other_headers)
    assert resp.status_code == 404
    assert _run_as(other, list_undoable_handler())["count"] == 0


# ---------------------------------------------------------------------------
# Documents + workflows: soft-delete restore, secrets excluded
# ---------------------------------------------------------------------------

def test_artifact_and_workflow_soft_delete_restore(tmp_path, monkeypatch):
    _client, _headers, owner = _setup(tmp_path, monkeypatch, "b.db")
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow
    from backend.tools.feature_tools import (
        create_artifact_handler,
        create_workflow_handler,
        delete_artifact_handler,
        delete_workflow_handler,
        get_artifact_handler,
        get_workflow_handler,
        set_workflow_enabled_handler,
        update_artifact_handler,
        update_workflow_handler,
    )
    from backend.tools.undo_tools import undo_action_handler
    from backend.undo_journal_models import UndoJournalEntry
    from sqlalchemy import select

    async def flow():
        doc = await create_artifact_handler("Plan", "version one")
        doc_id = doc["artifact"]["id"]
        edited = await update_artifact_handler(doc_id,
                                               content="version two")
        assert (await undo_action_handler(
            edited["undo_journal_id"]))["ok"]
        got = await get_artifact_handler(doc_id)
        assert got["content"] == "version one"
        deleted = await delete_artifact_handler(doc_id)
        assert "error" in await get_artifact_handler(doc_id)
        assert (await undo_action_handler(
            deleted["undo_journal_id"]))["ok"]
        got = await get_artifact_handler(doc_id)
        assert got["content"] == "version one"  # history back too

        wf = await create_workflow_handler(name="Morning",
                                           definition=DEFN)
        wf_id = wf["workflow"]["id"]
        async with AsyncSessionLocal() as db:
            row = await db.get(Workflow, wf_id)
            secret = row.webhook_secret
            assert secret
        new_defn = json.loads(json.dumps(DEFN))
        new_defn["nodes"][1]["config"]["template"] = "Changed"
        upd = await update_workflow_handler(wf_id, definition=new_defn)
        assert (await undo_action_handler(upd["undo_journal_id"]))["ok"]
        assert (await get_workflow_handler(wf_id))["definition"] == DEFN
        on = await set_workflow_enabled_handler(wf_id, True)
        # Undoing the create while live is refused, entry stays
        # pending; undoing the turn-on then makes it possible.
        refused = await undo_action_handler(wf["undo_journal_id"])
        assert "turned on" in refused["error"]
        assert (await undo_action_handler(on["undo_journal_id"]))["ok"]
        gone = await delete_workflow_handler(wf_id)
        assert "error" in await get_workflow_handler(wf_id)
        assert (await undo_action_handler(
            gone["undo_journal_id"]))["ok"]
        back = await get_workflow_handler(wf_id)
        assert back["ok"] and back["workflow"]["enabled"] is False
        # The webhook secret never entered the journal.
        async with AsyncSessionLocal() as db:
            payloads = (await db.execute(select(
                UndoJournalEntry.payload_json))).scalars().all()
        assert all(secret not in p for p in payloads)
        assert all("webhook" not in p for p in payloads)

    _run_as(owner, flow())


# ---------------------------------------------------------------------------
# File snapshots + conflict guard
# ---------------------------------------------------------------------------

def test_file_write_edit_undo_and_conflict(tmp_path, monkeypatch):
    _client, _headers, owner = _setup(tmp_path, monkeypatch, "c.db")
    from backend.config import settings
    from backend.tools.builtin import edit_file_handler, write_file_handler
    from backend.tools.undo_tools import undo_action_handler

    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)

    async def flow():
        created = await write_file_handler("hello.txt", "first\n")
        assert created["undo_journal_id"], created
        edited = await edit_file_handler("hello.txt", "first", "second")
        assert edited["undo_journal_id"]
        assert (await undo_action_handler(
            edited["undo_journal_id"]))["ok"]
        assert (workspace / "hello.txt").read_text(encoding="utf-8") == "first\n"
        # Conflict: file changed after the journaled write.
        (workspace / "hello.txt").write_text("someone else\n", encoding="utf-8")
        refused = await undo_action_handler(created["undo_journal_id"])
        assert "changed since" in refused["error"]
        assert (workspace / "hello.txt").read_text(encoding="utf-8") == "someone else\n"
        # Secret-shaped file: written, never snapshotted.
        env = await write_file_handler(".env", "KEY=1\n")
        assert env["ok"] and "undo_journal_id" not in env

    _run_as(owner, flow())


# ---------------------------------------------------------------------------
# API: user actions journal too; list / undo-last / exactly-once
# ---------------------------------------------------------------------------

def test_api_undo_list_last_and_user_notes(tmp_path, monkeypatch):
    client, headers, _owner = _setup(tmp_path, monkeypatch, "d.db")
    assert client.get("/api/undo", headers=headers).json()[
        "entries"] == []
    assert client.post("/api/undo/last",
                       headers=headers).status_code == 409

    created = client.post("/api/quick-notes", headers=headers,
                          json={"title": "Mine", "body": "hello"})
    assert created.status_code == 201, created.text
    note_id = created.json()["id"]
    assert created.json()["undo_journal_id"]
    entries = client.get("/api/undo", headers=headers).json()["entries"]
    assert entries[0]["actor"] == "user"
    assert "payload" not in entries[0]

    undone = client.post("/api/undo/last", headers=headers)
    assert undone.status_code == 200, undone.text
    notes = client.get("/api/quick-notes", headers=headers).json()["notes"]
    assert all(n["id"] != note_id for n in notes)
    # Exactly once over HTTP too.
    again = client.post(f"/api/undo/{entries[0]['id']}", headers=headers)
    assert again.status_code == 409
    assert "already undone" in again.json()["detail"]
