"""FIX27-B hunt — backend speed/performance/memory.

6 defect groups fixed:

1. track-changes review used raw difflib (super-quadratic on a
   fully-rewritten document inside its own 1,500-line cap:
   400 all-changed lines ~4.9 s, 1,500 extrapolated minutes) on
   the event loop. Now line_diff patience-bounded + threadpool.
2. Hunk review read+diffed every snapshotted file on the event
   loop per run-detail load, materialised a dict per line of a
   huge hunk (200 shown), built every hunk (50 shown) and hashed
   each hunk id twice. Now off-loop, capped, early-stopping.
3. Undo chat restore: db.get + ORM insert per message
   (2,000 messages = 3,992 queries). Now batched IN + bulk insert.
4. Telling ack-all/escalate: one conditional UPDATE per row, then
   the flush re-wrote every row (500 tellings = 1,001 queries).
   Now batched conditional UPDATE ... RETURNING, committed-value
   sync, FIX26 importance/escalation guards preserved.
5. Background-turn reconcile (3 s poll): one UPDATE per stale
   turn (500 = 501 queries). Now batched conditional UPDATE.
6. Code-graph explain/resolve scanned symbols/edges twice per
   call on the event loop; read_file read on the loop. One-pass
   scans + threadpool.
"""
from __future__ import annotations

import asyncio
import threading
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


def _db():
    """(maker, counter) on a fresh in-memory DB with query counting."""
    import backend.models  # noqa: F401 — register tables
    import backend.telling_models  # noqa: F401
    from backend.database import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    counter = {"n": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context,  # noqa: PLR0917 — SQLAlchemy event signature
               executemany):
        counter["n"] += 1

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    maker = async_sessionmaker(engine, class_=AsyncSession,
                               expire_on_commit=False)
    return maker, counter


# ------------------------------------------------- 1 track changes
def test_track_changes_fully_rewritten_doc_is_fast_and_exact():
    from backend.track_changes import apply_decisions, review_changes

    old = "".join(f"a{i}\n" for i in range(1500))
    new = "".join(f"b{i}\n" for i in range(1500))
    started = time.perf_counter()
    result = review_changes(old, new)
    elapsed = time.perf_counter() - started
    assert elapsed < 2.0  # was minutes-scale difflib
    assert result["counts"] == {"added": 0, "removed": 0,
                                "changed": 1, "total": 1}
    out, kept, undone = apply_decisions(old, new, {0: "undo"})
    assert out == old and (kept, undone) == (0, 1)
    out, kept, undone = apply_decisions(old, new, {})
    assert out == new and (kept, undone) == (1, 0)


def test_track_changes_small_doc_unchanged_and_segments_rebuild():
    from backend.track_changes import review_changes, word_segments

    result = review_changes("one\ntwo\nthree\n", "one\nTWO\nthree\n")
    assert result["counts"]["total"] == 1
    change = result["changes"][0]
    assert change["old_text"] == "two"
    assert change["new_text"] == "TWO"
    segments = word_segments("the quick brown fox",
                             "the slow brown fox jumps")
    assert "".join(s["text"] for s in segments
                   if s["kind"] != "added") == "the quick brown fox"
    assert "".join(s["text"] for s in segments
                   if s["kind"] != "removed") == \
        "the slow brown fox jumps"


# ------------------------------------------------- 2 hunk review
def test_hunk_lines_capped_without_materialising_all():
    from backend.hunk_review import compute_hunks

    old = "\n".join(f"old {i}" for i in range(5000))
    new = "\n".join(f"new {i}" for i in range(5000))
    hunks = compute_hunks(old, new, "big.py")
    assert len(hunks) == 1
    assert len(hunks[0]["lines"]) == 200
    assert hunks[0]["lines_truncated"] is True
    assert hunks[0]["lines"][0] == {"type": "del", "text": "old 0"}
    small = compute_hunks("a\nb\nc\n", "a\nB\nc\n", "s.txt")
    assert [(ln["type"], ln["text"]) for ln in small[0]["lines"]] == [
        ("context", "a"), ("del", "b"), ("add", "B"),
        ("context", "c")]


