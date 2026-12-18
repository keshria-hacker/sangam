"""FIX17 hunt — backend reliability/security (base 4538e10e, FIX16 final).

Defects fixed here:
1. Free-form (AnyIn/dict) handlers crashed as bare 500s on wrong
   field shapes — review/* (dict-as-list became its keys, int(
   "bogus"), "x".get), devqa crawl chunk/coverage (route int()
   defeated the core shape guards and truncated floats), code-
   agent depth batch/machines (task string split into one-letter
   tasks, port 22.9 truncated, int("bogus") 500), skills
   auto-suggest/chain (join/{**"x"} TypeErrors) — and unknown
   skill execute answered 500 instead of 404.
2. Life money amount NaN slipped past the range check (NaN
   comparisons are False) and SQLite stored it as NULL: a money
   entry with no amount, silently. Corrupt non-finite amounts
   also poisoned the summary totals.
3. An unusable model id (bogus format) answered as a 502/503
   provider failure on learn/crew-decompose/ghost-text instead
   of a plain 422 "pick a model".
4. Legacy/corrupt generated-media and upload rows with a Hindi
   or quote/CRLF filename (or corrupt mime) could not be served:
   raw header interpolation raised UnicodeEncodeError (misleading
   422) or corrupted the Content-Disposition header.
5. Habit tick toggle was read-check-write: concurrent taps could
   both insert and the loser died on the unique constraint (500).

No frontend change. Synthetic data only; no network.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    tmp = tmp_path_factory.mktemp("fix17")
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp}/fix17.db"
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="module")
def auth(client):
    creds = {"username": "fix17_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code in (200, 201) else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _user_id():
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def _get():
        async with AsyncSessionLocal() as db:
            return (await db.execute(
                select(User.id).where(
                    User.username == "fix17_user"))).scalar_one()

    return asyncio.run(_get())


# 1 ---------------------------------------------------------------- review
def test_review_wrong_shapes_refused_plainly(client, auth):
    cases = [
        ("/api/review/rag-diagnosis",
         {"query": "q", "chunks": {"a": 1}, "answer": "a"}),
        ("/api/review/rag-diagnosis",
         {"query": {"bad": 1}, "chunks": [], "answer": "a"}),
        ("/api/review/rag-diagnosis",
         {"query": "q", "chunks": [{"text": "x", "score": "bogus"}]}),
        ("/api/review/citations/validate",
         {"citations": 123, "chunks": []}),
        ("/api/review/panel/regroup", {"reviews": [], "seed": "bogus"}),
        ("/api/review/panel/regroup",
         {"reviews": [{"text": "t"}], "rebuttals": "x"}),
        ("/api/review/release-brief", {"releases": {"a": 1}}),
        ("/api/review/audit-chain", {"chain": [], "append": "x"}),
        ("/api/review/audit-chain", {"chain": [{"seq": 0}], "append": {
            "actor": "a", "action": "b"}}),
        ("/api/review/skill-proposal",
         {"current": "x", "proposed": "y", "criteria": "z"}),
        ("/api/review/dependency-check",
         {"manifest": "requests==2.0", "upgrade": "x"}),
        ("/api/review/dependency-check", {"manifest": {"bad": 1}}),
        ("/api/review/stalled-projects",
         {"projects": [], "stall_days": "bogus"}),
        ("/api/review/stalled-projects", {"projects": [
            {"name": "p", "last_activity_days_ago": "bogus"}]}),
        ("/api/review/stalled-projects", {"projects": [
            {"name": "p", "recent_subjects": "auth"}]}),
        ("/api/review/scope-creep", {"diff": ["x"], "intent": "y"}),
        ("/api/writing/first-reader", {"text": 123}),
        ("/api/review/dashboard",
         {"title": "t", "panels": {"kind": "kpi"}}),
    ]
    for path, body in cases:
        resp = client.post(path, headers=auth, json=body)
        assert resp.status_code == 422, (path, body, resp.text)


def test_review_valid_shapes_still_work(client, auth):
    resp = client.post("/api/review/audit-chain", headers=auth, json={
        "chain": [], "append": {"actor": "a", "action": "did"}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["verification"]["valid"] is True
    # a corrupt (non-object) chain entry is refused plainly at
    # the route, and the core verifier reports it invalid
    resp = client.post("/api/review/audit-chain", headers=auth,
                       json={"chain": ["junk"]})
    assert resp.status_code == 422, resp.text
    from backend.review_tools import chain_verify

    assert chain_verify(["junk"])["valid"] is False
    resp = client.post("/api/review/stalled-projects", headers=auth,
                       json={"projects": [{"name": "p",
                                           "last_activity_days_ago": 90,
                                           "commits": "3"}]})
    assert resp.status_code == 200, resp.text
    resp = client.post("/api/review/rag-diagnosis", headers=auth, json={
        "query": "gravity", "answer": "gravity pulls",
        "chunks": [{"text": "gravity pulls things down", "score": 0.9,
                    "filename": "a.md"}]})
    assert resp.status_code == 200, resp.text


def test_devqa_chunk_and_coverage_shapes(client, auth):
    for body in ({"markdown": "# hi\n\ntext", "max_chars": [1]},
                 {"markdown": "# hi\n\ntext", "max_chars": 10.5},
                 {"markdown": "# hi\n\ntext", "max_chars": True},
                 {"markdown": "word " * 50, "max_chars": -5},
                 {"markdown": "word " * 50, "max_chars": 100,
                  "overlap": -1}):
        resp = client.post("/api/devqa/crawl/chunk", headers=auth,
                           json=body)
        assert resp.status_code == 422, (body, resp.text)
    resp = client.post("/api/devqa/crawl/chunk", headers=auth, json={
        "markdown": "# hi\n\nsome text here", "max_chars": 100})
    assert resp.status_code == 200 and resp.json()["chunks"], resp.text
    for body in ({"discovered": [1], "probed": 1},
                 {"discovered": 10.5, "probed": 1},
                 {"discovered": True, "probed": 1}):
        resp = client.post("/api/devqa/security/coverage",
                           headers=auth, json=body)
        assert resp.status_code == 422, (body, resp.text)
    resp = client.post("/api/devqa/security/coverage", headers=auth,
                       json={"discovered": 10, "probed": 4})
    assert resp.status_code == 200 and resp.json()["percent"] == 40.0


def test_depth_batch_and_machines_shapes(client, auth):
    for data in ({"tasks": 123}, {"tasks": "do thing"},
                 {"tasks": ["x", 5]},
                 {"tasks": ["x"], "max_parallel": "bogus"},
                 {"tasks": ["x"], "max_parallel": 2.5},
                 {"tasks": ["x"], "permission_mode": 5}):
        resp = client.post("/api/code-agent/depth/batch/plan",
                           headers=auth, json={"data": data})
        assert resp.status_code == 422, (data, resp.text)
    resp = client.post("/api/code-agent/depth/batch/plan",
                       headers=auth,
                       json={"data": {"tasks": ["do thing"],
                                      "max_parallel": 2}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["tasks"] == ["do thing"]

    base = {"name": "m17", "host": "example.com", "user": "u"}
    for data in ({**base, "port": "bogus"}, {**base, "port": 22.9},
                 {**base, "port": True}, {**base, "host": 123},
                 {**base, "key_path": ["/tmp/k"]}):
        resp = client.post("/api/code-agent/depth/machines",
                           headers=auth, json={"data": data})
        assert resp.status_code == 422, (data, resp.text)
    resp = client.post("/api/code-agent/depth/machines", headers=auth,
                       json={"data": {**base, "port": 2222}})
    assert resp.status_code == 201, resp.text
    assert resp.json()["port"] == 2222
    # classify with unusable args fails closed (ask), never allows
    resp = client.post("/api/code-agent/depth/helpers", headers=auth,
                       json={"data": {"kind": "classify", "mode": "auto",
                                      "tool": "write_file",
                                      "args": [1, 2]}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["decision"] == "ask"


def test_skills_shapes_and_unknown_skill(client, auth):
    resp = client.post("/api/skills/auto-suggest", headers=auth,
                       json={"last_user_message": "hi", "keywords": 123})
    assert resp.status_code == 422, resp.text
    resp = client.post("/api/skills/auto-suggest", headers=auth,
                       json={"last_user_message": {"bad": 1}})
    assert resp.status_code == 422, resp.text
    resp = client.post("/api/skills/auto-suggest", headers=auth,
                       json={"last_user_message": "write a poem",
                             "keywords": ["poem"]})
    assert resp.status_code == 200, resp.text

    resp = client.post("/api/skills/execute", headers=auth,
                       json={"skill_id": "nope-fix17", "params": {}})
    assert resp.status_code == 404, resp.text

    resp = client.post("/api/skills/chain", headers=auth, json={
        "chain": [{"skill": 123, "params": "x"},
                  {"skill": "nope-fix17", "params": [1]}]})
    assert resp.status_code == 200, resp.text
    results = resp.json()["results"]
    assert len(results) == 2
    assert all(r["error"] for r in results), results


# 2 ---------------------------------------------------------------- life
def test_life_nan_amount_refused_not_stored_null(client, auth):
    for raw in ('{"kind":"expense","title":"nan17","amount":NaN}',
                '{"kind":"expense","title":"inf17","amount":Infinity}',
                '{"kind":"expense","title":"ninf17","amount":-Infinity}'):
        resp = client.post(
            "/api/life/entries",
            headers={**auth, "Content-Type": "application/json"},
            content=raw.encode())
        assert resp.status_code == 422, (raw, resp.text)
    entries = client.get("/api/life/entries", headers=auth).json()
    titles = [e["title"] for e in entries["entries"]]
    assert not any(t in titles for t in ("nan17", "inf17", "ninf17"))

    resp = client.post("/api/life/entries", headers=auth, json={
        "kind": "expense", "title": "real17", "amount": 12.5})
    assert resp.status_code == 201, resp.text
    entry_id = resp.json()["entry"]["id"]
    resp = client.patch(
        f"/api/life/entries/{entry_id}",
        headers={**auth, "Content-Type": "application/json"},
        content=b'{"amount": NaN}')
    assert resp.status_code == 422, resp.text
    entries = client.get("/api/life/entries", headers=auth).json()
    kept = [e for e in entries["entries"] if e["id"] == entry_id]
    assert kept and kept[0]["amount"] == 12.5


def test_life_validate_and_summary_corrupt_amounts():
    from types import SimpleNamespace

    from backend.life_data import summarise, validate_entry

    for bad in (float("nan"), float("inf"), True, "nan"):
        with pytest.raises(ValueError):
            validate_entry("expense", "x", bad, "INR")
    assert validate_entry("expense", "x", "12.5", "inr")[2] == 12.5

    from datetime import UTC, datetime

    now = datetime.now(UTC).replace(tzinfo=None)
    corrupt = SimpleNamespace(
        kind="expense", title="c", note="", category="",
        amount=float("inf"), currency="INR", due_at=None, done=False,
        created_at=now, updated_at=now, id="x1")
    out = summarise([corrupt], now=now)
    assert out["month_money"] == []  # no Infinity total leaks out


# 3 ---------------------------------------------------------------- model id
def test_bogus_model_id_is_plain_422_not_provider_failure(client, auth):
    cases = [
        ("/api/learn/outline", {"topic": "x", "model": "bogus-xyz"}),
        ("/api/learn/pbl", {"topic": "x", "model": "bogus-xyz"}),
        ("/api/learn/slides", {"topic": "x", "model": "::"}),
        ("/api/crew/decompose", {"task": "x", "model": "bogus-xyz"}),
        ("/api/code-agent/ghost-text",
         {"prefix": "def f():", "model": "bogus-xyz"}),
        ("/api/code-agent/next-edit",
         {"path": "a.py", "content": "x = 1", "model": "bogus-xyz"}),
    ]
    for path, body in cases:
        resp = client.post(path, headers=auth, json=body)
        assert resp.status_code == 422, (path, resp.text)
        assert "not available" in resp.json()["detail"], resp.text


def test_resolve_model_format_unit():
    from backend.providers import InvalidModelIdError, _resolve_model

    assert _resolve_model("ollama:llama3") == ("ollama", "ollama/llama3")
    assert _resolve_model("openai::gpt-x") == ("openai", "gpt-x")
    for bad in ("bogus", "", "  ", "::x", "x::", "ollama:", "a b::c",
                None, 123):
        with pytest.raises(InvalidModelIdError):
            _resolve_model(bad)


# 4 ---------------------------------------------------------------- headers
def test_corrupt_generated_media_still_serves(client, auth):
    from backend.database import AsyncSessionLocal
    from backend.models import (
        Chat,
        ChatGeneratedMedia,
        ChatMediaReference,
        Message,
    )

    uid = _user_id()

    async def _seed():
        async with AsyncSessionLocal() as db:
            chat = Chat(title="fix17", model="mock::smoke-test",
                        owner_id=uid)
            db.add(chat)
            await db.flush()
            msg = Message(chat_id=chat.id, role="assistant",
                          content="hi")
            media = ChatGeneratedMedia(
                kind="image", filename='हिंदी "x"\r\n.png',
                mime_type="image/png\r\nX-Evil: 1",
                content=b"\x89PNG-bytes")
            db.add_all([msg, media])
            await db.flush()
            db.add(ChatMediaReference(message_id=msg.id,
                                      media_id=media.id))
            await db.commit()
            return chat.id, msg.id, media.id

    chat_id, msg_id, media_id = asyncio.run(_seed())
    resp = client.get(
        f"/api/chats/{chat_id}/messages/{msg_id}"
        f"/attachments/{media_id}", headers=auth)
    assert resp.status_code == 200, resp.text
    assert resp.content == b"\x89PNG-bytes"
    disposition = resp.headers["content-disposition"]
    assert "\r" not in disposition and "\n" not in disposition
    assert "filename*=" in disposition  # real name kept, encoded
    assert resp.headers["content-type"].startswith(
        "application/octet-stream")


def test_corrupt_upload_filename_still_views(client, auth, tmp_path,
                                             monkeypatch):
    from backend.config import settings
    from backend.database import AsyncSessionLocal
    from backend.models import UploadedFile

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    uid = _user_id()
    file_id = "abcdef012345"
    filename = 'हिंदी "x".png'
    stored = tmp_path / f"{file_id}_{filename}"
    stored.write_bytes(b"\x89PNG-bytes")

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(
                id=file_id, owner_id=uid, filename=filename,
                stored_path=str(stored), extension="png",
                size_bytes=10))
            await db.commit()

    asyncio.run(_seed())
    resp = client.get(f"/api/files/{file_id}/view", headers=auth)
    assert resp.status_code == 200, resp.text
    assert resp.content == b"\x89PNG-bytes"
    disposition = resp.headers["content-disposition"]
    assert disposition.startswith("inline;")
    assert "filename*=" in disposition


# 5 ---------------------------------------------------------------- habit race
def test_habit_toggle_still_works(client, auth):
    resp = client.post("/api/everyday/habits", headers=auth,
                       json={"title": "fix17 habit"})
    assert resp.status_code == 201, resp.text
    hid = resp.json()["habit"]["id"]
    resp = client.post(f"/api/everyday/habits/{hid}/check",
                       headers=auth, json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["habit"]["checked_today"] is True
    resp = client.post(f"/api/everyday/habits/{hid}/check",
                       headers=auth, json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["habit"]["checked_today"] is False
