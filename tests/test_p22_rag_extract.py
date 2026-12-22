"""P22-RAG-EXTRACT: safe, honest, resumable RAG reindex.

Failing-first for the Phase 21 leftover ("existing index keeps old
chunks until reindex") and what probing the old path showed:

* ``index_document`` deleted a file's old chunks BEFORE adding the
  new ones, so any embedding/store failure during reindex left the
  file with no chunks at all (silent search data loss).
* Nothing stamped which chunker produced a chunk, so neither the
  user nor the API could tell which files still carry pre-fix
  chunks; kb-status had no outdated signal and no UI existed at all.
* ``POST /knowledge/reindex`` silently capped at 200 files (no
  order, no progress, no resume/cancel), hardcoded 500/100
  paragraph chunking instead of the user's own chunk settings, and
  left stale chunks searchable for files whose text is now empty.
* Keyword prefilter folded accents away ("cafe" never prefetched a
  chunk whose only occurrence is "café" when another chunk matched
  literally), and knowledge search's SQLite LIKE is ASCII-only, so
  "CAFÉ" could not find "café.txt".
Local fixtures only; no live network.
"""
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


class _FakeCollection:
    """Chroma-shaped in-memory collection with injectable failures."""

    def __init__(self):
        self.rows: dict[str, tuple[str, dict]] = {}
        self.fail_write = False
        self.fail_delete_ids = False

    def _write(self, ids, documents, metadatas):
        if self.fail_write:
            raise RuntimeError("store unavailable")
        for cid, doc, meta in zip(ids, documents, metadatas, strict=True):
            self.rows[cid] = (doc, dict(meta))

    def add(self, ids, documents, metadatas=None, embeddings=None):  # noqa: ARG002
        self._write(ids, documents, metadatas or [{}] * len(ids))

    def upsert(self, ids, documents, metadatas=None, embeddings=None):  # noqa: ARG002
        self._write(ids, documents, metadatas or [{}] * len(ids))

    def delete(self, where=None, ids=None):
        if ids is not None:
            if self.fail_delete_ids:
                raise RuntimeError("delete unavailable")
            for cid in ids:
                self.rows.pop(cid, None)
            return
        fid = (where or {}).get("file_id")
        for cid in [c for c, (_d, m) in self.rows.items()
                    if m.get("file_id") == fid]:
            del self.rows[cid]

    def get(self, where=None, include=None, limit=None, offset=0,  # noqa: ARG002, PLR0917 — Chroma-shaped fake; backend calls by keyword
            ids=None, where_document=None):  # noqa: ARG002 — fake accepts the full Chroma get surface
        rows = [(cid, doc, meta) for cid, (doc, meta) in self.rows.items()
                if (ids is None or cid in ids)
                and (not where or meta.get("file_id") == where.get("file_id"))]
        rows = rows[offset:offset + limit if limit else None]
        return {"ids": [r[0] for r in rows],
                "documents": [r[1] for r in rows],
                "metadatas": [dict(r[2]) for r in rows]}

    def count(self):
        return len(self.rows)


def _fake_rag(monkeypatch):
    import backend.embeddings as embeddings_mod
    import backend.rag as rag_mod

    fake = _FakeCollection()
    monkeypatch.setattr(rag_mod, "_collection", fake)
    monkeypatch.setattr(embeddings_mod, "embed_texts",
                        lambda texts: [[0.1, 0.2] for _ in texts])
    rag_mod._reset_chunk_counts_cache_for_testing()
    return rag_mod, fake


def test_failed_reindex_keeps_old_chunks(monkeypatch):
    rag_mod, fake = _fake_rag(monkeypatch)
    assert rag_mod.index_document(
        "f1", "Alpha zebra facts. " * 40, "a.txt",
        chunk_size=20, overlap=2) > 1
    old = dict(fake.rows)
    fake.fail_write = True
    assert rag_mod.index_document(
        "f1", "Completely new text about yaks.", "a.txt") == -1
    assert fake.rows == old  # old chunks survive a failed reindex


def test_successful_reindex_removes_stale_and_stamps_version(monkeypatch):
    rag_mod, fake = _fake_rag(monkeypatch)
    rag_mod.index_document("f1", "Alpha zebra facts. " * 40, "a.txt",
                           chunk_size=20, overlap=2)
    assert len(fake.rows) > 1
    assert rag_mod.index_document("f1", "Short yak note.", "a.txt") == 1
    assert list(fake.rows) == ["f1_0"]  # no stale higher chunks
    meta = fake.rows["f1_0"][1]
    assert meta["chunker_version"] == rag_mod.CHUNKER_VERSION


def test_stale_cleanup_failure_reported_and_retryable(monkeypatch):
    rag_mod, fake = _fake_rag(monkeypatch)
    rag_mod.index_document("f1", "Alpha zebra facts. " * 40, "a.txt",
                           chunk_size=20, overlap=2)
    fake.fail_delete_ids = True
    # New chunks land, stale cleanup fails: reported, not hidden.
    assert rag_mod.index_document("f1", "Short yak note.", "a.txt") == -1
    assert fake.rows["f1_0"][0] == "Short yak note."
    fake.fail_delete_ids = False
    assert rag_mod.index_document("f1", "Short yak note.", "a.txt") == 1
    assert list(fake.rows) == ["f1_0"]