def test_hunk_max_hunks_and_reject_early_stop_exact():
    from backend.hunk_review import compute_hunks, reject_hunk_text

    old_lines = [f"line {i}" for i in range(4000)]
    new_lines = list(old_lines)
    for i in range(0, 4000, 10):
        new_lines[i] = f"changed {i}"
    old, new = "\n".join(old_lines), "\n".join(new_lines)
    capped = compute_hunks(old, new, "many.py", max_hunks=51)
    full = compute_hunks(old, new, "many.py")
    assert len(capped) == 51 and len(full) == 400
    assert [h["id"] for h in capped] == [h["id"] for h in full[:51]]
    out = reject_hunk_text(old, new, "many.py", full[0]["id"])
    assert out.splitlines()[0] == "line 0"
    assert out.splitlines()[10] == "changed 10"


def test_list_run_hunks_runs_off_event_loop(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from backend import hunk_review

    (tmp_path / "a.txt").write_text("hello\nworld\n", encoding="utf-8")
    row = SimpleNamespace(path="a.txt", too_large=False, existed=True,
                          content=b"hello\nthere\n")

    class FakeResult:
        def scalars(self):
            return SimpleNamespace(all=lambda: [row])

    class FakeDB:
        async def execute(self, _stmt):
            return FakeResult()

    seen = {}
    original = hunk_review._file_state

    def recording_file_state(r, root):
        seen["thread"] = threading.get_ident()
        return original(r, root)

    monkeypatch.setattr(hunk_review, "_file_state",
                        recording_file_state)
    out = asyncio.run(hunk_review.list_run_hunks(
        FakeDB(), run_id="r1", user_id="u1", workspace_root=tmp_path))
    assert seen["thread"] != threading.get_ident()
    assert out[0]["state"] == "ok" and len(out[0]["hunks"]) == 1


# ------------------------------------------------- 3 undo restore
def test_undo_restore_chat_batched_queries():
    from backend import models
    from backend.undo_journal import _restore_chat

    maker, counter = _db()

    async def go():
        async with maker() as db:
            db.add(models.Chat(id="other", title="x", model="m"))
            for i in range(5):
                db.add(models.Message(id=f"m{i}", chat_id="other",
                                      role="user", content="hi"))
            await db.commit()
            messages = [{"id": f"m{i}", "role": "user",
                         "content": f"msg {i}"} for i in range(1200)]
            messages.append({"id": "m100", "role": "user",
                             "content": "duplicate must be skipped"})
            counter["n"] = 0
            out = await _restore_chat(
                db, "u1", {"chat": {"id": "c1", "title": "T",
                                    "model": "m",
                                    "messages": messages}})
            await db.commit()
            assert "back" in out
            # 1,200 messages: was ~2,400 queries, now a handful.
            assert counter["n"] < 30
            rows = (await db.execute(
                select(models.Message.id, models.Message.content)
                .where(models.Message.chat_id == "c1")
                .order_by(models.Message.created_at,
                          models.Message.id))).all()
            assert len(rows) == 1195  # 5 pre-existing skipped
            assert rows[0].content == "msg 5"

    asyncio.run(go())


# ------------------------------------------------- 4 telling batch
def test_acknowledge_all_batched_no_double_write(monkeypatch):
    from backend import telling
    from backend.telling_models import TellingEvent

    maker, counter = _db()

    async def fake_prefs(_db, _user):
        return telling.validate_prefs(
            {"quiet_start": None, "quiet_end": None}), {}

    monkeypatch.setattr(telling, "load_prefs", fake_prefs)

    async def go():
        async with maker() as db:
            for i in range(500):
                db.add(TellingEvent(
                    id=f"e{i}", user_id="u1", source="job",
                    importance="needs-you", status="pending",
                    title="t", body="b", dedupe_key=f"d{i}"))
            db.add(TellingEvent(
                id="keep", user_id="u1", source="job",
                importance="urgent", status="pending", title="t",
                body="b", dedupe_key="keep"))
            await db.commit()
            counter["n"] = 0
            count = await telling.acknowledge_all(
                db, user_id="u1", importance="needs-you")
            await db.commit()
            assert count == 500
            assert counter["n"] < 20  # was 1,001
            statuses = (await db.execute(
                select(TellingEvent.status, TellingEvent.id))).all()
            by_id = {row.id: row.status for row in statuses}
            assert by_id["keep"] == "pending"
            assert by_id["e0"] == "acknowledged"

    asyncio.run(go())


def test_escalate_due_batched_and_once_only():
    from backend import telling
    from backend.telling_models import TellingEvent

    maker, counter = _db()
    old = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=2)

    async def go():
        async with maker() as db:
            for i in range(500):
                db.add(TellingEvent(
                    id=f"x{i}", user_id="u1", source="job",
                    importance="urgent", status="pending", title="t",
                    body="b", dedupe_key=f"y{i}", created_at=old,
                    deliver_after=old))
            await db.commit()
            prefs = telling.validate_prefs(
                {"quiet_start": None, "quiet_end": None})
            counter["n"] = 0
            won = await telling.escalate_due(
                db, user_id="u1", prefs=prefs)
            await db.commit()
            assert len(won) == 500
            assert counter["n"] < 20  # was 1,001
            assert all(e.repeat_count == 2 for e in won)
            assert await telling.escalate_due(
                db, user_id="u1", prefs=prefs) == []

    asyncio.run(go())


