"""FIX21 hunt — backend reliability/correctness defects.

Probes: pagination fuzz across every list route (clean, clamped),
corrupt rows (dates/status/JSON degrade, clean), calendar/budget/
life/everyday edges, chat lock/provider-failure draft paths, deletes
with children, telling/undo/night (clean after FIX20). 5 defect
groups fixed:

1. Gateway Idempotency-Key was check-then-act: concurrent twins
   both spent, a streaming retry bypassed the replay lookup and
   spent again, the key was not scoped by endpoint (/v1/responses
   replayed a chat.completion body), and /v1/messages ignored the
   key entirely. Now one in-flight claim per (user, endpoint, key);
   twins wait and replay, streamed runs leave a tombstone.
2. Whitespace-only text saved blank rows: chat-create title,
   artifact title (create + rename), prompt title/body (create +
   update), notebook-note title (create + rename, which also
   rewrote [[links]] to the blank title).
3. Goal/task description (and assignee/work-ref) were unbounded:
   a 2 MB description saved whole and rode every list response.
4. Split-expenses: a string "among" split character-by-character,
   True read as 1.00, a sub-paise amount rounded to zero and
   silently vanished, and a long-named payer was rejected.
5. Prompt use_count was read-modify-write; concurrent uses lost
   increments. One atomic UPDATE now.

Synthetic data only; mock provider; no network.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
os.environ.setdefault(
    "MASTER_KEY",
    __import__("cryptography.fernet", fromlist=["Fernet"])
    .Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MOCK = "mock::smoke-test"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    tmp = tmp_path_factory.mktemp("fix21")
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp}/fix21.db"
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
    creds = {"username": "fix21_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code in (200, 201) else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ---------------------------------------------------------- 1. gateway

def test_gateway_claim_concurrent_twins_spend_once():
    from backend.api_routes import gateway_v1_routes as gw
    from fastapi.responses import JSONResponse

    gw._IDEMPOTENCY.clear()
    gw._IDEMPOTENCY_INFLIGHT.clear()
    calls = 0

    class _Req:
        headers = {"idempotency-key": "twin-1"}

        async def json(self):
            return {"model": "m", "messages": []}

    async def _execute():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return JSONResponse(content={"id": f"run-{calls}"})

    async def _run():
        user = SimpleNamespace(id="u1")
        return await asyncio.gather(*[
            gw._idempotent_execute(_Req(), user, "chat", _execute)
            for _ in range(6)])

    try:
        results = asyncio.run(_run())
        assert calls == 1
        assert {r.body for r in results} == {results[0].body}
        # A failed attempt stores nothing: the retry really runs.
        async def _fail():
            raise gw.GatewayError(502, "provider down",
                                  code="provider_error")

        class _Req2(_Req):
            headers = {"idempotency-key": "twin-2"}

        async def _run2():
            user = SimpleNamespace(id="u1")
            with pytest.raises(gw.GatewayError):
                await gw._idempotent_execute(_Req2(), user, "chat", _fail)
            return await gw._idempotent_execute(
                _Req2(), user, "chat", _execute)

        assert asyncio.run(_run2()).status_code == 200
        assert calls == 2
    finally:
        gw._IDEMPOTENCY.clear()
        gw._IDEMPOTENCY_INFLIGHT.clear()


def test_gateway_key_scoped_by_endpoint_and_stream(client, auth):
    tok = client.post("/api/security/api-tokens", headers=auth,
                      json={"name": "fix21", "scopes": ["chat"]})
    assert tok.status_code == 201, tok.text[:300]
    key = {"Authorization": f"Bearer {tok.json()['token']}"}
    both = {"model": MOCK,
            "messages": [{"role": "user", "content": "both"}],
            "input": "both"}
    r1 = client.post("/v1/chat/completions",
                     headers={**key, "Idempotency-Key": "fix21-a"},
                     json=both)
    assert r1.status_code == 200, r1.text[:300]
    assert r1.json()["object"] == "chat.completion"
    # Same key + same body on another endpoint must run its own
    # shape, never replay the chat.completion body.
    r2 = client.post("/v1/responses",
                     headers={**key, "Idempotency-Key": "fix21-a"},
                     json=both)
    assert r2.status_code == 200, r2.text[:300]
    assert r2.json()["object"] == "response"
    # Streaming retry under a spent key: plain 409, no re-spend.
    body = {"model": MOCK,
            "messages": [{"role": "user", "content": "stream me"}]}
    r3 = client.post("/v1/chat/completions",
                     headers={**key, "Idempotency-Key": "fix21-b"},
                     json={**body, "stream": True})
    assert r3.status_code == 200, r3.text[:300]
    r4 = client.post("/v1/chat/completions",
                     headers={**key, "Idempotency-Key": "fix21-b"},
                     json={**body, "stream": True})
    assert r4.status_code == 409, r4.text[:300]
    assert "new key" in r4.text
    # /v1/messages honours the key too (was ignored: double spend).
    msg = {"model": MOCK, "max_tokens": 64,
           "messages": [{"role": "user", "content": "hi"}]}
    m1 = client.post("/v1/messages",
                     headers={**key, "Idempotency-Key": "fix21-c"},
                     json=msg)
    assert m1.status_code == 200, m1.text[:300]
    m2 = client.post("/v1/messages",
                     headers={**key, "Idempotency-Key": "fix21-c"},
                     json=msg)
    assert m2.status_code == 200, m2.text[:300]
    assert m2.headers.get("x-sangam-idempotent-replay") == "true"
    assert m2.json()["id"] == m1.json()["id"]


# ------------------------------------------------------- 2. blank text

def test_blank_titles_never_save_blank_rows(client, auth):
    chat = client.post("/api/chats", headers=auth,
                       json={"title": "   ", "model": MOCK})
    assert chat.status_code == 200, chat.text[:300]
    assert chat.json()["title"] == "New chat"

    art = client.post("/api/artifacts", headers=auth, json={
        "title": "  ", "type": "html", "content": "<p>x</p>"})
    assert art.status_code == 201, art.text[:300]
    art_id = art.json()["id"]
    listed = client.get("/api/artifacts", headers=auth).json()
    row = next(a for a in listed["artifacts"] if a["id"] == art_id)
    assert row["title"] == "Untitled"
    rename = client.put(f"/api/artifacts/{art_id}", headers=auth,
                        json={"title": "   ", "content": "<p>y</p>"})
    assert rename.status_code == 422, rename.text[:300]
    assert "title" in rename.text.lower()

    prompt = client.post("/api/prompts", headers=auth,
                         json={"title": " ", "body": "hello"})
    assert prompt.status_code == 422, prompt.text[:300]
    prompt = client.post("/api/prompts", headers=auth,
                         json={"title": "P", "body": "  "})
    assert prompt.status_code == 422, prompt.text[:300]
    ok = client.post("/api/prompts", headers=auth,
                     json={"title": "P", "body": "Hello {{name}}"})
    assert ok.status_code == 201, ok.text[:300]
    pid = ok.json()["id"]
    upd = client.put(f"/api/prompts/{pid}", headers=auth,
                     json={"title": " ", "body": "x"})
    assert upd.status_code == 422, upd.text[:300]

    nb = client.post("/api/notebooks", headers=auth, json={"name": "NB"})
    assert nb.status_code == 201, nb.text[:300]
    nb_id = nb.json()["id"]
    note = client.post(f"/api/notebooks/{nb_id}/notes", headers=auth,
                       json={"title": " ", "content": "text"})
    assert note.status_code == 422, note.text[:300]
    note = client.post(f"/api/notebooks/{nb_id}/notes", headers=auth,
                       json={"title": "N1", "content": "text"})
    assert note.status_code == 201, note.text[:300]
    note_id = note.json()["id"]
    upd = client.put(f"/api/notebooks/{nb_id}/notes/{note_id}",
                     headers=auth, json={"title": "   "})
    assert upd.status_code == 422, upd.text[:300]


# --------------------------------------------------- 3. description caps

def test_goal_task_description_bounded(client, auth):
    big = "x" * 10_001
    goal = client.post("/api/goals", headers=auth,
                       json={"title": "G", "description": big})
    assert goal.status_code == 422, goal.text[:300]
    goal = client.post("/api/goals", headers=auth,
                       json={"title": "G", "description": "x" * 10_000})
    assert goal.status_code == 201, goal.text[:300]
    gid = goal.json()["id"]
    task = client.post(f"/api/goals/{gid}/tasks", headers=auth,
                       json={"title": "T", "description": big})
    assert task.status_code == 422, task.text[:300]
    task = client.post(f"/api/goals/{gid}/tasks", headers=auth,
                       json={"title": "T", "assignee_team": "y" * 121})
    assert task.status_code == 422, task.text[:300]


# ------------------------------------------------------------ 4. split

def test_split_expenses_plain_refusals(client, auth):
    def split(expenses, people=("A", "B")):
        return client.post("/api/everyday/split", headers=auth, json={
            "people": list(people), "expenses": expenses})

    r = split([{"payer": "A", "amount": 100, "among": "AB"}])
    assert r.status_code == 422, r.text[:300]
    r = split([{"payer": "A", "amount": True}])
    assert r.status_code == 422, r.text[:300]
    r = split([{"payer": "A", "amount": 0.001}])
    assert r.status_code == 422, r.text[:300]
    long_name = "A" * 70
    r = split([{"payer": long_name, "amount": 100}],
              people=(long_name, "B"))
    assert r.status_code == 200, r.text[:300]
    assert r.json()["total"] == 100.0
    r = split([{"payer": "A", "amount": 100, "among": ["A", "B"]}])
    assert r.status_code == 200, r.text[:300]
    assert r.json()["balances"][0]["balance"] == 50.0


# ------------------------------------------------------- 5. use_count

def test_prompt_use_count_increments(client, auth):
    ok = client.post("/api/prompts", headers=auth,
                     json={"title": "Counted", "body": "plain body"})
    assert ok.status_code == 201, ok.text[:300]
    pid = ok.json()["id"]
    for expected in (1, 2, 3):
        used = client.post(f"/api/prompts/{pid}/use", headers=auth,
                           json={})
        assert used.status_code == 200, used.text[:300]
        assert used.json()["use_count"] == expected
