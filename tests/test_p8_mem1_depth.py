"""P8-MEM-1: scoped/quarantined/quote-backed memory + RAG depth."""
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
                        f"sqlite+aiosqlite:///{tmp_path}/p8mem1.db")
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


async def _uid(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return str(await db.scalar(
            select(User.id).where(User.username == username)))


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_scope_predicate_and_legacy_defaults():
    from backend.memory.models import MemoryRecord, memory_in_scope

    legacy = MemoryRecord.from_chroma("a", "fact", {"user_id": "u"})
    assert legacy.scope == "personal" and legacy.status == "active"
    assert memory_in_scope(legacy)
    assert not memory_in_scope(legacy, scope="project", project_id="p1")
    proj = MemoryRecord(id="b", content="x", scope="project",
                        project_id="p1")
    assert memory_in_scope(proj, scope="project", project_id="p1")
    assert not memory_in_scope(proj, scope="project", project_id="p2")
    assert not memory_in_scope(proj)  # never leaks into personal
    pending = MemoryRecord(id="c", content="x", status="pending")
    assert not memory_in_scope(pending)
    assert memory_in_scope(pending, include_pending=True)
    expired = MemoryRecord(id="d", content="x", valid_until="2020-01-01")
    assert not memory_in_scope(expired)
    future = MemoryRecord(id="e", content="x", valid_from="2999-01-01")
    assert not memory_in_scope(future)
    chat_rec = MemoryRecord(id="f", content="x", scope="chat",
                            chat_id="chat1")
    assert memory_in_scope(chat_rec, scope="chat", chat_id="chat1")
    assert not memory_in_scope(chat_rec, scope="chat", chat_id="chat2")
    assert not memory_in_scope(chat_rec)


def test_defense_expansion():
    from backend.memory.defense import scan_text

    assert scan_text("card 4242 4242 4242 4242")["action"] == "redact"
    assert "4242" not in scan_text("card 4242 4242 4242 4242")["redacted_text"]
    assert scan_text("order 1234567890123 shipped")["action"] == "allow"
    assert scan_text("call +91 98765 43210")["action"] == "redact"
    assert scan_text("ssn 123-45-6789")["action"] == "redact"
    assert scan_text("key sk_" "live_abcdefghijklmnopqrst")["action"] == "block"
    assert scan_text("I live in Berlin")["action"] == "allow"


def test_chunk_modes_and_quote():
    from backend.hybrid_retrieval import best_quote
    from backend.rag import chunk_text

    text = "# Alpha\n\nAlpha body one. Alpha body two.\n\n# Beta\n\nBeta body."
    heading = chunk_text(text, chunk_size=10, overlap=2, mode="heading")
    assert any(c.startswith("# Alpha") for c in heading)
    assert any(c.startswith("# Beta") for c in heading)
    sentence = chunk_text("One fact here. Two fact here. Three fact here.",
                          chunk_size=5, overlap=1, mode="sentence")
    assert len(sentence) >= 2
    sep = chunk_text("first part\n---\nsecond part", chunk_size=100,
                     overlap=5, mode="separator", separator=r"\n---\n")
    assert sep == ["first part", "second part"] or len(sep) == 1
    bad = chunk_text("hello world paragraph", mode="separator",
                     separator="([invalid")
    assert bad  # falls back, never raises
    quote = best_quote("zebra stripes", "Cats sleep. The zebra has stripes. Dogs run.")
    assert quote == "The zebra has stripes."
    assert quote in "Cats sleep. The zebra has stripes. Dogs run."


def test_depth_summary_audit_contradiction():
    from backend.memory.depth import (
        contradiction_check,
        memory_audit,
        memory_summary,
        summary_markdown,
    )
    from backend.memory.models import MemoryRecord

    records = [
        MemoryRecord(id="1", content="I live in Berlin", origin="auto",
                     source_quote="I live in Berlin"),
        MemoryRecord(id="2", content="Project uses Postgres",
                     scope="project", project_id="p1", origin="manual"),
        MemoryRecord(id="3", content="pending one", status="pending"),
    ]
    summary = memory_summary(records, {"p1": "Apollo"})
    assert summary["total"] == 3
    assert summary["by_scope"]["project"] == 1
    assert summary["projects"][0]["name"] == "Apollo"
    assert "Apollo" in summary_markdown(summary)
    audit = memory_audit(records)
    assert 0 < audit["score"] <= 1 and audit["pending"] == 1
    assert memory_audit([])["score"] is None
    conflict = contradiction_check("I do not live in Berlin", records)
    assert conflict["verdict"] == "possible-conflict"
    assert contradiction_check("I like tea", records)["verdict"] == \
        "no-clear-conflict"
    numbered = [MemoryRecord(id="9", content="Budget is 500 rupees")]
    out = contradiction_check("Budget is 900 rupees", numbered)
    assert out["conflicts"][0]["reason"] == "number differs"


def test_memory_api_scopes_review_summary_sweep(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "memuser")

    # Manual create: defense block + redaction + scope fields.
    blocked = client.post("/api/memory", headers=headers, json={
        "content": "api_key = 'abcdefghijklmnopqrstuvwx'"})
    assert blocked.status_code == 422, blocked.text
    created = client.post("/api/memory", headers=headers, json={
        "content": "My dog is named Biscuit"})
    assert created.status_code == 201, created.text
    assert created.json()["scope"] == "personal"
    assert created.json()["source_quote"] == "My dog is named Biscuit"

    # Project scope needs an owned project.
    bad = client.post("/api/memory", headers=headers, json={
        "content": "secret project fact", "scope": "project",
        "project_id": "nope"})
    assert bad.status_code == 404
    proj = client.post("/api/projects", headers=headers,
                       json={"name": "Apollo"})
    assert proj.status_code in (200, 201), proj.text
    project_id = proj.json()["id"]
    pmem = client.post("/api/memory", headers=headers, json={
        "content": "Apollo deploys on Fridays", "scope": "project",
        "project_id": project_id})
    assert pmem.status_code == 201, pmem.text

    personal = client.get("/api/memory?scope=personal", headers=headers).json()
    assert all(m["scope"] == "personal" for m in personal)
    projects = client.get("/api/memory?scope=project", headers=headers).json()
    assert [m["content"] for m in projects] == ["Apollo deploys on Fridays"]

    # Summary / audit / check.
    summary = client.get("/api/memory/summary", headers=headers).json()
    assert summary["total"] >= 2
    assert summary["projects"][0]["name"] == "Apollo"
    audit = client.get("/api/memory/audit", headers=headers).json()
    assert audit["score"] is not None
    check = client.post("/api/memory/check", headers=headers,
                        json={"content": "My dog is not named Biscuit"})
    assert check.json()["verdict"] == "possible-conflict"

    # Sweep dry-run over a seeded chat message, then real + idempotent.
    chat = client.post("/api/chats", headers=headers, json={})
    chat_id = chat.json()["id"] if chat.status_code in (200, 201) else None
    if chat_id:
        from backend.database import AsyncSessionLocal
        from backend.models import Message

        async def seed():
            async with AsyncSessionLocal() as db:
                db.add(Message(chat_id=chat_id, role="user",
                               content="Remember that I prefer concise answers always."))
                await db.commit()

        asyncio.run(seed())
        dry = client.post("/api/memory/sweep", headers=headers,
                          json={"dry_run": True}).json()
        assert dry["candidates"] >= 1, dry
        done = client.post("/api/memory/sweep", headers=headers,
                           json={"dry_run": False}).json()
        assert done["saved"] >= 1
        again = client.post("/api/memory/sweep", headers=headers,
                            json={"dry_run": True}).json()
        assert again["candidates"] == 0, again


def test_pending_quarantine_recall_and_review(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "quaruser")

    from backend.memory import recall, save_memory

    async def seed_and_recall():
        uid = await _uid("quaruser")
        await save_memory("The vault code word is marmalade",
                          user_id=uid, status="pending", origin="auto",
                          source_quote="The vault code word is marmalade")
        before = await recall("vault code word", user_id=uid, touch=False)
        return uid, before

    uid, before = asyncio.run(seed_and_recall())
    assert before == []  # quarantined: not recalled
    pending = client.get("/api/memory?status=pending",
                         headers=headers).json()
    assert len(pending) == 1
    reviewed = client.post(f"/api/memory/{pending[0]['id']}/review",
                           headers=headers, json={"decision": "approve"})
    assert reviewed.json()["status"] == "active"

    async def recall_after():
        return await recall("vault code word", user_id=uid, touch=False)

    after = asyncio.run(recall_after())
    assert after and "marmalade" in after[0].content


def test_rag_query_modes_exclude_reindex_status(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "raguser")

    from backend.database import AsyncSessionLocal
    from backend.models import UploadedFile
    from backend.rag import index_document

    uid = asyncio.run(_uid("raguser"))

    async def seed():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(
                id="filemem1", owner_id=uid, filename="notes.txt",
                stored_path="", extension="txt", size_bytes=10,
                extracted_text="The zebra sanctuary opens at dawn. "
                               "Visitors feed zebras carrots."))
            db.add(UploadedFile(
                id="filemem2", owner_id=uid, filename="other.txt",
                stored_path="", extension="txt", size_bytes=10,
                extracted_text="Quantum widgets hum quietly."))
            await db.commit()

    asyncio.run(seed())
    assert index_document("filemem1",
                          "The zebra sanctuary opens at dawn. "
                          "Visitors feed zebras carrots.", "notes.txt") >= 1
    assert index_document("filemem2", "Quantum widgets hum quietly.",
                          "other.txt") >= 1

    kw = client.get("/api/knowledge/retrieve?q=zebra&mode=keyword",
                    headers=headers).json()
    assert kw["method"] == "keyword"
    assert kw["results"] and "zebra" in kw["results"][0]["text"].lower()
    citation = kw["results"][0]["citation"]
    assert citation["quote"] in kw["results"][0]["text"]
    assert citation["char_start"] >= 0

    excluded = client.get(
        "/api/knowledge/retrieve?q=zebra&mode=keyword"
        "&exclude_file_ids=filemem1", headers=headers).json()
    assert all(r["file_id"] != "filemem1" for r in excluded["results"])

    vec = client.get("/api/knowledge/retrieve?q=zebra sanctuary&mode=vector",
                     headers=headers).json()
    assert vec["method"] == "vector"

    status = client.get("/api/knowledge/kb-status", headers=headers).json()
    assert status["files"] == 2 and status["indexed_files"] == 2

    reindexed = client.post("/api/knowledge/reindex?mode=sentence",
                            headers=headers).json()
    assert reindexed["indexed"] == 2 and reindexed["failed"] == 0
