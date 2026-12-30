"""FIX11 hunt — speed / reliability (fix round 11, worker C).

Measured before (base a5f4c3d7): the 5 s team monitor poll re-scanned
the same 50 team runs, re-read the model override and rebuilt the
model catalogue once per specialist (+ coordinator), and the crew
monitor did a db.get + catalogue rebuild per worker with no
conditional-304; media-job kinds (pipeline stage, TTS, image,
ffmpeg inventory, fetch/storyboard/local-edit, audiobook spans) ran
their synchronous engine work on the event loop, freezing every
other request for the job's duration; data-analysis parse_csv /
run_steps also ran on the loop, a crash left its run ``running``
forever (1 s poll never ends), and its list endpoints loaded every
dataset's full csv_text / every run's spec_json just to list them;
every memory append loaded ALL entities, then up to ~4 queries per
extracted entity, and entities_for_memory was one query per link;
CalDAV sync did a db.get per linked event (pull, remote-delete and
tombstone passes) plus an O(events x links) push lookup; watched
folder sync/delete did a db.get (and ORM delete) per file;
load_media_attachment read sidecars unbounded (the claim path was
capped in FIX10, the serve/chat path was not), a disk-full sidecar
write orphaned the data file, and the FIX10 claim-lock registry
grew one lock per media id forever; undo restore read the whole
current file on the loop however large it had grown; list_files
glob+stat ran on the loop; code-graph build registries grew per
root forever; markdown's download helpers were eager on first load
though only a button click uses them.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import re
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix11.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="fix11_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _sql_counter():
    from backend.database import get_engine
    from sqlalchemy import event

    counter = {"n": 0, "stmts": []}

    @event.listens_for(get_engine().sync_engine, "before_cursor_execute")
    def _count(_conn, _cursor, statement, *_args):
        counter["n"] += 1
        counter["stmts"].append(statement)

    return counter


async def _seed_user(db, uid="u1"):
    from backend.models import User

    db.add(User(id=uid, username=f"user-{uid}",
                password_salt="s", password_hash="h"))
    await db.flush()


async def _uid():
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return (await db.execute(select(User))).scalars().first().id


# ------------------------------------------------------------- monitor N+1

def test_team_monitor_batches_queries_and_catalogue(tmp_path, monkeypatch):
    """One 50-run scan, one override read, one catalogue build for
    the whole 5 s poll — not one of each per specialist."""
    _setup_db(tmp_path, monkeypatch)
    from backend import llm
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun
    from backend.team_mailbox import monitor_rows_for_team
    from backend.team_mailbox_models import TeamAgentModel

    calls = {"list_models": 0}

    async def fake_list_models(db, user_id=None):
        calls["list_models"] += 1
        return [SimpleNamespace(id="mock::m", context_window=1000)]

    async def fake_default(db, user_id=None, models=None):
        return "mock::m"

    monkeypatch.setattr(llm, "list_models", fake_list_models)
    monkeypatch.setattr(llm, "default_model_id", fake_default)
    from backend.team_mailbox import reset_monitor_catalog_cache

    reset_monitor_catalog_cache()

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            for i, agent in enumerate(("researcher", "fact-checker")):
                db.add(AgentRun(
                    id=f"run-{agent}", user_id="u1", kind="team",
                    title=f"Team research — {agent}: task",
                    model="mock::m", status="done", tokens=60 + i,
                    steps_json="x" * 5000))
            db.add(TeamAgentModel(user_id="u1", team_id="research",
                                  agent_id="researcher", model="mock::m"))
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            out = await monitor_rows_for_team(
                db, user_id="u1", team_id="research")
        return out, counter

    out, counter = asyncio.run(run())
    rows = {r["agent_id"]: r for r in out["agents"]}
    assert rows["researcher"]["tokens"] == 60
    assert rows["researcher"]["context_pct"] == 6.0
    assert rows["fact-checker"]["tokens"] == 61
    assert rows["coordinator"]["tokens"] in (60, 61)
    assert calls["list_models"] == 1, calls
    assert counter["n"] <= 4, counter["stmts"]
    # The 50-run scan must not drag steps_json along.
    assert not any("steps_json" in s for s in counter["stmts"])


def test_crew_monitor_batches_and_revalidates(tmp_path, monkeypatch):
    """20 workers: one run-row read + one catalogue build, and the
    endpoint answers 304 on an unchanged re-poll."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    from backend import llm
    from backend.crew_models import CrewRun
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun

    calls = {"list_models": 0}

    async def fake_list_models(db, user_id=None):
        calls["list_models"] += 1
        return [SimpleNamespace(id="mock::m", context_window=1000)]

    monkeypatch.setattr(llm, "list_models", fake_list_models)
    uid = asyncio.run(_uid())

    async def seed():
        async with AsyncSessionLocal() as db:
            workers = []
            for i in range(20):
                db.add(AgentRun(
                    id=f"wrun-{i}", user_id=uid, kind="crew",
                    title=f"worker {i}", model="mock::m",
                    status="done", tokens=i))
                workers.append({"id": f"w{i}", "subtask": f"t{i}",
                                "run_id": f"wrun-{i}", "status": "done",
                                "tokens": 0, "reruns": 0})
            db.add(CrewRun(
                id="crew-1", user_id=uid, coordinator_run_id="",
                repo=".", task="t", status="done",
                workers_json=json.dumps(workers)))
            await db.commit()

    asyncio.run(seed())
    counter = _sql_counter()
    r = client.get("/api/crew/runs/crew-1/monitor", headers=headers)
    assert r.status_code == 200, r.text
    assert len(r.json()["agents"]) == 21
    assert calls["list_models"] == 1, calls
    assert counter["n"] <= 6, counter["stmts"]
    etag = r.headers.get("etag")
    assert etag
    r2 = client.get("/api/crew/runs/crew-1/monitor", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert r2.status_code == 304 and not r2.content


# ------------------------------------------------- media jobs off the loop

def _seed_media_job(uid, job_id, kind, inp):
    from backend.database import AsyncSessionLocal
    from backend.models import MediaJob

    async def _insert():
        async with AsyncSessionLocal() as db:
            db.add(MediaJob(id=job_id, user_id=uid, kind=kind,
                            status="pending",
                            input_json=json.dumps(inp)))
            await db.commit()

    asyncio.run(_insert())


def _media_status(job_id):
    from backend.database import AsyncSessionLocal
    from backend.models import MediaJob

    async def _get():
        async with AsyncSessionLocal() as db:
            job = await db.get(MediaJob, job_id)
            return job.status, json.loads(job.result_json or "{}")

    return asyncio.run(_get())


def test_media_job_sync_work_runs_off_event_loop(tmp_path, monkeypatch):
    """Pipeline stages, TTS synthesis and fetch/storyboard/edit
    helpers are synchronous engine work; the executor must run
    them in a worker thread so polls/chat stay responsive."""
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = asyncio.run(_uid())
    from backend.api_routes import media_jobs_routes as mj

    main_ident = threading.get_ident()
    seen = {}

    def fake_stage(stage, inp, user_id):
        seen["stage"] = threading.get_ident()
        return {"ok": stage["name"]}

    monkeypatch.setattr(mj, "_run_pipeline_stage", fake_stage)
    _seed_media_job(uid, "mj-pipe", "tts", {
        "kind": "tts", "text": "x",
        "pipeline": {"stages": [{"name": "s1"}]}})
    asyncio.run(mj._execute_media_job("mj-pipe", uid))
    assert _media_status("mj-pipe")[0] == "succeeded"
    assert seen["stage"] != main_ident

    from backend import voice
    from backend.api_routes import media_routes

    def fake_synth(text, voice_id):
        seen["tts"] = threading.get_ident()
        return b"wav", "audio/wav"

    monkeypatch.setattr(voice, "synthesize", fake_synth)
    monkeypatch.setattr(
        media_routes, "save_media_file",
        lambda *a, **k: SimpleNamespace(
            id="m1", url="/m1", mime_type="audio/wav"))
    _seed_media_job(uid, "mj-tts", "tts", {"kind": "tts", "text": "hi"})
    asyncio.run(mj._execute_media_job("mj-tts", uid))
    assert _media_status("mj-tts")[0] == "succeeded"
    assert seen["tts"] != main_ident

    def fake_fetch(inp, user_id):
        seen["fetch"] = threading.get_ident()
        return {"media_id": "m2"}

    monkeypatch.setattr(mj, "_run_fetch_url", fake_fetch)
    _seed_media_job(uid, "mj-fetch", "fetch_url",
                    {"kind": "fetch_url", "url": "https://x.test/v"})
    asyncio.run(mj._execute_media_job("mj-fetch", uid))
    assert _media_status("mj-fetch")[0] == "succeeded"
    assert seen["fetch"] != main_ident


def test_media_cancel_flag_does_not_leak_after_terminal(
        tmp_path, monkeypatch):
    """Cancel racing the settle: the flag must not linger in the
    registry forever (one leaked entry per lost race)."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = asyncio.run(_uid())
    from backend.api_routes import media_jobs_routes as mj
    from backend.database import AsyncSessionLocal
    from backend.models import MediaJob

    async def seed():
        async with AsyncSessionLocal() as db:
            db.add(MediaJob(id="mj-done", user_id=uid, kind="tts",
                            status="succeeded", input_json="{}"))
            await db.commit()

    asyncio.run(seed())
    # Simulate the race window: flag added for a job that is
    # already terminal, then the endpoint re-checks.
    mj.request_media_job_cancel("mj-done")
    r = client.post("/api/media-jobs/mj-done/cancel", headers=headers)
    assert r.status_code == 409
    assert not mj.is_media_job_cancelled("mj-done")


# ------------------------------------------------------- data analysis

def test_data_analysis_compute_off_loop_and_stuck_recovery(
        tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes import data_analysis_routes as da
    from backend.database import AsyncSessionLocal
    from backend.job_recovery import reconcile_stale_jobs
    from backend.models import DataAnalysisDataset, DataAnalysisRun

    main_ident = threading.get_ident()
    seen = {}
    real_parse = da.parse_csv

    def spy_parse(text):
        seen["parse"] = threading.get_ident()
        return real_parse(text)

    def fake_steps(dataset, spec, name, sha):
        seen["steps"] = threading.get_ident()
        yield {"step": "report", "status": "done",
               "result": {"result_sha256": "abc", "method": "m",
                          "assumptions": []}}

    monkeypatch.setattr(da, "parse_csv", spy_parse)
    monkeypatch.setattr(da, "run_steps", fake_steps)

    async def seed_and_run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(DataAnalysisDataset(
                id="ds1", user_id="u1", name="d", csv_text="a\n1\n",
                source_sha256="s", row_count=1, columns_json="[]"))
            db.add(DataAnalysisRun(
                id="run1", user_id="u1", dataset_id="ds1",
                spec_json="{}", steps_json="{}", status="running"))
            old = datetime.now(UTC) - timedelta(hours=7)
            db.add(DataAnalysisRun(
                id="run-stuck", user_id="u1", dataset_id="ds1",
                spec_json="{}", steps_json="{}", status="running",
                created_at=old, updated_at=old))
            await db.commit()
        await da._execute_run("run1")
        async with AsyncSessionLocal() as db:
            settled = await reconcile_stale_jobs(db)
            stuck = await db.get(DataAnalysisRun, "run-stuck")
            fresh = await db.get(DataAnalysisRun, "run1")
            return settled, stuck.status, stuck.error, (fresh.status, fresh.error)

    settled, stuck_status, stuck_error, fresh_status = asyncio.run(
        seed_and_run())
    assert fresh_status == ("done", None), fresh_status
    assert seen["parse"] != main_ident
    assert seen["steps"] != main_ident
    assert settled >= 1
    assert stuck_status == "failed"
    assert "interrupted" in (stuck_error or "")


def test_data_analysis_lists_do_not_load_heavy_columns(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = asyncio.run(_uid())
    from backend.database import AsyncSessionLocal
    from backend.models import DataAnalysisDataset, DataAnalysisRun

    async def seed():
        async with AsyncSessionLocal() as db:
            db.add(DataAnalysisDataset(
                id="ds1", user_id=uid, name="d",
                csv_text="a\n" + "1\n" * 5000,
                source_sha256="s", row_count=5000, columns_json="[]"))
            db.add(DataAnalysisRun(
                id="run1", user_id=uid, dataset_id="ds1",
                spec_json=json.dumps({"x": "y" * 5000}),
                steps_json="{}", status="done"))
            await db.commit()

    asyncio.run(seed())
    counter = _sql_counter()
    r = client.get("/api/data-analysis/datasets", headers=headers)
    assert r.status_code == 200 and r.json()["datasets"][0]["id"] == "ds1"
    assert not any("csv_text" in s for s in counter["stmts"]), \
        counter["stmts"]
    counter["stmts"].clear()
    r = client.get("/api/data-analysis/runs", headers=headers)
    assert r.status_code == 200 and r.json()["runs"][0]["id"] == "run1"
    assert not any("spec_json" in s for s in counter["stmts"]), \
        counter["stmts"]


# ------------------------------------------------------------ entities

def test_entity_linking_and_read_are_batched(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.database import AsyncSessionLocal
    from backend.memory.entities import entities_for_memory, link_memory_entities
    from backend.memory.graph import MemoryEntity

    names = [f"Person {chr(65 + i)}x" for i in range(10)]
    text = " met ".join(names)

    async def run():
        async with AsyncSessionLocal() as db:
            for i in range(50):  # known-entity pool the old code loaded whole
                db.add(MemoryEntity(id=f"ent-old-{i}", user_id="u1",
                                    name=f"Old Entity {i}"))
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            linked = await link_memory_entities(db, "u1", "mem1", text)
        link_sql = counter["n"]
        counter["n"] = 0
        async with AsyncSessionLocal() as db:
            found = await entities_for_memory(db, "mem1")
        return linked, found, link_sql, counter["n"]

    linked, found, link_sql, read_sql = asyncio.run(run())
    assert len(linked) == 10
    assert {e.name for e in found} == set(names)
    assert link_sql <= 8, link_sql
    assert read_sql <= 2, read_sql


# --------------------------------------------------------------- caldav

def test_caldav_sync_batches_linked_event_reads(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    import httpx
    from backend.caldav_sync import CalDavAccount, CalDavLink, _ics_hash, sync_account
    from backend.calendar_events import CalendarEvent, export_ics
    from backend.database import AsyncSessionLocal
    from backend.security import encrypt_field

    base = "http://localhost:5232/cal/"
    store = {}
    for i in range(30):
        ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
               f"UID:ev-{i}\r\nSUMMARY:Event {i} renamed\r\n"
               "DTSTART:20261221T090000Z\r\nDTEND:20261221T100000Z\r\n"
               "END:VEVENT\r\nEND:VCALENDAR\r\n")
        store[f"/cal/ev-{i}.ics"] = {"etag": '"e2"', "ics": ics}

    def handler(request):
        if request.method == "REPORT":
            body = "".join(
                f"<d:response><d:href>{href}</d:href><d:propstat><d:prop>"
                f"<d:getetag>{o['etag']}</d:getetag>"
                f"<c:calendar-data>{o['ics']}</c:calendar-data>"
                "</d:prop></d:propstat></d:response>"
                for href, o in store.items())
            return httpx.Response(207, text=(
                '<?xml version="1.0"?><d:multistatus '
                'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                f"{body}</d:multistatus>"))
        return httpx.Response(204, headers={"etag": '"e3"'})

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            acct = CalDavAccount(
                id="acct1", user_id="u1", name="cal",
                collection_url=base, username="u",
                password_encrypted=encrypt_field("pw"))
            db.add(acct)
            for i in range(30):
                ev = CalendarEvent(
                    id=f"ev{i:010d}", user_id="u1", title=f"Event {i}",
                    starts_at=datetime(2026, 12, 21, 9, 0),
                    ends_at=datetime(2026, 12, 21, 10, 0),
                    timezone="UTC", source="caldav",
                    external_uid=f"ev-{i}")
                db.add(ev)
                db.add(CalDavLink(
                    id=f"link{i}", account_id="acct1", user_id="u1",
                    href=f"{base}ev-{i}.ics", event_id=ev.id,
                    etag='"e1"', local_hash=_ics_hash(export_ics([ev]))))
            await db.commit()
            counter = _sql_counter()
            result = await sync_account(
                db, acct, transport=httpx.MockTransport(handler))
            await db.commit()
            return result, counter

    result, counter = asyncio.run(run())
    assert result["pulled"] == 30, result
    # links + events preload + push read; not one get per event.
    assert counter["n"] <= 8, counter["stmts"]


# ---------------------------------------------------------------- kb sync

def test_watched_folder_delete_is_batched(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.database import AsyncSessionLocal
    from backend.kb_sync import delete_watched_folder_files
    from backend.kb_sync_models import WatchedFile, WatchedFolder
    from backend.models import UploadedFile

    async def run():
        async with AsyncSessionLocal() as db:
            source = WatchedFolder(id="src1", user_id="u1", path="/tmp/x")
            db.add(source)
            await db.flush()
            for i in range(30):
                db.add(UploadedFile(
                    id=f"file{i:08d}", owner_id=None,
                    filename=f"f{i}.txt", stored_path="",
                    extension="txt", extracted_text="x" * 2000))
                db.add(WatchedFile(
                    source_id="src1", rel_path=f"f{i}.txt",
                    file_id=f"file{i:08d}", sha256="s"))
            await db.commit()
            counter = _sql_counter()
            removed = await delete_watched_folder_files(
                db, source, delete_fn=lambda fid: None)
            await db.commit()
            return removed, counter

    removed, counter = asyncio.run(run())
    assert removed == 30
    assert counter["n"] <= 6, counter["stmts"]
    assert not any("extracted_text" in s for s in counter["stmts"])


# --------------------------------------------------------- media store

def test_media_sidecar_read_capped_and_orphan_cleaned(
        tmp_path, monkeypatch):
    from backend import media_store
    from backend.config import settings

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    (media_dir / "aaaaaaaaaaaa.json").write_text(
        json.dumps({"id": "aaaaaaaaaaaa", "pad": "x" * 2_000_000}), encoding="utf-8")
    assert media_store.load_media_attachment(
        "aaaaaaaaaaaa", user_id="u1") is None

    def boom(*_a, **_k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(media_store, "atomic_write_text", boom)
    try:
        media_store.save_media_file(b"png-bytes", "x.png", "image/png",
                                    owner_id="u1")
        raise AssertionError("save should have raised")
    except OSError:
        pass
    leftovers = [p.name for p in media_dir.iterdir()
                 if p.name != "aaaaaaaaaaaa.json"]
    assert leftovers == [], leftovers


def test_claim_lock_registry_forgets_idle(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend import media_ownership as mo
    from backend.config import settings
    from backend.database import AsyncSessionLocal

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    media_dir = tmp_path / "media"
    media_dir.mkdir(exist_ok=True)
    for i in range(5):
        mid = f"{i:012x}"
        (media_dir / f"{mid}.json").write_text(json.dumps(
            {"id": mid, "filename": "x.png"}), encoding="utf-8")

    async def run():
        async with AsyncSessionLocal() as db:
            for i in range(5):
                out = await mo.claim_media_sidecar(
                    db, f"{i:012x}", "owner1")
                assert out and out["owner_id"] == "owner1"

    asyncio.run(run())
    assert len(mo._claim_locks) == 0, mo._claim_locks


# ------------------------------------------------------- undo / list_files

def test_undo_restore_hashes_streaming_off_loop(tmp_path, monkeypatch):
    from backend.undo_journal import _restore_file

    root = tmp_path / "ws"
    root.mkdir()
    target = root / "big.txt"
    target.write_text("newer work " * 1000, encoding="utf-8")
    import hashlib
    payload = {
        "path": str(target), "root": str(root), "existed": True,
        "previous_content": "old",
        "after_sha256": hashlib.sha256(
            target.read_bytes()).hexdigest(),
    }
    from unittest.mock import AsyncMock, MagicMock
    grants = MagicMock()
    grants.scalars.return_value.all.return_value = []
    db = AsyncMock()
    db.execute.return_value = grants
    out = asyncio.run(_restore_file(db, "u1", payload))
    assert "back to its previous text" in out
    assert target.read_text(encoding="utf-8") == "old"
    # Source pin: no whole-file read_text on the restore path.
    src = (_ROOT / "mainfiles/backend/undo_journal.py").read_text(encoding="utf-8")
    restore_src = src[src.index("def _restore_file_sync"):]
    restore_src = restore_src[:restore_src.index(
        "\nasync def _restore_telling", 10)]
    assert ".read_text(" not in restore_src
    assert "to_thread" in restore_src


def test_list_files_runs_off_loop(tmp_path, monkeypatch):
    from backend.tools import builtin

    for i in range(5):
        (tmp_path / f"f{i}.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(builtin, "_get_workspace_root", lambda: tmp_path)
    main_ident = threading.get_ident()
    seen = {}
    real_glob = Path.glob

    def spy_glob(self, pattern):
        seen["glob"] = threading.get_ident()
        return real_glob(self, pattern)

    monkeypatch.setattr(Path, "glob", spy_glob)
    out = asyncio.run(builtin.list_files_handler(".", "*"))
    assert len(out["files"]) == 5
    assert seen["glob"] != main_ident


# ------------------------------------------------------------ code graph

def test_code_graph_registries_are_bounded(tmp_path):
    from backend import code_graph as cg

    saved_state = dict(cg._BUILD_STATE)
    saved_threads = dict(cg._BUILD_THREADS)
    saved_locks = dict(cg._ASYNC_BUILD_LOCKS)
    try:
        cg._BUILD_STATE.clear()
        cg._BUILD_THREADS.clear()
        for i in range(80):
            root = tmp_path / f"r{i}"
            root.mkdir()
            (root / "a.py").write_text("x = 1\n", encoding="utf-8")
            cg.request_background_build(root, max_files=10)
        # Finished builds' state/threads are pruned to a bound.
        import time
        deadline = time.time() + 30
        while time.time() < deadline and (
                len(cg._BUILD_STATE) > 40 or len(cg._BUILD_THREADS) > 40):
            time.sleep(0.1)
        assert len(cg._BUILD_STATE) <= 40, len(cg._BUILD_STATE)
        assert len(cg._BUILD_THREADS) <= 40, len(cg._BUILD_THREADS)

        async def cold():
            root = tmp_path / "cold"
            root.mkdir(exist_ok=True)
            (root / "b.py").write_text("y = 2\n", encoding="utf-8")
            graph, _warn = await cg.ensure_fresh_graph_async(root)
            return graph

        asyncio.run(cold())
        assert len(cg._ASYNC_BUILD_LOCKS) <= len(saved_locks), \
            cg._ASYNC_BUILD_LOCKS.keys()
    finally:
        cg._BUILD_STATE.clear()
        cg._BUILD_STATE.update(saved_state)
        cg._BUILD_THREADS.clear()
        cg._BUILD_THREADS.update(saved_threads)
        cg._ASYNC_BUILD_LOCKS.clear()
        cg._ASYNC_BUILD_LOCKS.update(saved_locks)


# ------------------------------------------------------------ first load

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


def test_first_load_excludes_download_helpers():
    """downloads.js (~1.25 KB gz) was eager via markdown.js though
    only the Download code/CSV buttons use it; it now dynamic-
    imports on click. Budget 455,000 unchanged."""
    files = _first_load_files()
    assert "downloads.js" not in {p.name for p in files}
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # Merged round-11 measured 448,374; later features landed
    # within the durable 455,000 budget (452,866 at P51B94-G).
    # Pin the budget invariant, as P51B89-A/P51B93-G did.
    assert source_gz <= 455_000, source_gz
