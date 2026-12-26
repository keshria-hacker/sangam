"""Round K lane A residuals (backend).

Reproduced at b7da9b426 (seeded TestClient, throttled VM):
- Project list/search missed non-ASCII case variants: "CAFÉ"
  found no project "Café …", "café" found no project document/
  note holding "CAFÉ" (single-form icontains; SQLite LIKE folds
  ASCII case only). Knowledge note results and every project
  search result carried no matched snippet, so a body-only
  match showed a bare title.
- A daily workflow could only start at 9:00 world time (UTC)
  = 14:30 in India; there was no timezone choice, and an
  unknown stored timezone would have silently meant UTC.
- list_memories silently capped its pool at 200 whatever the
  caller asked (knowledge search asks 500), and post-filters
  shrank that capped pool further.
- Document search over 20 x 1.1 MB texts took ~0.32-0.50 s;
  the snippet SQL window (lower()+instr over each megabyte)
  was ~209 ms of it for 10 results.
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch, db_name="rka.db"):
    from backend.config import settings
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "MASTER_KEY",
                        Fernet.generate_key().decode())
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="rka_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# --- non-ASCII snippet knowledge/projects ----------------------------

def test_project_and_knowledge_non_ascii_snippets(
        tmp_path, monkeypatch):
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir()
    monkeypatch.setenv("SANGAM_MEMORY_NOTES_DIR", str(notes_dir))
    (notes_dir / "2026-12-27-cafe.md").write_text(
        "---\ntitle: Trip plan\n---\n"
        "Meet at the CAFÉ near the station.\n", encoding="utf-8")
    client = _api_client(tmp_path, monkeypatch, "rka-search.db")
    headers = _auth(client)
    resp = client.post("/api/files", headers=headers, files={
        "file": ("trip.md",
                 ("lorem ipsum " * 50
                  + "Meet at CAFÉ for budget.").encode(),
                 "text/markdown")})
    assert resp.status_code == 200, resp.text
    file_id = resp.json()["file_id"]
    resp = client.post("/api/projects", headers=headers, json={
        "name": "Café project", "instructions": "plan"})
    assert resp.status_code == 201, resp.text
    project_id = resp.json()["id"]

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.models import (
            Artifact,
            ArtifactVersion,
            Notebook,
            NotebookNote,
            ProjectDocument,
            ProjectFile,
            ProjectNote,
            User,
        )
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            uid = (await db.execute(select(User.id))).scalar_one()
            art = Artifact(id="art-rka1", user_id=uid,
                           title="Trip doc", type="doc")
            db.add(art)
            db.add(ArtifactVersion(
                id="ver-rka1", artifact_id=art.id, version=1,
                content="Meet at CAFÉ near the station."))
            nb = Notebook(id="nb-rka1", user_id=uid, name="Notebook")
            db.add(nb)
            note = NotebookNote(
                id="note-rka1", user_id=uid, notebook_id=nb.id,
                title="Trip note",
                content="Meet at CAFÉ near the station.")
            db.add(note)
            await db.flush()
            db.add(ProjectDocument(project_id=project_id,
                                   artifact_id=art.id))
            db.add(ProjectNote(project_id=project_id, note_id=note.id))
            db.add(ProjectFile(project_id=project_id, file_id=file_id))
            await db.commit()

    asyncio.run(_seed())

    # Project list: CAFÉ finds "Café project".
    projects = client.get("/api/projects", headers=headers,
                          params={"q": "CAFÉ"}).json()["projects"]
    assert [p["name"] for p in projects] == ["Café project"]

    # Project search: café finds CAFÉ everywhere, with snippets.
    for query in ("café", "CAFÉ"):
        found = client.get(
            f"/api/projects/{project_id}/search", headers=headers,
            params={"q": query}).json()
        assert [f["filename"] for f in found["files"]] == ["trip.md"]
        assert "CAFÉ" in found["files"][0]["snippet"]
        assert [d["title"] for d in found["documents"]] == ["Trip doc"]
        assert "CAFÉ" in found["documents"][0]["snippet"]
        assert [n["title"] for n in found["notes"]] == ["Trip note"]
        assert "CAFÉ" in found["notes"][0]["snippet"]

    # Notebook note search agrees.
    notes = client.get("/api/notebooks/nb-rka1/notes",
                       headers=headers,
                       params={"q": "café"}).json()["notes"]
    assert [n["title"] for n in notes] == ["Trip note"]
    all_notes = client.get("/api/notes", headers=headers,
                           params={"q": "café"}).json()["notes"]
    assert [n["title"] for n in all_notes] == ["Trip note"]

    # Knowledge search: the note result now explains itself.
    results = client.get(
        "/api/knowledge/search", headers=headers,
        params={"q": "café", "types": ["document", "note"]}
    ).json()["results"]
    by_type = {r["type"]: r for r in results}
    assert "CAFÉ" in by_type["document"]["snippet"]
    assert by_type["note"]["label"] == "Trip plan"
    assert "CAFÉ" in by_type["note"]["snippet"]


def test_project_search_snippet_ui():
    js = (_ROOT / "mainfiles/frontend/js/features/knowledge"
          / "projects.js").read_text(encoding="utf-8")
    assert "chat.snippet" in js and "artifact.snippet" in js


# --- workflow daily timezone ------------------------------------------

_DEF = {"nodes": [{"id": "t", "type": "text",
                   "config": {"template": "hi"}}], "edges": []}


def test_workflow_timezone_next_run_and_validation():
    from backend.workflows import (
        WorkflowError,
        validate_definition,
        workflow_next_run,
        workflow_timezone,
    )

    now = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
    ist = dict(_DEF, settings={"timezone": "Asia/Kolkata"})
    # 9:00 India time = 03:30 world time, same day.
    assert workflow_next_run("daily@09:00", ist, now) == \
        datetime(2026, 12, 27, 3, 30, tzinfo=UTC)
    # No timezone keeps world time (UTC), labelled as such in UI.
    assert workflow_next_run("daily@09:00", _DEF, now) == \
        datetime(2026, 12, 27, 9, 0, tzinfo=UTC)
    assert workflow_timezone(_DEF) is None
    assert workflow_next_run("manual", ist, now) is None
    # Unknown timezone: plain refusal, never silent UTC.
    bad = dict(_DEF, settings={"timezone": "Not/AZone"})
    try:
        validate_definition(bad)
    except WorkflowError as exc:
        assert "Asia/Kolkata" in str(exc)
        assert "world time (UTC)" in str(exc)
    else:
        raise AssertionError("bad timezone accepted")
    try:
        workflow_next_run("daily@09:00", bad, now)
    except WorkflowError:
        pass
    else:
        raise AssertionError("bad timezone silently scheduled")


def test_workflow_ist_option_api_and_ui(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "rka-wf.db")
    headers = _auth(client)
    ist = dict(_DEF, settings={"timezone": "Asia/Kolkata"})
    created = client.post("/api/workflows", headers=headers, json={
        "name": "Morning IST", "definition": ist,
        "trigger": "daily@09:00", "enabled": True})
    assert created.status_code == 201, created.text
    wf = created.json()
    assert wf["timezone"] == "Asia/Kolkata"
    # Next start is 03:30 UTC (9:00 IST), never 09:00 UTC.
    assert wf["next_run"].endswith("T03:30:00"), wf["next_run"]
    listed = client.get("/api/workflows", headers=headers).json()
    row = next(w for w in listed["workflows"] if w["id"] == wf["id"])
    assert row["timezone"] == "Asia/Kolkata"

    bad = dict(_DEF, settings={"timezone": "Not/AZone"})
    refused = client.post("/api/workflows", headers=headers, json={
        "name": "Bad zone", "definition": bad,
        "trigger": "daily@09:00", "enabled": False})
    assert refused.status_code == 422, refused.text
    assert "Asia/Kolkata" in refused.text

    js = (_ROOT / "mainfiles/frontend/js/features/workflows"
          / "workflows.js").read_text(encoding="utf-8")
    assert "Every day at 9:00 India time (IST)" in js
    assert "Every day at 9:00 world time (UTC)" in js
    assert "India time (IST)" in js


def test_scheduler_unknown_timezone_does_not_run(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "rka-sched.db")
    headers = _auth(client)
    created = client.post("/api/workflows", headers=headers, json={
        "name": "Daily", "definition": _DEF,
        "trigger": "daily@09:00", "enabled": True})
    assert created.status_code == 201, created.text
    wf_id = created.json()["id"]

    async def _tick():
        import json as _json
        from datetime import timedelta

        from backend.database import AsyncSessionLocal
        from backend.models import Workflow
        from backend.workflows import run_due_workflows_once

        async with AsyncSessionLocal() as db:
            wf = await db.get(Workflow, wf_id)
            bad = dict(_DEF, settings={"timezone": "Not/AZone"})
            wf.definition_json = _json.dumps(bad)
            wf.next_run = datetime.now(UTC) - timedelta(minutes=1)
            await db.commit()
        async with AsyncSessionLocal() as db:
            results = await run_due_workflows_once(db)
            wf = await db.get(Workflow, wf_id)
            return results, wf.next_run

    results, next_run = asyncio.run(_tick())
    assert results and results[0]["ok"] is False
    assert results[0]["run_id"] is None
    assert next_run is None


# --- memory pool cap ---------------------------------------------------

def test_list_memories_pool_not_capped_at_200(monkeypatch):
    from backend.memory import store

    docs = {f"m{i}": (f"budget cat memory {i}" if i % 3 == 0
                      else f"budget memory {i}")
            for i in range(1000)}

    class FakeCollection:
        def get(self, where=None, limit=50, include=None,
                where_document=None, offset=0):
            ids = list(docs)
            if where_document:
                pattern = where_document["$regex"]
                ids = [i for i in ids if re.search(pattern, docs[i])]
            ids = ids[offset:offset + limit]
            return {"ids": ids,
                    "documents": [docs[i] for i in ids],
                    "metadatas": [{} for _ in ids]}

    monkeypatch.setattr(store, "_get_collection", FakeCollection)
    # Asked for 500, gets 500 (was silently 200).
    found = asyncio.run(store.list_memories(
        user_id="u1", limit=500, text_query="budget"))
    assert len(found) == 500
    # Multi-word post-filter pages past the first pool batch:
    # only every third memory has both words.
    found = asyncio.run(store.list_memories(
        user_id="u1", limit=100, text_query="cat budget"))
    assert len(found) == 100
    assert all("cat" in r.content for r in found)
    # No query also honours the asked-for count.
    found = asyncio.run(store.list_memories(user_id="u1", limit=500))
    assert len(found) == 500


# --- document search speed shape --------------------------------------

def test_file_snippets_big_document(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "rka-doc.db")
    headers = _auth(client)
    big = ("lorem ipsum dolor sit amet " * 40000
           + "needleword tail").encode()
    resp = client.post("/api/files", headers=headers, files={
        "file": ("big.md", big, "text/markdown")})
    assert resp.status_code == 200, resp.text
    results = client.get(
        "/api/knowledge/search", headers=headers,
        params={"q": "needleword", "types": ["document"]}
    ).json()["results"]
    assert len(results) == 1
    assert "needleword tail" in results[0]["snippet"]
    # The big-text path is the measured one (see module docstring);
    # pin its existence so the SQL lower() window cannot creep
    # back over megabyte texts.
    common = (_ROOT / "mainfiles/backend/api_routes"
              / "common.py").read_text(encoding="utf-8")
    assert "_SNIPPET_SQL_WINDOW_MAX" in common