def test_chunk_summary_marks_unversioned_files_outdated(monkeypatch):
    rag_mod, fake = _fake_rag(monkeypatch)
    rag_mod.index_document("new1", "Fresh yak note.", "n.txt")
    fake.rows["old1_0"] = ("Old zebra chunk.",
                           {"file_id": "old1", "filename": "o.txt"})
    rag_mod._reset_chunk_counts_cache_for_testing()
    summary = rag_mod.chunk_index_summary()
    assert summary is not None
    assert summary["counts"] == {"new1": 1, "old1": 1}
    assert summary["outdated"] == {"old1"}
    assert rag_mod.list_chunk_file_ids() == {"new1": 1, "old1": 1}


def test_keyword_prefilter_covers_accented_occurrences():
    from backend.hybrid_retrieval import keyword_where_document

    def contains(clause):
        if clause is None:
            return set()
        if "$or" in clause:
            # P27: marked-form terms also carry a $regex clause.
            return {c["$contains"] for c in clause["$or"]
                    if "$contains" in c}
        return {clause["$contains"]}

    # Query without accents must prefetch a chunk that only has café.
    assert "café" in contains(keyword_where_document("cafe"))
    # Query with accents must prefetch the exact accented form.
    assert "résumé" in contains(keyword_where_document("résumé"))
    # Clause stays bounded for a long query.
    long_clause = keyword_where_document(
        " ".join(f"term{i} cafe resume naive facade" for i in range(20)))
    assert len(contains(long_clause)) <= 320


# --------------------------------------------------------------- API leg

def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p22rag.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    rag_mod._reset_chunk_counts_cache_for_testing()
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


async def _uid(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return str(await db.scalar(
            select(User.id).where(User.username == username)))


def test_reindex_progress_resume_settings_and_status(tmp_path, monkeypatch):
    import json

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "rag22")
    uid = asyncio.run(_uid("rag22"))

    from backend.database import AsyncSessionLocal
    from backend.models import UploadedFile, UserPreference
    from backend.rag import _get_collection, index_document

    async def seed():
        async with AsyncSessionLocal() as db:
            for fid, name, text in [
                    ("aa22", "café.txt",
                     "The café serves zebra cake at dawn."),
                    ("bb22", "notes.txt",
                     ("One sentence here. Two sentence here. "
                      "Three sentence here. Four sentence here. "
                      "Five sentence here. Six sentence here. ") * 4),
                    ("cc22", "empty.txt", "")]:
                db.add(UploadedFile(
                    id=fid, owner_id=uid, filename=name, stored_path="",
                    extension="txt", size_bytes=10, extracted_text=text))
            db.add(UserPreference(user_id=uid, settings_json=json.dumps(
                {"chunkSize": 200, "chunkOverlap": 0,
                 "chunkMode": "sentence"})))
            await db.commit()

    asyncio.run(seed())
    # aa22 indexed with current chunker; cc22 has a stale chunk but
    # no text; bb22 never indexed.
    assert index_document("aa22", "The café serves zebra cake at dawn.",
                          "café.txt") >= 1
    _get_collection().add(
        ids=["cc22_0"], documents=["stale ghost chunk"],
        metadatas=[{"file_id": "cc22", "filename": "empty.txt"}])

    status = client.get("/api/knowledge/kb-status", headers=headers).json()
    assert status["files"] == 3
    assert status["outdated_files"] == 1  # cc22's unversioned chunk
    assert [f["file_id"] for f in status["outdated"]] == ["cc22"]
    assert status["chunker_version"] >= 2

    # Non-ASCII knowledge search finds the accented filename.
    found = client.get("/api/knowledge/search?q=CAF%C3%89&types=document",
                       headers=headers).json()
    assert any(r["id"] == "aa22" for r in found["results"]), found

    # Resumable batches: one file at a time, cursor + remaining.
    first = client.post("/api/knowledge/reindex?limit=1",
                        headers=headers).json()
    assert first["total"] == 3 and first["files"] == 1
    assert first["done"] is False and first["remaining"] == 2
    assert first["next_after"] == "aa22"
    second = client.post(
        f"/api/knowledge/reindex?limit=1&after={first['next_after']}",
        headers=headers).json()
    assert second["next_after"] == "bb22" and second["remaining"] == 1
    # bb22 used the user's sentence mode + small chunk size, not the
    # old hardcoded 500/100 paragraph defaults.
    assert second["outcomes"][0]["chunks"] > 1
    third = client.post(
        f"/api/knowledge/reindex?limit=1&after={second['next_after']}",
        headers=headers).json()
    assert third["done"] is True and third["remaining"] == 0
    assert third["outcomes"][0]["status"] == "no-text"
    assert third["outcomes"][0]["cleared"] is True

    status = client.get("/api/knowledge/kb-status", headers=headers).json()
    assert status["outdated_files"] == 0
    assert status["indexed_files"] == 2  # cc22's ghost chunk is gone

    # Only-outdated run after a full refresh is an honest no-op.
    noop = client.post("/api/knowledge/reindex?only_outdated=true",
                       headers=headers).json()
    assert noop["total"] == 0 and noop["done"] is True
    assert noop["indexed"] == 0 and noop["failed"] == 0
