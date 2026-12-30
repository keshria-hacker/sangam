"""P8-LIFE-1: life data C24 + workflow C25 + publish C21 + i18n C20."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p8life1.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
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


def test_life_pure_summary_and_convert():
    from datetime import datetime, timedelta

    from backend.life_data import LifeEntry, convert_unit, summarise, validate_entry

    now = datetime(2026, 12, 12, 10, 0)
    entries = [
        LifeEntry(user_id="u", kind="reminder", title="old",
                  due_at=now - timedelta(days=1), created_at=now),
        LifeEntry(user_id="u", kind="expense", title="food", amount=100.0,
                  currency="INR", category="food", created_at=now),
        LifeEntry(user_id="u", kind="income", title="pay", amount=500.0,
                  currency="INR", category="work", created_at=now),
        LifeEntry(user_id="u", kind="expense", title="usd", amount=10.0,
                  currency="USD", category="food", created_at=now),
        LifeEntry(user_id="u", kind="shopping", title="milk", created_at=now),
    ]
    out = summarise(entries, now)
    assert len(out["overdue_reminders"]) == 1
    assert len(out["open_shopping"]) == 1
    money = {b["currency"]: b for b in out["month_money"]}
    assert money["INR"]["net"] == 400.0
    assert money["INR"]["by_category"] == {"food": -100.0, "work": 500.0}
    assert money["USD"]["net"] == -10.0  # currencies never summed together
    assert convert_unit(1, "km", "m") == 1000.0
    assert convert_unit(100, "c", "f") == 212.0
    try:
        convert_unit(1, "km", "kg")
        raise AssertionError("should refuse")
    except ValueError:
        pass
    try:
        validate_entry("expense", "x", None, "")
        raise AssertionError("money needs amount")
    except ValueError:
        pass


def test_workflow_note_refs_diff_bundle():
    from backend.workflows import (
        WorkflowError,
        check_template_refs,
        definition_diff,
        execute_definition,
        parse_workflow_bundle,
        validate_definition,
        workflow_bundle,
    )

    definition = {"nodes": [
        {"id": "why", "type": "note", "config": {"text": "because {{input.reason}}"}},
        {"id": "out", "type": "text", "config": {"template": "Why: {{nodes.why}} {{nodes.ghost}}"}},
    ], "edges": [{"from": "why", "to": "out"}]}
    validate_definition(definition)
    warnings = check_template_refs(definition)
    assert any("ghost" in w for w in warnings)
    result = asyncio.run(execute_definition(
        definition, {"reason": "testing"}))
    outputs = result["outputs"] if isinstance(result, dict) else result
    assert "because testing" in str(outputs)
    diff = definition_diff(definition, {"nodes": [
        {"id": "why", "type": "note", "config": {"text": "changed"}},
        {"id": "new", "type": "text", "config": {"template": "x"}},
    ], "edges": []})
    assert diff["added_nodes"] == ["new"] and diff["removed_nodes"] == ["out"]
    assert diff["changed_nodes"][0]["id"] == "why"
    bundle = workflow_bundle("Mine", definition)
    name, parsed = parse_workflow_bundle(bundle)
    assert name == "Mine" and parsed == definition
    bundle["definition"] = {"nodes": [{"id": "a", "type": "text",
                                       "config": {"template": "tampered"}}],
                            "edges": []}
    try:
        parse_workflow_bundle(bundle)
        raise AssertionError("checksum must catch tampering")
    except WorkflowError:
        pass


def test_text_direction():
    from backend.distribution import text_direction

    assert text_direction("یہ ایک اردو صفحہ ہے جو شائع ہوا") == "rtl"
    assert text_direction("A plain English page") == "ltr"
    assert text_direction("") == "ltr"


def test_api_life_workflow_publish(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    a = _auth(client, "lifea")
    # Registration creates only the first account; seed the second.
    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = _secrets.token_hex(16)
            db.add(User(username="lifeb", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    from fastapi.testclient import TestClient
    client_b = TestClient(client.app)
    client_b.__enter__()
    login = client_b.post("/api/auth/login", json={
        "username": "lifeb", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    b = {"Authorization": f"Bearer {data['access_token']}",
         "X-CSRF-Token": data["csrf_token"]}

    # Life CRUD + owner scope + summary + calc/convert + notify dedup
    r = client.post("/api/life/entries", headers=a, json={
        "kind": "reminder", "title": "Call home",
        "due_at": "2020-01-01T09:00:00Z"})
    assert r.status_code == 201, r.text
    entry_id = r.json()["entry"]["id"]
    assert r.json()["entry"]["overdue"] is True
    assert client_b.get("/api/life/entries", headers=b).json()["entries"] == []
    assert client_b.patch(f"/api/life/entries/{entry_id}", headers=b,
                        json={"done": True}).status_code == 404
    client.post("/api/life/entries", headers=a, json={
        "kind": "expense", "title": "Groceries", "amount": 250,
        "category": "food"})
    summary = client.get("/api/life/summary", headers=a).json()
    assert summary["month_money"][0]["expense"] == 250.0
    assert client.post("/api/life/calculate", headers=a,
                       json={"expression": "(1200+300)/5"}).json()["result"] == 300.0
    assert client.post("/api/life/calculate", headers=a,
                       json={"expression": "__import__('os')"}).status_code == 422
    assert client.post("/api/life/convert", headers=a, json={
        "value": 1, "from_unit": "km", "to_unit": "m"}).json()["result"] == 1000.0
    first = client.post("/api/life/reminders/notify-due", headers=a).json()
    second = client.post("/api/life/reminders/notify-due", headers=a).json()
    assert first["notified"] == 1 and second["notified"] == 0
    export = client.get("/api/life/export", headers=a).json()
    assert export["format"] == "sangam-life-data" and len(export["entries"]) == 2

    # Workflow: create, update snapshots version, restore, bundle, bulk
    definition = {"nodes": [
        {"id": "why", "type": "note", "config": {"text": "weekly digest"}},
        {"id": "out", "type": "text", "config": {"template": "hi {{input.name}}"}},
    ], "edges": [{"from": "why", "to": "out"}]}
    preview = client.post("/api/workflows/preview", headers=a,
                          json={"definition": definition}).json()
    assert preview["warnings"] == []
    wf = client.post("/api/workflows", headers=a, json={
        "name": "Digest", "definition": definition, "enabled": True}).json()
    changed = {"nodes": [
        {"id": "out", "type": "text", "config": {"template": "hello {{input.name}}"}},
    ], "edges": []}
    client.put(f"/api/workflows/{wf['id']}", headers=a,
               json={"name": "Digest", "definition": changed, "enabled": True})
    versions = client.get(f"/api/workflows/{wf['id']}/versions", headers=a).json()
    assert len(versions["versions"]) == 1
    assert versions["versions"][0]["diff_from_current"]["removed_nodes"] == ["why"]
    assert client_b.get(f"/api/workflows/{wf['id']}/versions",
                      headers=b).status_code == 404
    restored = client.post(
        f"/api/workflows/{wf['id']}/versions/{versions['versions'][0]['id']}/restore",
        headers=a, json={}).json()
    assert {n["id"] for n in restored["definition"]["nodes"]} == {"why", "out"}
    # Restore quarantines the workflow born-off; switch it back on
    # explicitly (with effect acknowledgement) before bulk-running.
    _prev = client.get(f"/api/workflows/{wf['id']}/effect-preview", headers=a).json()
    _cur = client.get(f"/api/workflows/{wf['id']}", headers=a).json()
    client.put(f"/api/workflows/{wf['id']}", headers=a, json={
        "name": _cur["name"], "definition": _cur["definition"],
        "enabled": True, "effect_ack_hash": _prev["effect_ack_hash"]})
    bundle = client.get(f"/api/workflows/{wf['id']}/bundle", headers=a).json()
    assert "webhook" not in str(bundle).lower()
    imported = client_b.post("/api/workflows/import-bundle", headers=b,
                           json={"bundle": bundle})
    assert imported.status_code == 201, imported.text
    bulk = client.post(f"/api/workflows/{wf['id']}/bulk-run", headers=a,
                       json={"inputs": [{"name": "Ada"}, {"name": "Bo"}]})
    assert bulk.status_code == 202 and bulk.json()["count"] == 2

    # Publish: note -> page with description, diff, revoke-all
    nb = client.post("/api/notebooks", headers=a, json={"name": "NB"}).json()
    note = client.post(f"/api/notebooks/{nb['id']}/notes", headers=a,
                       json={"title": "Page", "content": "یہ اردو متن ہے"}).json()
    page = client.post("/api/distribution/pages", headers=a, json={
        "kind": "note", "source_id": note["id"],
        "description": "My page", "expires_in_hours": 24}).json()
    assert page["page"]["description"] == "My page"
    assert page["page"]["dir"] == "rtl"
    diff = client.get(f"/api/distribution/pages/{page['page']['id']}/diff",
                      headers=a).json()
    assert diff["changed"] is False
    client.put(f"/api/notebooks/{nb['id']}/notes/{note['id']}", headers=a,
               json={"title": "Page", "content": "بدلا ہوا متن"})
    diff = client.get(f"/api/distribution/pages/{page['page']['id']}/diff",
                      headers=a).json()
    assert diff["changed"] is True and "بدلا" in diff["diff"]
    assert client_b.get(f"/api/distribution/pages/{page['page']['id']}/diff",
                      headers=b).status_code == 404
    killed = client.post("/api/distribution/revoke-all", headers=a,
                         json={"pages": True, "embeds": True}).json()
    assert killed["pages_revoked"] == 1
    pages = client.get("/api/distribution/pages", headers=a).json()["pages"]
    assert pages[0]["revoked"] is True
