"""FIX9 hunt — speed + reliability (fix round 9).

Measured before (base 8f867a1d, this VM, shared with parallel
hunts so SQL counts / ticker ticks / bytes are the evidence):
first-load 454,882 B gz source-graph (budget 455,000, ~118 B
headroom) with the opt-in analytics stream-metrics module (and
shared/features.js behind it) statically imported by chat.js even
though app.js already lazy-loads analytics after start;
code-graph domains/export/orphans/diagnosis recomputed +
re-serialised on every request (FIX8's 304 still paid the full
compute, and knowledge.js never sent the ETag); distribution
package export one db.get per id plus two queries per notebook;
agent knowledge context one query per attached source (three per
project/notebook) loading full extracted text for a 2,000-char
cap; folder export zipped up to 500 chats on the event loop;
skill bootstrap ran its subprocess (30 s timeout) on the event
loop and abandoned skill/bootstrap approvals accumulated
forever; design-system list read+parsed every stored file on
the event loop with no size bound; undo retention loaded every
stale row (full payload) one db.get at a time; poster export
resolved each image layer with its own query; memory import
checked project ownership one query per row; json_store read a
store file whole however large a corrupt/planted file grew.
Full record: docs/planning/fix9/FIX9-SPEED.md.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import io
import json
import os
import re
import sys
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix9.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="fix9_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _counter():
    from backend.database import get_engine
    from sqlalchemy import event

    counter = {"n": 0}

    @event.listens_for(get_engine().sync_engine, "before_cursor_execute")
    def _count(*_args):
        counter["n"] += 1

    return counter


async def _user_id():
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return (await db.execute(select(User))).scalars().first().id


async def _ticks_during(coro, interval=0.005):
    """Run coro while a ticker task counts event-loop turns."""
    ticks = {"n": 0}
    stop = asyncio.Event()

    async def ticker():
        while not stop.is_set():
            ticks["n"] += 1
            await asyncio.sleep(interval)

    task = asyncio.create_task(ticker())
    try:
        result = await coro
    finally:
        stop.set()
        await task
    return result, ticks["n"]


# ------------------------------------------------------------------ N+1s

def test_distribution_export_batched(tmp_path, monkeypatch):
    """20 agents + 20 prompts + 20 notebooks + 20 notes: was one
    db.get per id (80) + two queries per notebook (40). Order and
    the per-notebook 200-note cap stay; foreign id still 404s."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import (
            CustomAgent,
            Notebook,
            NotebookNote,
            NotebookSource,
            SavedPrompt,
        )

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            for i in range(20):
                db.add(CustomAgent(id=f"agent{i:07d}", user_id=uid,
                                   name=f"A{i}", system_prompt="s"))
                db.add(SavedPrompt(id=f"prompt{i:06d}", user_id=uid,
                                   title=f"P{i}", body="b"))
                db.add(Notebook(id=f"nb{i:08d}", user_id=uid,
                                name=f"N{i}"))
                db.add(NotebookNote(id=f"note{i:08d}",
                                    notebook_id=f"nb{i:08d}",
                                    user_id=uid, title=f"T{i}",
                                    content="c"))
                db.add(NotebookSource(id=f"src{i:09d}",
                                      notebook_id=f"nb{i:08d}",
                                      user_id=uid, kind="url",
                                      ref="https://example.com"))
            # One notebook over the per-notebook note cap.
            for i in range(205):
                db.add(NotebookNote(id=f"cap{i:09d}",
                                    notebook_id="nb00000000",
                                    user_id=uid, title=f"cap{i}",
                                    content="x"))
            await db.commit()
        return uid

    asyncio.run(seed())
    payload = {
        "agent_ids": [f"agent{i:07d}" for i in range(19, -1, -1)],
        "prompt_ids": [f"prompt{i:06d}" for i in range(20)],
        "notebook_ids": [f"nb{i:08d}" for i in range(20)],
        "note_ids": [f"note{i:08d}" for i in range(20)],
    }
    counter = _counter()
    counter["n"] = 0
    r = client.post("/api/distribution/packages/export",
                    json=payload, headers=headers)
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 80
    # Caller order preserved (agents were requested reversed).
    assert [it["name"] for it in items[:20]] == \
        [f"A{i}" for i in range(19, -1, -1)]
    nb0 = next(it for it in items
               if it["kind"] == "notebook" and it["name"] == "N0")
    assert len(nb0["notes"]) == 200  # per-notebook cap unchanged
    assert nb0["sources"] == [{"kind": "url",
                               "ref": "https://example.com",
                               "context_mode": "full"}]
    # auth + 4 batched id lookups + batched notes/sources.
    assert counter["n"] <= 14, counter["n"]

    r = client.post("/api/distribution/packages/export",
                    json={"agent_ids": ["agent0000000", "missing00000"]},
                    headers=headers)
    assert r.status_code == 404, r.text


