"""P7-11: artifact KV storage, attach-note + AI rewrite, prompt variables."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401 — registers tables
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p711.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _auth_other(client, username):
    """Second account: registration closes after the first, so seed
    directly (test_chat_export precedent) and log in."""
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


def _artifact(client, headers, title="Tracker"):
    resp = client.post("/api/artifacts", headers=headers, json={
        "title": title, "type": "html",
        "content": "<html><body>app</body></html>"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ------------------------------------------------------------------- KV

def test_kv_crud_list_batch_and_caps(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p711_kv")
    art = _artifact(client, h)
    base = f"/api/artifacts/{art}/kv"

    assert client.get(base, headers=h).json()["entries"] == []
    r = client.put(f"{base}/entry?key=streak", headers=h, json={"value": 3})
    assert r.status_code == 200 and r.json()["value"] == 3
    r = client.put(f"{base}/entry?key=prefs/theme", headers=h,
                   json={"value": {"dark": True, "tags": ["a", "b"]}})
    assert r.status_code == 200
    # Overwrite keeps one key.
    client.put(f"{base}/entry?key=streak", headers=h, json={"value": 4})
    got = client.get(f"{base}/entry?key=streak", headers=h).json()
    assert got["value"] == 4
    listing = client.get(base, headers=h).json()
    assert listing["count"] == 2 and listing["total_bytes"] > 0
    assert listing["limits"]["max_keys"] == 256
    prefixed = client.get(f"{base}?prefix=prefs/", headers=h).json()
    assert [e["key"] for e in prefixed["entries"]] == ["prefs/theme"]
    # LIKE wildcards in prefix are literal, not patterns.
    assert client.get(f"{base}?prefix=%25", headers=h).json()["entries"] == []

    # Batch: mixed ops, atomic on failure.
    r = client.post(f"{base}/batch", headers=h, json={"operations": [
        {"op": "set", "key": "a", "value": [1, 2]},
        {"op": "get", "key": "streak"},
        {"op": "get", "key": "missing"},
        {"op": "delete", "key": "prefs/theme"},
    ]})
    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert results[1] == {"op": "get", "key": "streak", "found": True, "value": 4}
    assert results[2]["found"] is False
    assert results[3]["deleted"] is True
    r = client.post(f"{base}/batch", headers=h, json={"operations": [
        {"op": "set", "key": "should-not-stick", "value": 1},
        {"op": "set", "key": "bad key!", "value": 2},
    ]})
    assert r.status_code == 422
    assert client.get(f"{base}/entry?key=should-not-stick",
                      headers=h).status_code == 404

    # Validation: bad key, oversized value, deep nesting.
    assert client.put(f"{base}/entry?key=-bad", headers=h,
                      json={"value": 1}).status_code == 422
    assert client.put(f"{base}/entry?key=big", headers=h,
                      json={"value": "x" * 20000}).status_code == 422
    deep = cur = {}
    for _ in range(12):
        cur["n"] = {}
        cur = cur["n"]
    assert client.put(f"{base}/entry?key=deep", headers=h,
                      json={"value": deep}).status_code == 422

    # Delete is idempotent; clear empties only this artifact.
    assert client.delete(f"{base}/entry?key=streak",
                         headers=h).json()["deleted"] is True
    assert client.delete(f"{base}/entry?key=streak",
                         headers=h).json()["deleted"] is False
    assert client.delete(base, headers=h).json()["deleted"] == 1  # "a"
    assert client.get(base, headers=h).json()["count"] == 0


def test_kv_owner_isolation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h1 = _auth(client, "p711_owner")
    art = _artifact(client, h1)
    client.put(f"/api/artifacts/{art}/kv/entry?key=secret",
               headers=h1, json={"value": "mine"})
    # Second login replaces the client session/CSRF cookie, so owner
    # setup happens first and owner assertions re-login below.
    h2 = _auth_other(client, "p711_other")
    other_art = _artifact(client, h2, title="Other")
    # Another account: every verb is a plain 404, nothing leaks.
    for method, url, body in [
        ("GET", f"/api/artifacts/{art}/kv", None),
        ("GET", f"/api/artifacts/{art}/kv/entry?key=secret", None),
        ("PUT", f"/api/artifacts/{art}/kv/entry?key=secret", {"value": "hacked"}),
        ("DELETE", f"/api/artifacts/{art}/kv/entry?key=secret", None),
        ("DELETE", f"/api/artifacts/{art}/kv", None),
        ("POST", f"/api/artifacts/{art}/kv/batch",
         {"operations": [{"op": "get", "key": "secret"}]}),
    ]:
        resp = client.request(method, url, headers=h2, json=body)
        assert resp.status_code == 404, (method, url, resp.text)
    h1 = _auth(client, "p711_owner")
    assert client.get(f"/api/artifacts/{art}/kv/entry?key=secret",
                      headers=h1).json()["value"] == "mine"
    # Same key on a different artifact is a different scope.
    assert client.get(f"/api/artifacts/{other_art}/kv/entry?key=secret",
                      headers=h2).status_code == 404
    # Unauthenticated is refused (drop the session cookie first).
    client.cookies.clear()
    assert client.get(f"/api/artifacts/{art}/kv").status_code in (401, 403)


def test_kv_key_count_cap(tmp_path, monkeypatch):
    from backend import artifact_kv
    monkeypatch.setattr(artifact_kv, "MAX_KEYS_PER_ARTIFACT", 2)
    import backend.api_routes.artifact_kv_routes as routes
    monkeypatch.setattr(routes, "MAX_KEYS_PER_ARTIFACT", 2)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p711_cap")
    art = _artifact(client, h)
    base = f"/api/artifacts/{art}/kv"
    for key in ("k1", "k2"):
        assert client.put(f"{base}/entry?key={key}", headers=h,
                          json={"value": 1}).status_code == 200
    r = client.put(f"{base}/entry?key=k3", headers=h, json={"value": 1})
    assert r.status_code == 422 and "limit" in r.json()["detail"]
    # Overwriting an existing key still works at the cap.
    assert client.put(f"{base}/entry?key=k1", headers=h,
                      json={"value": 2}).status_code == 200


# ------------------------------------------------------- prompt variables

def test_prompt_variable_parsing_and_rendering():
    from backend.prompt_variables import parse_variables, render_prompt

    body = "Hi {{name}}, tone {{tone=warm}}, again {{name}}, lit \\{{x}} {{bad name}}"
    assert parse_variables(body) == [
        {"name": "name", "default": None, "required": True},
        {"name": "tone", "default": "warm", "required": False},
    ]
    text, missing = render_prompt(body, {"name": "Ada"})
    assert text == "Hi Ada, tone warm, again Ada, lit {{x}} {{bad name}}"
    assert missing == []
    text, missing = render_prompt(body, {})
    assert missing == ["name"] and "{{name}}" in text
    # Explicit empty value beats the default.
    text, _ = render_prompt("{{a=d}}", {"a": ""})
    assert text == ""
    # Empty default is a default, not required.
    assert parse_variables("{{a=}}")[0]["required"] is False


def test_prompt_use_fills_variables(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p711_prompt")
    created = client.post("/api/prompts", headers=h, json={
        "title": "Greet", "body": "Hello {{name}} in a {{tone=warm}} tone"})
    assert created.status_code == 201, created.text
    prompt = created.json()
    assert [v["name"] for v in prompt["variables"]] == ["name", "tone"]

    # Missing required variable: 422 naming it, no use counted.
    r = client.post(f"/api/prompts/{prompt['id']}/use", headers=h, json={})
    assert r.status_code == 422 and "name" in r.json()["detail"]
    assert client.get(f"/api/prompts/{prompt['id']}",
                      headers=h).json()["use_count"] == 0

    r = client.post(f"/api/prompts/{prompt['id']}/use", headers=h,
                    json={"values": {"name": "Ada"}})
    assert r.status_code == 200
    assert r.json()["body"] == "Hello Ada in a warm tone"
    assert r.json()["use_count"] == 1

    # Stateless render for templates.
    r = client.post("/api/prompts/render", headers=h, json={
        "body": "Review {{code}}", "values": {}})
    assert r.json()["missing"] == ["code"]
    r = client.post("/api/prompts/render", headers=h, json={
        "body": "Review {{code}}", "values": {"code": "x=1"}})
    assert r.json()["body"] == "Review x=1"


# ------------------------------------------------------------ notes

def _note(client, headers, content="the quick brown fox jumps"):
    nb = client.post("/api/notebooks", headers=headers,
                     json={"name": "NB"}).json()
    note = client.post(f"/api/notebooks/{nb['id']}/notes", headers=headers,
                       json={"title": "Fox", "content": content}).json()
    return nb, note


def test_notes_picker_and_rewrite(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p711_notes")
    nb, note = _note(client, h)

    listing = client.get("/api/notes", headers=h).json()["notes"]
    assert [n["id"] for n in listing] == [note["id"]]
    assert listing[0]["notebook_name"] == "NB"
    assert client.get("/api/notes?q=fox", headers=h).json()["notes"]
    assert client.get("/api/notes?q=zzz", headers=h).json()["notes"] == []

    url = f"/api/notebooks/{nb['id']}/notes/{note['id']}/rewrite"
    # No model configured in tests: honest 503, note untouched.
    r = client.post(url, headers=h, json={"style": "clearer"})
    assert r.status_code == 503, r.text
    # Bad style / stale selection are 422 before any model call.
    assert client.post(url, headers=h,
                       json={"style": "nope"}).status_code == 422
    assert client.post(url, headers=h, json={
        "selection": "not in the note"}).status_code == 422
    # Another account sees no notes and cannot rewrite this one.
    h2 = _auth_other(client, "p711_notes_other")
    assert client.get("/api/notes", headers=h2).json()["notes"] == []
    assert client.post(url, headers=h2,
                       json={"style": "clearer"}).status_code == 404
    h = _auth(client, "p711_notes")

    # Apply the exact previewed text (no model needed for apply).
    r = client.post(url, headers=h, json={
        "selection": "quick brown", "apply": True,
        "rewritten": "swift amber"})
    assert r.status_code == 200, r.text
    assert r.json()["applied"] is True
    assert r.json()["note"]["content"] == "the swift amber fox jumps"

    # Preview path with a stubbed model seam.
    import backend.api_routes.notebooks_routes as nb_routes

    async def fake_complete(db, messages, max_tokens=0, user_id=None):
        assert "swift amber" in messages[-1]["content"]
        return "The swift amber fox leaps."

    monkeypatch.setattr(nb_routes.extract_llm, "complete_text", fake_complete)
    r = client.post(url, headers=h, json={"style": "formal"})
    assert r.status_code == 200
    assert r.json()["rewritten"] == "The swift amber fox leaps."
    assert r.json()["applied"] is False
    # Preview wrote nothing.
    got = client.get(f"/api/notebooks/{nb['id']}/notes/{note['id']}",
                     headers=h).json()
    assert got["content"] == "the swift amber fox jumps"


def test_chat_attached_note_validation(tmp_path, monkeypatch):
    """An unavailable/other-account note id refuses the turn (422)
    before any provider call; schema caps at 5."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p711_chat")
    _nb, note = _note(client, h)
    model_id = "ollama::test-model"
    body = {"model": model_id,
            "messages": [{"role": "user", "content": "summarise"}],
            "note_ids": [note["id"]]}
    # Other account attaching the owner's note: generic refusal.
    h2 = _auth_other(client, "p711_chat_other")
    r = client.post("/api/chat/stream", headers=h2, json=body)
    assert r.status_code == 422, r.text
    assert "attached note is unavailable" in r.text
    # Unknown id for the owner: same refusal shape.
    h = _auth(client, "p711_chat")
    r = client.post("/api/chat/stream", headers=h,
                    json={**body, "note_ids": ["nbn-doesnotexist"]})
    assert r.status_code == 422
    # Schema cap: 6 notes never reach the handler.
    r = client.post("/api/chat/stream", headers=h,
                    json={**body, "note_ids": ["x"] * 6})
    assert r.status_code == 422
    # Positive path: stub the provider stream, record what it was
    # given — the note text must be in the provider-bound copy.
    from backend import llm
    from backend.response_events import ResponseEventBuilder
    seen = {}

    async def stream_fixture(**request):
        seen["messages"] = request.get("messages")
        builder = ResponseEventBuilder(
            "ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    r = client.post("/api/chat/stream", headers=h, json=body)
    assert r.status_code == 200, r.text[:500]
    last = seen["messages"][-1]["content"]
    assert "[Attached notes]" in last
    assert "the quick brown fox jumps" in last
