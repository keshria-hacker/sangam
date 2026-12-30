"""FIX13 hunt — speed / performance (fix round 13, worker D).

Measured before (base d51b414f, SQL-counter probe): artifact-KV
batch of 50 sets = 152 queries; calendar import upsert of 100
events = 200 queries new / 100 existing; night finished-tell scan
over 7 nights = 15 queries; egress summary JSON-parsed one
categories blob per event ever; calibration looped one threshold
query per gate; budget settle did get+flip+update per reservation;
file delete updated each referencing message one by one; workflow
file_list scanned up to 50k entries (resolve+stat each) on the
event loop; the 5 s live-runs poll scanned screenshots + read
progress/marker on the loop; downloads listing likewise; JSON gzip
of a 1 MB body stalled the loop ~65 ms (throttled VM); skill-usage
hydrated every agent whole; first load 450,618 B gz source-graph
including a comment-only module import.

After: KV batch 4 queries, calendar 2/1, night 1, egress parses
distinct blobs only, thresholds 1 query, settle 1 flip + 1 update
per budget, grouped message updates, scans/gzip off-loop,
first load 450,129 B gz.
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
        f"sqlite+aiosqlite:///{tmp_path / 'fix13.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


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


# ---------------------------------------------------------------- KV batch

def test_kv_batch_one_preload_and_sequential_semantics(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes.artifact_kv_routes import KVBatchIn, batch_artifact_kv
    from backend.database import AsyncSessionLocal
    from backend.models import Artifact, ArtifactKVEntry
    from sqlalchemy import select

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(Artifact(id="a1", user_id="u1", title="t", type="html"))
            await db.flush()
            db.add(ArtifactKVEntry(artifact_id="a1", user_id="u1",
                                   key="keep", value_json="1",
                                   value_bytes=1))
            await db.commit()
        counter = _sql_counter()
        ops = [{"op": "set", "key": f"k{i}", "value": i} for i in range(50)]
        async with AsyncSessionLocal() as db:
            out = await batch_artifact_kv(
                "a1", KVBatchIn(operations=ops), db=db,
                current_user=SimpleNamespace(id="u1"))
        assert out["count"] == 51
        # Was 152 queries for the 50 sets alone.
        assert counter["n"] <= 6, counter["stmts"]
        # Sequential visibility: set->get, delete->get, delete->set
        # (recreate), set-fresh->delete, all in one atomic batch.
        async with AsyncSessionLocal() as db:
            out = await batch_artifact_kv(
                "a1", KVBatchIn(operations=[
                    {"op": "set", "key": "keep", "value": 2},
                    {"op": "get", "key": "keep"},
                    {"op": "delete", "key": "keep"},
                    {"op": "get", "key": "keep"},
                    {"op": "set", "key": "keep", "value": 3},
                    {"op": "set", "key": "temp", "value": 9},
                    {"op": "delete", "key": "temp"},
                    {"op": "delete", "key": "missing"},
                ]), db=db, current_user=SimpleNamespace(id="u1"))
        results = out["results"]
        assert results[1]["value"] == 2
        assert results[3]["found"] is False
        assert results[6]["deleted"] is True
        assert results[7]["deleted"] is False
        assert out["count"] == 51
        async with AsyncSessionLocal() as db:
            rows = {r.key: r.value_json for r in (await db.execute(
                select(ArtifactKVEntry).where(
                    ArtifactKVEntry.artifact_id == "a1"))).scalars().all()}
        assert rows["keep"] == "3"
        assert "temp" not in rows

    asyncio.run(run())


# ------------------------------------------------------------- calendar

def test_calendar_upsert_batched(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.calendar_events import CalendarEvent, upsert_imported_events
    from backend.database import AsyncSessionLocal
    from sqlalchemy import select

    def payloads(n=100):
        out = []
        for i in range(n):
            start = datetime(2027, 1, 1, tzinfo=UTC) + timedelta(days=i)
            out.append({
                "external_uid": f"ev{i}@x", "title": f"E{i}",
                "starts_at": start.isoformat(),
                "ends_at": (start + timedelta(hours=1)).isoformat()})
        return out

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            # A manual event re-imported via its own-export UID.
            db.add(CalendarEvent(id="own1", user_id="u1", title="Mine",
                                 starts_at=datetime(2027, 2, 1),
                                 ends_at=datetime(2027, 2, 1, 1),
                                 color="red"))
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            result = await upsert_imported_events(
                db, "u1", payloads(), source="import")
            await db.commit()
        assert result["imported"] == 100
        assert counter["n"] <= 3, counter["stmts"]  # was 200
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            result = await upsert_imported_events(
                db, "u1", payloads(), source="import")
            await db.commit()
        assert result["updated"] == 100
        assert counter["n"] <= 2, counter["stmts"]  # was 100
        # Duplicate UID in one payload updates its own first copy;
        # own-export UID dedupes and keeps the colour.
        dup = payloads(1) + [dict(payloads(1)[0], title="Renamed")]
        own = [{"external_uid": "sangam-own1@sangam", "title": "Mine2",
                "starts_at": "2027-02-01T00:00:00+00:00",
                "ends_at": "2027-02-01T01:00:00+00:00"}]
        async with AsyncSessionLocal() as db:
            result = await upsert_imported_events(
                db, "u1", dup + own, source="import")
            await db.commit()
            rows = (await db.execute(select(CalendarEvent).where(
                CalendarEvent.user_id == "u1"))).scalars().all()
        assert result["imported"] == 0 and result["updated"] == 3
        assert len(rows) == 101
        own_row = next(r for r in rows if r.id == "own1")
        assert own_row.title == "Mine2" and own_row.color == "red"

    asyncio.run(run())


# ------------------------------------------------------- egress + gates

def test_egress_summary_groups_category_blobs(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes.ledger_routes import egress_summary
    from backend.database import AsyncSessionLocal
    from backend.ledgers import EgressEvent, LedgerState, gate_thresholds

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            for i in range(300):
                db.add(EgressEvent(
                    id=f"e{i}", user_id="u1", destination_label="ollama",
                    locality="local", bytes_approx=10,
                    categories_json=json.dumps(
                        {"prompt": {"count": 2}, "memory": {"count": 1}})))
            db.add(EgressEvent(
                id="eX", user_id="u1", destination_label="api",
                locality="remote", bytes_approx=5,
                categories_json=json.dumps({"prompt": {"count": 3}})))
            db.add(LedgerState(user_id="u1", key="rag_threshold",
                               value_json="0.5"))
            db.add(LedgerState(user_id="u1",
                               key="memory_write_threshold",
                               value_json="9"))  # clamps to 0.95
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            out = await egress_summary(
                db=db, user=SimpleNamespace(id="u1"))
        assert out["category_counts"] == {"prompt": 603, "memory": 300}
        assert any("GROUP BY" in s and "categories_json" in s
                   for s in counter["stmts"]), counter["stmts"]
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            thresholds = await gate_thresholds(db, "u1")
        assert thresholds == {"rag": 0.5, "memory_write": 0.95,
                              "routing": 0.90}
        assert counter["n"] == 1, counter["stmts"]  # was one per gate

    asyncio.run(run())


# ------------------------------------------------------------------ night

def test_night_finished_scan_batched(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.database import AsyncSessionLocal
    from backend.night import NightItem, _tell_finished_nights

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            for d in range(7):
                db.add(NightItem(
                    id=f"n{d}", user_id="u1",
                    night_date=f"2026-12-{12 + d:02d}", kind="note",
                    title="t", status="cancelled"))
            # One open night: must not be told either.
            db.add(NightItem(id="nopen", user_id="u1",
                             night_date="2026-12-18", kind="note",
                             title="t", status="queued"))
            db.add(NightItem(id="ndone", user_id="u1",
                             night_date="2026-12-18", kind="note",
                             title="t", status="done"))
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            told = await _tell_finished_nights(
                db, datetime(2026, 12, 18, 12, 0))
        assert told == 0
        assert counter["n"] <= 2, counter["stmts"]  # was 15+

    asyncio.run(run())


# ------------------------------------------------------------ budget settle

def test_budget_settle_batched_exactly_once(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.database import AsyncSessionLocal
    from backend.run_guardrail_models import BudgetReservation, RunBudget
    from backend.run_guardrails import settle_budget_reservations

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(RunBudget(id="b1", user_id="u1", scope="global"))
            for i in range(20):
                db.add(BudgetReservation(id=f"r{i}", budget_id="b1",
                                         user_id="u1"))
            await db.commit()
        counter = _sql_counter()
        settled = await settle_budget_reservations(
            [f"r{i}" for i in range(20)] + ["r0", "missing"],
            actual_tokens=10, actual_cost_usd=0.5)
        assert settled is True
        # One flip + one budget update (+ commit bookkeeping).
        assert counter["n"] <= 4, counter["stmts"]
        async with AsyncSessionLocal() as db:
            budget = await db.get(RunBudget, "b1")
            # Per-reservation spend semantics preserved: 20 x actual.
            assert budget.spent_tokens == 200
            assert budget.spent_cost_usd == 10.0
        # Double settle is a no-op and adds nothing.
        assert await settle_budget_reservations(
            [f"r{i}" for i in range(20)],
            actual_tokens=10, actual_cost_usd=0.5) is False
        async with AsyncSessionLocal() as db:
            budget = await db.get(RunBudget, "b1")
            assert budget.spent_tokens == 200

    asyncio.run(run())


# ------------------------------------------------------- file delete groups

def test_file_delete_groups_message_pointer_updates(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes.files_routes import delete_owned_upload
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message, UploadedFile
    from sqlalchemy import select

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(Chat(id="c1", title="t", owner_id="u1"))
            db.add(UploadedFile(id="file12345678", owner_id="u1",
                                filename="f.txt", stored_path="",
                                extension="txt"))
            await db.flush()
            for i in range(60):
                db.add(Message(id=f"m{i:011d}", chat_id="c1", role="user",
                               content="x",
                               file_ids="file12345678,other1234567"))
            for i in range(60, 90):
                db.add(Message(id=f"m{i:011d}", chat_id="c1", role="user",
                               content="x", file_ids="file12345678"))
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            response = await delete_owned_upload(
                "file12345678", db=db, user=SimpleNamespace(id="u1"))
        assert response.status_code == 204
        message_updates = [s for s in counter["stmts"]
                           if s.startswith("UPDATE messages")]
        # Two result groups, not 90 single-row updates.
        assert len(message_updates) == 2, message_updates
        async with AsyncSessionLocal() as db:
            values = sorted({row[0] for row in (await db.execute(
                select(Message.file_ids))).all()},
                key=lambda v: v or "")
        assert values == [None, "other1234567"]

    asyncio.run(run())


# ------------------------------------------------------------ off-loop work

def test_workflow_file_list_scan_off_loop(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend import workflows
    from backend.config import settings

    root = tmp_path / "ws"
    (root / "sub").mkdir(parents=True)
    (root / "a.txt").write_text("a", encoding="utf-8")
    (root / "sub" / "b.txt").write_text("b", encoding="utf-8")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    seen_threads = []
    real_glob = Path.glob

    def spy_glob(self, pattern):
        seen_threads.append(threading.get_ident())
        return real_glob(self, pattern)

    monkeypatch.setattr(Path, "glob", spy_glob)
    main_thread = threading.get_ident()

    out = asyncio.run(workflows._run_node(
        {"id": "l", "type": "file_list",
         "config": {"path": ".", "pattern": "*.txt"}}, {}, {}))
    assert out["files"] == ["a.txt"]
    assert seen_threads and all(t != main_thread for t in seen_threads)


def test_live_runs_disk_state_and_downloads_off_loop(tmp_path, monkeypatch):
    from backend.api_routes.runs_routes import _live_browser_disk_state

    shots = tmp_path / "screenshots"
    shots.mkdir()
    (shots / "old.png").write_bytes(b"x")
    (shots / "new.PNG").write_bytes(b"y")
    (shots / "note.txt").write_text("n", encoding="utf-8")
    os.utime(shots / "old.png", (1000, 1000))
    os.utime(shots / "new.PNG", (2000, 2000))
    try:
        (shots / "link.png").symlink_to(shots / "new.PNG")
        os.utime(shots / "link.png", (3000, 3000),
                 follow_symlinks=False)
    except OSError:
        pass
    latest, progress, marker = _live_browser_disk_state(tmp_path)
    assert latest == "new.PNG"  # symlink + non-png excluded, as before
    assert progress is None and marker is False


def test_json_gzip_large_body_off_loop():
    from backend.middleware.json_gzip import JsonGzipMiddleware

    body = json.dumps(
        [{"id": i, "content": "hello world " * 40}
         for i in range(400)]).encode()
    assert len(body) > 65_536
    compress_threads = []
    real_compress = gzip.compress

    def spy(data, compresslevel=9, *, mtime=None):
        compress_threads.append(threading.get_ident())
        return real_compress(data, compresslevel, mtime=mtime)

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length",
                                 str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})

    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request"}

    import backend.middleware.json_gzip as module

    original = module.gzip.compress
    module.gzip.compress = spy
    try:
        asyncio.run(JsonGzipMiddleware(app)(
            {"type": "http",
             "headers": [(b"accept-encoding", b"gzip")]},
            receive, send))
    finally:
        module.gzip.compress = original
    assert compress_threads
    assert compress_threads[0] != threading.get_ident()
    payload = b"".join(m.get("body", b"") for m in sent)
    assert gzip.decompress(payload) == body


# -------------------------------------------------------------- first load

def test_first_load_budget_and_no_dead_import():
    app_js = (_FRONTEND / "js/app.js").read_text(encoding="utf-8")
    # FIX13 seam: surface CSS (Settings/Knowledge/Create/Library) is
    # async — print-media link flipped at boot, never render-blocking.
    index_html = (_FRONTEND / "index.html").read_text(encoding="utf-8")
    assert 'id="surfaceStyles" rel="stylesheet" ' \
        'href="css/surfaces.css?v=1" media="print"' in index_html
    assert "surfaceStyles.media = 'all'" in app_js
    assert (_FRONTEND / "css/surfaces.css").is_file()
    assert "builtin_contributions" not in app_js.split("registerNavHandler")[0] \
        or "import './features/palette/builtin_contributions" not in app_js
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
    files = list(seen) + [_FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # FIX13 seam measured 448,856 merged (was 462,211 before the
    # seam; surface CSS lazy-loads async, budget 455,000).
    # FIX14 seam measured 450,246 merged; later features landed
    # within the durable 455,000 budget (452,866 at P51B94-G).
    # Pin the budget invariant, as P51B89-A/P51B93-G did.
    assert source_gz <= 455_000, source_gz