# ------------------------------------------------- 5 reconcile
def test_reconcile_background_turns_batched(monkeypatch):
    from backend import chat_depth, models

    maker, counter = _db()
    pumped = []
    monkeypatch.setattr(chat_depth, "schedule_pump", pumped.append)

    async def go():
        async with maker() as db:
            for i in range(500):
                db.add(models.BackgroundTurn(
                    id=f"t{i}", user_id="u1", chat_id="c1",
                    status="running", content="x"))
            db.add(models.BackgroundTurn(
                id="q1", user_id="u1", chat_id="c2", status="queued",
                content="x"))
            await db.commit()
            counter["n"] = 0
            out = await chat_depth.reconcile_background_turns(db, "u1")
            assert out == {"interrupted": 500, "resumed_chats": 1}
            assert counter["n"] < 20  # was 501
            assert pumped == ["c2"]

    asyncio.run(go())


# ------------------------------------------------- 6 code graph/tools
def test_code_graph_explain_and_resolve_exact():
    from backend.code_graph import explain, resolve_symbol

    graph = {
        "symbols": {
            "a.f": {"qualname": "a.f", "name": "f"},
            "b.f": {"qualname": "b.f", "name": "f"},
            "a.g": {"qualname": "a.g", "name": "g"},
        },
        "edges": [
            {"from": "a.g", "to": "a.f", "type": "calls"},
            {"from": "a.f", "to": "a.g", "type": "calls"},
            {"from": "a.f", "to": "a.g", "type": "contains"},
        ],
    }
    assert resolve_symbol("f", graph) == (None, ["a.f", "b.f"])
    assert resolve_symbol("a.f", graph) == ("a.f", None)
    out = explain("a.f", graph)
    assert out["called_by"] == ["a.g"] and out["call_count"] == 1
    assert out["calls"] == ["a.g"] and out["call_out_count"] == 1


def test_read_file_and_code_map_run_off_event_loop(tmp_path,
                                                   monkeypatch):
    from backend import code_graph
    from backend.tools import builtin

    (tmp_path / "note.txt").write_text("hello", encoding="utf-8")
    seen = {}
    original_root = builtin._get_workspace_root

    def recording_root():
        seen.setdefault("threads", set()).add(threading.get_ident())
        return tmp_path

    monkeypatch.setattr(builtin, "_get_workspace_root", recording_root)
    out = asyncio.run(builtin.read_file_handler("note.txt"))
    assert out["content"] == "hello"
    assert threading.get_ident() not in seen["threads"]
    monkeypatch.setattr(builtin, "_get_workspace_root", original_root)

    graph = {"symbols": {"a.f": {"qualname": "a.f", "name": "f"}},
             "edges": []}

    async def fake_graph():
        return graph, None

    def recording_explain(target, g):
        seen["explain_thread"] = threading.get_ident()
        return {"symbol": target}

    monkeypatch.setattr(code_graph, "ensure_fresh_graph_async",
                        fake_graph)
    monkeypatch.setattr(code_graph, "explain", recording_explain)
    out = asyncio.run(builtin.code_map_handler("explain", "a.f"))
    assert out == {"symbol": "a.f"}
    assert seen["explain_thread"] != threading.get_ident()
