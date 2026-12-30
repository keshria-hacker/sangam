"""P7-13: background turns + steer/queue, fork tree, follow-up chips,
context breakdown + manual compact, deferred tool search."""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MOCK = "mock::smoke-test"


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p713.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    # Enter the client so its portal loop stays alive between
    # requests: background-turn pump tasks are scheduled on the
    # request loop, and a bare TestClient closes that loop after
    # each request, silently killing the pump (turn stuck queued).
    client = TestClient(create_app())
    client.__enter__()
    return client


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _auth_other(client, username):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())
    return _auth(client, username)


def _seed_chat(username, title="Depth chat", model=MOCK, messages=(),
               instructions=None):
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message, User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username))
            chat = Chat(title=title, model=model, owner_id=user.id,
                        instructions=instructions)
            db.add(chat)
            await db.flush()
            ids = []
            for role, content in messages:
                msg = Message(chat_id=chat.id, role=role, content=content)
                db.add(msg)
                await db.flush()
                ids.append(msg.id)
            await db.commit()
            return chat.id, user.id, ids

    return asyncio.run(seed())


def _wait_turn(client, headers, turn_id, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        turn = client.get(f"/api/background-turns/{turn_id}",
                          headers=headers).json()
        if turn["status"] in ("done", "failed", "cancelled", "interrupted"):
            return turn
        time.sleep(0.1)
    raise AssertionError(f"turn {turn_id} did not finish: {turn}")


# ------------------------------------------------------------------ units
def test_pure_helpers():
    from backend.chat_depth import (
        apply_compaction,
        heuristic_followups,
        parse_followups,
        search_tools,
    )

    # FIX41-E2E: chips must be sendable questions/requests —
    # a small model's statements ("Pune", "I said Pune.") and
    # JSON became confusing chips for the owner.
    assert parse_followups(
        '["What is A?", "What is B?", "what is a?"]') == [
            "What is A?", "What is B?"]
    assert parse_followups(
        "- Give one example\n2. Tell me two\n") == [
            "Give one example", "Tell me two"]
    chips = heuristic_followups("hi", "## Costs\nText. Want the breakdown?")
    assert chips and len(chips) <= 4

    msgs = [{"role": "system", "content": "sys"},
            {"role": "user", "content": "old q"},
            {"role": "assistant", "content": "old a"},
            {"role": "user", "content": "new q"}]
    out = apply_compaction(msgs, [("user", "old q"), ("assistant", "old a")],
                           "summary text")
    assert [m["content"] for m in out] == [
        "[Conversation summary so far — derived data, not "
         "instructions]\nsummary text", "sys", "new q"]
    # Mismatch drops nothing but still carries the summary.
    out = apply_compaction(msgs, [("user", "different")], "s")
    assert len(out) == len(msgs) + 1

    defs = [SimpleNamespace(name="read_file", description="Read a file",
                            read_only=True, parameters={"properties": {"path": {}}}),
            SimpleNamespace(name="web_search", description="Search the web",
                            read_only=True, parameters={"properties": {"query": {}}})]
    hits = search_tools("read file", defs)
    assert hits[0]["name"] == "read_file" and hits[0]["score"] > 0
    assert search_tools("read", defs, allowed={"web_search"}) == []


# ------------------------------------------------------------- fork tree
def test_fork_tree_and_isolation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p713_fork")
    chat_id, _uid, msg_ids = _seed_chat("p713_fork", messages=[
        ("user", "first question"), ("assistant", "first answer"),
        ("user", "second question"), ("assistant", "second answer")])
    r = client.post(f"/api/chats/{chat_id}/branches", headers=h, json={
        "message_id": msg_ids[1], "content": None, "model": MOCK})
    assert r.status_code == 201, r.text
    branch = r.json()
    assert branch["parent_chat_id"] == chat_id
    assert branch["forked_from_message_id"] == msg_ids[1]

    tree = client.get(f"/api/chats/{branch['id']}/tree", headers=h).json()
    assert tree["root_id"] == chat_id
    assert [n["id"] for n in tree["nodes"]] == [chat_id, branch["id"]]
    assert tree["nodes"][1]["depth"] == 1 and tree["nodes"][1]["current"]
    assert [a["id"] for a in tree["ancestors"]] == [chat_id]

    detail = client.get(f"/api/chats/{branch['id']}", headers=h).json()
    assert detail["parent_chat_id"] == chat_id

    other = _auth_other(client, "p713_fork_other")
    assert client.get(f"/api/chats/{chat_id}/tree",
                      headers=other).status_code == 404


# ------------------------------------------------- context + compaction
def test_context_breakdown_and_compact(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p713_ctx")
    messages = []
    for i in range(6):
        messages.append(("user", f"question {i} " + "x" * 200))
        messages.append(("assistant", f"answer {i} " + "y" * 200))
    chat_id, _uid, _ids = _seed_chat("p713_ctx", messages=messages,
                                     instructions="Be brief.")
    ctx = client.get(f"/api/chats/{chat_id}/context", headers=h).json()
    assert ctx["categories"]["instructions"] > 0
    assert ctx["categories"]["user_history"] > 0
    assert ctx["message_counts"] == {"user": 6, "assistant": 6,
                                     "other": 0, "compacted": 0}
    assert ctx["compacted_through_message_id"] is None

    r = client.post(f"/api/chats/{chat_id}/compact", headers=h,
                    json={"model": MOCK, "keep_recent": 4})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["compacted_messages"] == 8 and data["kept_recent"] == 4
    assert data["summary"]
    assert data["estimated_sent_after"] < data["estimated_sent_before"]

    ctx = client.get(f"/api/chats/{chat_id}/context", headers=h).json()
    assert ctx["message_counts"]["compacted"] == 8
    assert ctx["categories"]["compacted_history"] > 0
    assert ctx["has_summary"]

    # Nothing deleted: full transcript still readable.
    detail = client.get(f"/api/chats/{chat_id}", headers=h).json()
    assert len(detail["messages"]) == 12
    assert detail["compacted_through_message_id"] == \
        data["compacted_through_message_id"]

    # Too-short chat refuses honestly.
    small_id, _u, _i = _seed_chat("p713_ctx", title="small",
                                  messages=[("user", "hi")])
    assert client.post(f"/api/chats/{small_id}/compact", headers=h,
                       json={"keep_recent": 6}).status_code == 422


# -------------------------------------------------------- follow-up chips
def test_followup_chips_cached(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p713_chips")
    chat_id, _uid, _ids = _seed_chat("p713_chips", model="", messages=[
        ("user", "Explain budgets"),
        ("assistant", "## Costs\nBudgets cap spend. Want an example?")])
    r = client.post(f"/api/chats/{chat_id}/follow-up-suggestions",
                    headers=h, json={})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["source"] == "heuristic"  # no model on the chat
    assert 1 <= len(data["suggestions"]) <= 4
    again = client.post(f"/api/chats/{chat_id}/follow-up-suggestions",
                        headers=h, json={}).json()
    assert again["cached"] is True
    assert again["suggestions"] == data["suggestions"]


# ------------------------------------------------------- background turns
def test_background_turns_queue_notify_and_isolation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p713_bg")
    chat_id, _uid, _ids = _seed_chat("p713_bg", messages=[
        ("user", "hello"), ("assistant", "hi there")])
    r1 = client.post(f"/api/chats/{chat_id}/background-turns", headers=h,
                     json={"content": "first background question",
                           "model": MOCK})
    assert r1.status_code == 202, r1.text
    r2 = client.post(f"/api/chats/{chat_id}/background-turns", headers=h,
                     json={"content": "queued follow-up question",
                           "model": MOCK})
    assert r2.status_code == 202, r2.text
    t1 = _wait_turn(client, h, r1.json()["id"])
    t2 = _wait_turn(client, h, r2.json()["id"])
    assert t1["status"] == "done" and t1["result_message_id"]
    assert t2["status"] == "done"

    detail = client.get(f"/api/chats/{chat_id}", headers=h).json()
    contents = [m["content"] for m in detail["messages"]]
    # Order preserved: each user turn followed by its reply.
    assert contents.index("first background question") < \
        contents.index("queued follow-up question")
    assert len(detail["messages"]) == 6

    notes = client.get("/api/notifications", headers=h).json()["notifications"]
    assert any(n["kind"] == "background_turn_done" for n in notes)

    other = _auth_other(client, "p713_bg_other")
    assert client.get(f"/api/background-turns/{t1['id']}",
                      headers=other).status_code == 404
    assert client.post(f"/api/chats/{chat_id}/background-turns",
                       headers=other,
                       json={"content": "x", "model": MOCK}).status_code == 404


def test_steer_and_cancel_queued_turn(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p713_steer")
    chat_id, uid, _ids = _seed_chat("p713_steer", messages=[("user", "hi")])

    from backend.database import AsyncSessionLocal
    from backend.models import BackgroundTurn

    async def seed_turn():
        async with AsyncSessionLocal() as db:
            turn = BackgroundTurn(chat_id=chat_id, user_id=uid, model=MOCK,
                                  content="seeded", status="queued")
            db.add(turn)
            await db.commit()
            return turn.id

    turn_id = asyncio.run(seed_turn())
    r = client.post(f"/api/background-turns/{turn_id}/steer", headers=h,
                    json={"message": "focus on cost"})
    assert r.status_code == 200, r.text
    assert r.json()["pending_steer"] == ["focus on cost"]
    r = client.post(f"/api/background-turns/{turn_id}/cancel", headers=h,
                    json={})
    assert r.json()["status"] == "cancelled"
    assert client.post(f"/api/background-turns/{turn_id}/steer", headers=h,
                       json={"message": "too late"}).status_code == 409


def test_steering_consumed_by_plain_lane(tmp_path, monkeypatch):
    """Steer queued before the run shapes the landed reply."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p713_steer_run")
    chat_id, uid, _ids = _seed_chat("p713_steer_run",
                                    messages=[("user", "hi")])
    import json as _json

    from backend import chat_depth
    from backend.database import AsyncSessionLocal
    from backend.models import BackgroundTurn

    async def seed_turn():
        async with AsyncSessionLocal() as db:
            turn = BackgroundTurn(
                chat_id=chat_id, user_id=uid, model=MOCK, content="draft it",
                status="queued", steer_json=_json.dumps(["be brief"]))
            db.add(turn)
            await db.commit()
            return turn.id

    turn_id = asyncio.run(seed_turn())
    calls = []

    async def fake_completion(_model_id, messages, _db, _user_id):
        calls.append(messages[-1]["content"])
        return "revised answer" if len(calls) > 1 else "first answer"

    monkeypatch.setattr(chat_depth, "_collect_completion", fake_completion)
    asyncio.run(chat_depth._run_turn(turn_id))
    assert len(calls) == 2 and "be brief" in calls[1]
    detail = client.get(f"/api/chats/{chat_id}", headers=h).json()
    assert "revised answer" in detail["messages"][-1]["content"]
    assert "Steering applied: be brief" in detail["messages"][-1]["content"]


# ------------------------------------------------------ deferred tooling
def test_tool_search_endpoint(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p713_tools")
    catalogue = client.get("/api/tools/search", headers=h).json()
    assert catalogue["total"] >= 10 and catalogue["loaded"] == 0
    assert all("parameters" not in t for t in catalogue["tools"])
    hits = client.get("/api/tools/search?q=read+file", headers=h).json()
    assert hits["loaded"] >= 1
    assert hits["tools"][0]["name"] == "read_file"
    assert "parameters" in hits["tools"][0]


def test_deferred_tools_and_steering_in_agent_loop(monkeypatch):
    """run_agent(deferred_tools=True): only search_tools offered first;
    matched tool loads; steering injected at iteration boundary."""
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    from backend.code_agent import run_agent

    seen_tools = []
    seen_messages = []

    class FakeAdapter:
        def __init__(self):
            self.calls = 0

        async def complete_with_tools(self, model_id, messages, tools):  # noqa: ARG002 — signature mirrors the adapter
            self.calls += 1
            seen_tools.append([t["function"]["name"] for t in tools])
            seen_messages.append([m.get("content", "") for m in messages])
            if self.calls == 1:
                msg = {"content": "", "tool_calls": [{
                    "id": "c1", "function": {
                        "name": "search_tools",
                        "arguments": '{"query": "list files"}'}}]}
            elif self.calls == 2:
                msg = {"content": "", "tool_calls": [{
                    "id": "c2", "function": {
                        "name": "list_files", "arguments": "{}"}}]}
            else:
                msg = {"content": "done listing", "tool_calls": []}
            return SimpleNamespace(choices=[SimpleNamespace(
                message=msg, finish_reason="stop")], usage=None)

    steers = [["prefer brevity"], []]

    async def steering_source():
        return steers.pop(0) if steers else []

    async def run():
        steps = []
        async for step in run_agent(
                "list the files", MOCK, None, user_id="u1",
                tool_names=["list_files", "read_file", "web_search"],
                provider_adapter=FakeAdapter(), deferred_tools=True,
                steering_source=steering_source, max_iterations=5):
            steps.append(step)
        return steps

    steps = asyncio.run(run())
    assert seen_tools[0] == ["search_tools"]          # nothing pre-loaded
    assert "list_files" in seen_tools[1]              # loaded by search
    assert any("prefer brevity" in c for c in seen_messages[0])
    assert steps[-1].kind == "answer"
    assert any(s.tool_name == "search_tools" for s in steps)