def test_agent_knowledge_context_batched(tmp_path, monkeypatch):
    """15 file + 5 project + 5 notebook sources: was 1 + 15 +
    5*3 + 5*3 queries and full extracted text per file."""
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import (
            CustomAgent,
            CustomAgentKnowledgeSource,
            Notebook,
            NotebookNote,
            NotebookSource,
            Project,
            ProjectFile,
            UploadedFile,
        )

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            db.add(CustomAgent(id="agent0000001", user_id=uid,
                               name="A", system_prompt="s"))
            seq = 0

            def source(kind, ref):
                nonlocal seq
                seq += 1
                db.add(CustomAgentKnowledgeSource(
                    id=f"ks{seq:010d}", agent_id="agent0000001",
                    user_id=uid, kind=kind, ref=ref,
                    created_at=datetime(2026, 1, 1) + timedelta(seconds=seq)))

            for i in range(15):
                db.add(UploadedFile(
                    id=f"file{i:08d}", owner_id=uid,
                    filename=f"f{i}.txt", stored_path="x",
                    extension="txt",
                    extracted_text=f"file-{i} " + "y" * (50_000 if i == 0 else 100)))
                source("file", f"file{i:08d}")
            for i in range(5):
                db.add(Project(id=f"proj{i:08d}", user_id=uid,
                               name=f"Proj{i}"))
                db.add(UploadedFile(
                    id=f"pfile{i:07d}", owner_id=uid,
                    filename=f"pf{i}.txt", stored_path="x",
                    extension="txt",
                    extracted_text=f"proj-{i} " + "z" * 100))
                await db.flush()
                db.add(ProjectFile(project_id=f"proj{i:08d}",
                                   file_id=f"pfile{i:07d}"))
                source("project", f"proj{i:08d}")
            for i in range(5):
                db.add(Notebook(id=f"nb{i:08d}", user_id=uid,
                                name=f"Nb{i}"))
                db.add(NotebookNote(
                    id=f"nnote{i:07d}", notebook_id=f"nb{i:08d}",
                    user_id=uid, title="T",
                    content=f"nb-{i} " + "w" * 100))
                db.add(NotebookSource(
                    id=f"nsrc{i:08d}", notebook_id=f"nb{i:08d}",
                    user_id=uid, kind="url", ref="https://e.com",
                    summary_text=f"sum-{i}"))
                source("notebook", f"nb{i:08d}")
            await db.commit()
        return uid

    uid = asyncio.run(seed())

    async def run():
        from backend.api_routes.agents_routes import (
            agent_knowledge_context,
        )
        from backend.database import AsyncSessionLocal
        from backend.models import CustomAgent

        async with AsyncSessionLocal() as db:
            agent = await db.get(CustomAgent, "agent0000001")
            return await agent_knowledge_context(db, agent, uid)

    counter = _counter()
    counter["n"] = 0
    out = asyncio.run(run())
    # All 25 sources resolve in attach order; the one huge file
    # still caps at the 2,000-char per-source excerpt.
    assert len(out) == 25
    assert [o["title"] for o in out[:3]] == ["f0.txt", "f1.txt", "f2.txt"]
    assert out[15]["title"] == "Proj0"
    assert out[20]["title"] == "Nb0"
    assert len(out[0]["text"]) == 2000
    assert out[0]["text"].startswith("file-0 ")
    assert "proj-0" in out[15]["text"]
    assert "nb-0" in out[20]["text"]
    assert counter["n"] <= 9, counter["n"]


def test_poster_file_resolver_batched(tmp_path, monkeypatch):
    """40 distinct image layers: was one query (+ stat + read)
    per layer, sequentially."""
    from backend.config import settings

    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(settings, "UPLOAD_DIR", upload_dir)
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import UploadedFile

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            for i in range(40):
                name = f"pic{i}.png"
                stored = upload_dir / f"{i:012x}_{name}"
                stored.write_bytes(b"\x89PNG" + bytes([i]))
                db.add(UploadedFile(
                    id=f"pic{i:09d}", owner_id=uid, filename=name,
                    stored_path=str(stored), extension="png",
                    size_bytes=5))
            await db.commit()
        return uid

    uid = asyncio.run(seed())
    design = {"layers": [
        {"type": "image", "name": f"L{i}",
         "source": {"kind": "file", "file_id": f"pic{i:09d}"}}
        for i in range(40)]}

    async def run():
        from backend.api_routes.posters_routes import _file_resolver
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            resolver = await _file_resolver(db, uid, design)
            return [resolver(layer) for layer in design["layers"]]

    counter = _counter()
    counter["n"] = 0
    resolved = asyncio.run(run())
    assert len(resolved) == 40
    assert resolved[3][0] == b"\x89PNG\x03"
    assert counter["n"] <= 3, counter["n"]

    # Missing file still names its layer, in layer order.
    bad = {"layers": [
        {"type": "image", "name": "good",
         "source": {"kind": "file", "file_id": "pic000000000"}},
        {"type": "image", "name": "gone",
         "source": {"kind": "file", "file_id": "missing00000"}},
    ]}

    async def run_bad():
        from backend.api_routes.posters_routes import _file_resolver
        from backend.database import AsyncSessionLocal
        from fastapi import HTTPException

        async with AsyncSessionLocal() as db:
            try:
                await _file_resolver(db, uid, bad)
            except HTTPException as exc:
                return exc
        return None

    exc = asyncio.run(run_bad())
    assert exc is not None and exc.status_code == 404
    assert "gone" in exc.detail


def test_memory_import_project_ownership_batched(tmp_path, monkeypatch):
    """60 project-scoped rows: was one ownership query per row."""
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Project

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            db.add(Project(id="proj00000001", user_id=uid, name="Mine"))
            await db.commit()
        return uid

    uid = asyncio.run(seed())
    from backend.api_routes import memory_routes

    saved = []

    async def fake_save(content, **kwargs):
        saved.append(kwargs)
        return SimpleNamespace(id=f"mem{len(saved):09d}")

    monkeypatch.setattr(memory_routes, "save_memory", fake_save)
    rows = [memory_routes.MemoryImportRow(
        content=f"m{i}", user_id=uid, scope="project",
        project_id="proj00000001" if i % 2 == 0 else "projforeign1")
        for i in range(60)]

    async def run():
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            return await memory_routes.import_memories(
                rows, db=db, user=SimpleNamespace(id=uid))

    counter = _counter()
    counter["n"] = 0
    out = asyncio.run(run())
    assert out["imported"] == 60
    # Owned project keeps scope; foreign lands personal (unchanged).
    assert saved[0]["scope"] == "project"
    assert saved[1]["scope"] == "personal"
    # One batched ownership lookup + audit commit.
    assert counter["n"] <= 4, counter["n"]


def test_undo_retention_bulk_delete(tmp_path, monkeypatch):
    """520 stale entries: was one db.get (full payload) + delete
    per stale row on every journal_add past the cap. The
    in-flight (undoing) entry still survives pruning."""
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.undo_journal_models import UndoJournalEntry

        uid = await _user_id()
        base = datetime(2026, 1, 1)
        async with AsyncSessionLocal() as db:
            for i in range(521):
                db.add(UndoJournalEntry(
                    id=f"undo{i:012d}", user_id=uid, action="x",
                    surface="s", label="l",
                    inverse_kind="note_delete",
                    payload_json=json.dumps({"blob": "y" * 2000}),
                    status="undoing" if i == 0 else "pending",
                    actor="agent",
                    created_at=base + timedelta(seconds=i),
                    updated_at=base))
            await db.commit()
        return uid

    uid = asyncio.run(seed())

    async def run():
        from backend.database import AsyncSessionLocal
        from backend.undo_journal import journal_add
        from backend.undo_journal_models import UndoJournalEntry
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            entry = await journal_add(
                db, uid, action="x", surface="s", label="new",
                inverse_kind="note_delete", payload={"a": 1})
            await db.commit()
            total = await db.scalar(select(func.count()).select_from(
                UndoJournalEntry).where(
                    UndoJournalEntry.user_id == uid))
            undoing = await db.get(UndoJournalEntry, "undo000000000000")
            return entry.id, total, undoing is not None

    counter = _counter()
    counter["n"] = 0
    entry_id, total, undoing_kept = asyncio.run(run())
    assert entry_id
    assert undoing_kept  # in-flight undo never pruned
    assert total <= 501, total  # 500 cap + the in-flight one
    # insert + stale select + one bulk delete (+ commit/count/get).
    assert counter["n"] <= 8, counter["n"]


# ------------------------------------------------------- event-loop CPU

def test_folder_export_off_event_loop(tmp_path, monkeypatch):
    """Zipping a folder of chats ran render+deflate on the loop."""
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat, Message

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            for i in range(30):
                db.add(Chat(id=f"chat{i:08d}", title=f"C{i}",
                            model="m", group_name="Folder",
                            owner_id=uid))
                # Incompressible-ish body so deflate does real work.
                body = hashlib.sha256(f"seed{i}".encode()).hexdigest()
                db.add(Message(id=f"msg{i:09d}",
                               chat_id=f"chat{i:08d}", role="user",
                               content=body * 6000))
            await db.commit()
        return uid

    uid = asyncio.run(seed())

    async def run():
        from backend.api_routes.chat_perfection_routes import (
            export_folder,
        )
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            return await _ticks_during(export_folder(
                group_name="Folder", db=db,
                current_user=SimpleNamespace(id=uid)))

    response, ticks = asyncio.run(run())
    archive = zipfile.ZipFile(io.BytesIO(response.body))
    assert len(archive.namelist()) == 60
    assert ticks >= 5, ticks


def test_bootstrap_off_event_loop_and_pending_bounded(monkeypatch):
    """Bootstrap subprocess ran on the loop (30 s timeout);
    abandoned approvals accumulated without bound or expiry."""
    from backend.api_routes import skills_v2_routes as routes
    from backend.skills import bootstrap as bootstrap_mod
    from backend.skills import registry as registry_mod

    skill = SimpleNamespace(bootstrap_command="echo hi",
                            source_dir="/tmp/skill")
    monkeypatch.setattr(registry_mod, "get_registry",
                        lambda: SimpleNamespace(get=lambda _name: skill))
    routes._pending_bootstrap.clear()
    routes._pending_skill_runs.clear()

    def slow_resolve(skill_dir, command, approval=None):
        time.sleep(0.35)
        return {"status": "ok", "body": "hi"}

    monkeypatch.setattr(bootstrap_mod, "resolve_bootstrap_body",
                        slow_resolve)
    user = SimpleNamespace(id="u1")

    async def run():
        first = await routes.bootstrap_skill_endpoint(
            "demo", routes.BootstrapIn(), user=user)
        approval_id = first["approval_id"]
        routes._pending_bootstrap[approval_id]["gate"]["decision"] = True
        return await _ticks_during(routes.bootstrap_skill_endpoint(
            "demo", routes.BootstrapIn(approval_id=approval_id),
            user=user))

    out, ticks = asyncio.run(run())
    assert out["status"] == "ok"
    assert ticks >= 10, ticks

    # Abandoned approvals: creating many must stay bounded.
    async def flood():
        for _ in range(300):
            await routes.bootstrap_skill_endpoint(
                "demo", routes.BootstrapIn(), user=user)

    asyncio.run(flood())
    assert len(routes._pending_bootstrap) <= 256
    routes._pending_bootstrap.clear()


def test_skill_run_pending_bounded(monkeypatch, tmp_path):
    """Same unbounded accumulation on the skill-run approval path."""
    from backend.api_routes import skills_v2_routes as routes

    skill_dir = tmp_path / "demo"
    (skill_dir / "scripts").mkdir(parents=True)
    script = skill_dir / "scripts" / "run.py"
    script.write_text("print(1)\n", encoding="utf-8")
    monkeypatch.setattr(routes, "_skill_dir_or_404",
                        lambda _name: skill_dir)
    monkeypatch.setattr(routes, "assert_hash_ok",
                        lambda _name: (True, ""))
    routes._pending_skill_runs.clear()
    user = SimpleNamespace(id="u1")

    async def flood():
        for _ in range(300):
            await routes.run_skill_script(
                "demo", routes.RunIn(script="run.py"),
                db=None, user=user)

    asyncio.run(flood())
    assert len(routes._pending_skill_runs) <= 256
    routes._pending_skill_runs.clear()


def test_design_systems_list_off_loop_and_size_bounded(
        tmp_path, monkeypatch):
    """List read+parsed every stored file on the loop, however
    large a corrupt/planted file grew."""
    from backend.api_routes import media_pipeline_routes as routes

    design_dir = tmp_path / "designs"
    design_dir.mkdir()
    for i in range(24):
        (design_dir / f"u1-sys{i}.json").write_text(json.dumps(
            {"name": f"S{i}", "tokens": {"color": {"a": "#fff"}},
             "evidence": [{"blob": "x" * 300_000}]}), encoding="utf-8")
    # Planted/corrupt oversize file: valid JSON, valid name, but
    # far beyond anything the create route can write (8 MiB body).
    (design_dir / "u1-huge.json").write_text(json.dumps(
        {"name": "Huge", "evidence": [{"blob": "y" * 20_000_000}]}), encoding="utf-8")
    (design_dir / "u1-broken.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(routes, "_design_dir", lambda: design_dir)

    async def run():
        return await _ticks_during(
            routes.list_design_systems(user=SimpleNamespace(id="u1")),
            interval=0.001)

    out, ticks = asyncio.run(run())
    names = [s["name"] for s in out["systems"]]
    assert names == sorted(f"S{i}" for i in range(24))  # filename order
    assert ticks >= 5, ticks


def test_json_store_read_size_bounded(tmp_path):
    """A store file grown huge (corrupt/planted) was read whole
    into memory on every read; oversize reads as corrupt."""
    from backend.json_store import read_json

    small = tmp_path / "small.json"
    small.write_text('{"a": 1}', encoding="utf-8")
    assert read_json(small, {}) == {"a": 1}
    huge = tmp_path / "huge.json"
    with huge.open("wb") as fh:
        fh.write(b'{"a": "')
        fh.write(b"x" * (40 * 1024 * 1024))
        fh.write(b'"}')
    assert read_json(huge, {"default": True}) == {"default": True}


# ------------------------------------------------------------ code graph

def test_code_graph_payload_cached_and_conditional(monkeypatch):
    """Domains recomputed + re-serialised per request; a 304
    still paid full compute. Same graph fingerprint = cached
    bytes; changed fingerprint = recompute."""
    from backend.api_routes import code_graph_routes as routes

    calls = {"n": 0}
    graph = {"fingerprint": {"a.py": [10, 1, "h1"]},
             "schema_version": 1, "extractor_version": 1,
             "stats": {"max_files": 500}}

    async def fake_graph(root, request=None):  # P51B108-G: _graph_or_error gained request
        return graph, None

    def fake_compute(g, label_fn=None):
        calls["n"] += 1
        return {"domains": [{"id": "d1", "node_count": 3}],
                "snapshot": "snap", "dropped_empty": 0}

    monkeypatch.setattr(routes, "_graph_or_error", fake_graph)
    monkeypatch.setattr(routes, "compute_domains", fake_compute)
    monkeypatch.setattr(routes, "domain_payload",
                        lambda _g, _domains: {"columns": [], "edges": []})
    if hasattr(routes, "_payload_cache"):
        routes._payload_cache.clear()
        routes._payload_cache_bytes = 0
    user = SimpleNamespace(id="u1")

    def request(headers=None):
        return SimpleNamespace(headers=headers or {})

    async def run():
        first = await routes.graph_domains(
            root=None, with_labels=False, model_id=None,
            idempotency_key=None, db=None, user=user,
            request=request())
        etag = first.headers["etag"]
        second = await routes.graph_domains(
            root=None, with_labels=False, model_id=None,
            idempotency_key=None, db=None, user=user,
            request=request({"x-sangam-if-none-match": etag}))
        return first, second

    first, second = asyncio.run(run())
    assert first.status_code == 200
    assert second.status_code == 304
    assert calls["n"] == 1, calls

    # A changed graph must recompute, never serve stale bytes.
    graph["fingerprint"] = {"a.py": [11, 2, "h2"]}
    third = asyncio.run(routes.graph_domains(
        root=None, with_labels=False, model_id=None,
        idempotency_key=None, db=None, user=user, request=request()))
    assert third.status_code == 200
    assert calls["n"] == 2, calls
    if hasattr(routes, "_payload_cache"):
        routes._payload_cache.clear()
        routes._payload_cache_bytes = 0


def test_knowledge_js_sends_graph_etag():
    """knowledge.js never sent X-Sangam-If-None-Match, so the
    FIX8 304 saving was API-client-only (recorded remainder)."""
    source = (_FRONTEND / "js/features/knowledge/knowledge.js") \
        .read_text(encoding="utf-8")
    assert "X-Sangam-If-None-Match" in source
    assert "304" in source
    for path in ("/code-graph/domains", "/code-graph/diagnosis",
                 "/code-graph/review"):
        assert path in source


# ------------------------------------------------------------- first load

def _first_load_files() -> list[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [_FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [_FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_excludes_analytics_metrics():
    """Opt-in stream metrics (off by default) was eager via
    chat.js, dragging shared/features.js with it, while app.js
    already lazy-loads analytics after start."""
    files = _first_load_files()
    names = {p.name for p in files}
    assert "stream_metrics.js" not in names
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # Budget 455,000 unchanged; headroom was ~118 B before.
    # FIX9 seam re-base: measured 453,363 merged (chat/sec/ui JS
    # landed after the speed branch's 452,214; still 1,637 B under
    # the 455,000 budget, wire 320,010).
    assert source_gz <= 455_000, source_gz  # P51B89-A budget invariant
