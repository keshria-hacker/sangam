"""FIX29-B hunt — backend speed/performance/memory.

8 defect groups fixed:

1. Notification reconcile hauled every terminal workflow run
   (error text included) + every dedup key, and every automation +
   two distinct-id scans, into Python to find the few missing.
   Anti-joins in SQL now; only missing rows return, error capped
   at the 500 chars the body uses, counts exact.
2. Ledger proposal mining ran decision_out over full entities —
   detail_json JSON-parsed + reason hauled for every decision
   ever — to read gate/confidence/acted/outcome. Light columns
   (the calibration precedent).
3. Undo list hydrated full entities, hauling payload_json
   snapshots entry_out never shows. Light columns.
4. Team roster export hydrated full agents (system_prompt) to
   carry id + name. Light columns.
5. Poster file resolver hydrated full UploadedFile rows
   (extracted_text) for id/filename/stored_path/extension, and
   resolved/stat'd each path on the event loop. Light columns +
   path checks join the threadpool read pass.
6. Learnings file IO ran synchronously on the event loop in every
   route, twice per concise-style chat turn, and list_overrides
   re-read every override file a second time. Threadpool hops,
   one chat scan, override fields carried from the first read.
7. Typed-decision photo-vs-record re-encoded 2 x 10 MB images to
   base64 on the loop (decode already hopped); voice-ask audio
   encode likewise. Large encodes hop threads.
8. Auth session lookup hydrated the AuthSession entity on every
   authenticated request and discarded it. User only.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

NOW = datetime(2026, 12, 19, tzinfo=UTC)
USER = SimpleNamespace(id="u1")


def _db():
    import backend.ledger_models  # noqa: F401 — register tables
    import backend.models  # noqa: F401
    import backend.night_models  # noqa: F401
    import backend.security_models  # noqa: F401
    import backend.telling_models  # noqa: F401
    import backend.undo_journal_models  # noqa: F401
    from backend.database import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    seen = {"n": 0, "statements": []}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context,  # noqa: PLR0917
               executemany):
        seen["n"] += 1
        seen["statements"].append(statement)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    maker = async_sessionmaker(engine, class_=AsyncSession,
                               expire_on_commit=False)
    seen["n"] = 0
    seen["statements"].clear()
    return maker, seen


def _reset(seen):
    seen["n"] = 0
    seen["statements"].clear()


def _selects(seen, table):
    return [s for s in seen["statements"]
            if s.lstrip().upper().startswith("SELECT") and table in s]


# ------------------------------------------------- 1 reconcile anti-join
def test_reconcile_backfills_only_missing_counts_exact():
    from backend.models import Automation, AutomationRun, Notification, WorkflowRun
    from backend.notifications import reconcile_scheduled_notifications

    maker, seen = _db()

    async def run():
        async with maker() as db:
            # missing (failed, long error), present, non-terminal,
            # another account's missing run
            db.add(WorkflowRun(id="r-miss", workflow_id="w1", user_id="u1",
                               status="failed", error="e" * 900))
            db.add(WorkflowRun(id="r-ok", workflow_id="w1", user_id="u1",
                               status="succeeded", error=""))
            db.add(Notification(id="n1", user_id="u1",
                                dedup_key="workflow:w1:r-ok",
                                kind="workflow_completed", title="t",
                                body="b", source_type="workflow",
                                source_id="w1"))
            db.add(WorkflowRun(id="r-live", workflow_id="w1", user_id="u1",
                               status="running", error=""))
            db.add(WorkflowRun(id="r-other", workflow_id="w1", user_id="u2",
                               status="failed", error="x"))
            # automations: missing, noted, recorded-run, never ran
            db.add(Automation(id="a-miss", user_id="u1", name="Miss",
                              trigger="daily", action="chat",
                              last_run=NOW))
            db.add(Automation(id="a-noted", user_id="u1", name="Noted",
                              trigger="daily", action="chat",
                              last_run=NOW))
            db.add(Notification(id="n2", user_id="u1", dedup_key="k2",
                                kind="automation_completed", title="t",
                                body="b", source_type="automation",
                                source_id="a-noted"))
            db.add(Automation(id="a-ran", user_id="u1", name="Ran",
                              trigger="daily", action="chat",
                              last_run=NOW))
            db.add(AutomationRun(id="ar1", automation_id="a-ran",
                                 user_id="u1", status="succeeded"))
            db.add(Automation(id="a-never", user_id="u1", name="Never",
                              trigger="daily", action="chat",
                              last_run=None))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            first = await reconcile_scheduled_notifications(db, "u1")
        # 2 terminal runs (1 missing) + 4 automations (1 missing)
        assert first == {"backfilled": 2, "skipped": 4}
        run_selects = _selects(seen, "workflow_runs")
        assert run_selects and all(
            "substr(workflow_runs.error" in s or "count(" in s
            for s in run_selects)
        async with maker() as db:
            notes = (await db.execute(select(Notification).where(
                Notification.user_id == "u1"))).scalars().all()
            by_key = {n.dedup_key: n for n in notes}
            assert "workflow:w1:r-miss" in by_key
            # Plain body; the raw stored error never leaks
            # into the notification (counts above unchanged).
            assert by_key["workflow:w1:r-miss"].body == (
                "The scheduled workflow run failed. Open the run "
                "to see what happened, then try again. This note "
                "was added later, because the run finished before "
                "notifications were kept, or its first "
                "notification was lost.")
            assert "eee" not in by_key["workflow:w1:r-miss"].body
            assert any(k.startswith("automation-backfill:a-miss")
                       or "a-miss" in k for k in by_key)
            second = await reconcile_scheduled_notifications(db, "u1")
        assert second == {"backfilled": 0, "skipped": 6}

    asyncio.run(run())


# ------------------------------------------------- 2 ledger mine light
def test_ledger_mine_light_columns_same_proposals():
    from backend.api_routes.ledger_routes import mine
    from backend.ledgers import AbstentionDecision

    maker, seen = _db()

    async def run():
        async with maker() as db:
            for i in range(5):
                db.add(AbstentionDecision(
                    id=f"d{i}", user_id="u1", gate="rag", confidence=0.9,
                    threshold=0.5, acted=True, reason="r" * 500,
                    detail_json=json.dumps({"x": "y" * 2000}),
                    outcome="incorrect"))
            db.add(AbstentionDecision(
                id="d-ok", user_id="u1", gate="rag", confidence=0.99,
                threshold=0.5, acted=True, reason="",
                detail_json="{}", outcome="correct"))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await mine(db=db, user=USER)
        assert len(out["proposals"]) == 1
        assert out["proposals"][0]["title"].startswith("Raise the rag")
        for stmt in _selects(seen, "abstention_decisions"):
            assert "detail_json" not in stmt
            assert "reason" not in stmt

    asyncio.run(run())


# ------------------------------------------------- 3 undo list light
def test_undo_list_never_selects_payload():
    from backend.undo_journal import list_entries
    from backend.undo_journal_models import UndoJournalEntry

    maker, seen = _db()

    async def run():
        async with maker() as db:
            for i in range(3):
                db.add(UndoJournalEntry(
                    id=f"u{i}", user_id="u1", action="delete_note",
                    surface="notes", label=f"L{i}",
                    inverse_kind="note_delete",
                    payload_json=json.dumps({"body": "z" * 5000}),
                    status="pending" if i else "undone",
                    created_at=NOW + timedelta(minutes=i),
                    undone_at=NOW if i == 0 else None))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            entries = await list_entries(db, "u1", limit=50)
        assert [e["label"] for e in entries] == ["L2", "L1"]
        assert all("payload" not in e for e in entries)
        for stmt in _selects(seen, "undo_journal"):
            assert "payload_json" not in stmt

    asyncio.run(run())


# ------------------------------------------------- 4 team export light
def test_team_export_light_columns_same_roster():
    from backend.api_routes.agent_templates_routes import ExportIn, export_team_roster
    from backend.models import CustomAgent

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(CustomAgent(id="a1", user_id="u1", name="Beta",
                               system_prompt="p" * 5000,
                               tool_names="[]", skill_names="[]"))
            db.add(CustomAgent(id="a2", user_id="u1", name="Alpha",
                               system_prompt="p" * 5000,
                               tool_names="[]", skill_names="[]"))
            db.add(CustomAgent(id="a3", user_id="u2", name="Other",
                               system_prompt="p",
                               tool_names="[]", skill_names="[]"))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await export_team_roster(
                ExportIn(), db=db, current_user=USER)
            subset = await export_team_roster(
                ExportIn(agent_ids=["a1"]), db=db, current_user=USER)
        assert [a["name"] for a in out["agents"]] == ["Alpha", "Beta"]
        assert [a["name"] for a in subset["agents"]] == ["Beta"]
        for stmt in _selects(seen, "custom_agents"):
            assert "system_prompt" not in stmt

    asyncio.run(run())


# ------------------------------------------------- 5 poster resolver
def test_poster_resolver_light_columns(tmp_path, monkeypatch):
    from backend.api_routes import files_routes
    from backend.api_routes.posters_routes import _file_resolver
    from backend.models import UploadedFile

    maker, seen = _db()
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    stored = upload_dir / "abcdef123456_pic.png"
    stored.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 100)
    monkeypatch.setattr(files_routes.settings, "UPLOAD_DIR", upload_dir)
    design = {"layers": [{"type": "image", "name": "pic",
                          "source": {"kind": "file", "file_id": "f1"}}]}

    async def run():
        async with maker() as db:
            db.add(UploadedFile(
                id="f1", owner_id="u1", filename="pic.png",
                stored_path=str(stored), extension="png",
                extracted_text="t" * 100_000))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            resolver = await _file_resolver(db, "u1", design)
        data, mime = resolver(design["layers"][0])
        assert mime == "image/png" and data.startswith(b"\x89PNG")
        for stmt in _selects(seen, "uploaded_files"):
            assert "extracted_text" not in stmt

    asyncio.run(run())


# ------------------------------------------------- 6 learnings
def test_learnings_overrides_single_read_and_routes_off_loop(
        tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_LEARNINGS_DIR", str(tmp_path / "learnings"))
    from backend import learnings as lib
    from backend.api_routes import learnings_routes

    saved = lib.save_learning("Use tabs", "Always tabs.", scope="personal",
                              scope_id="u1", decided_by="u1")
    lib.record_override(saved["filename"], "run1", "changed", "why",
                        user_id="u1")
    overrides = lib.list_overrides(user_id="u1")
    assert len(overrides) == 1
    assert overrides[0]["learning_id"] == saved["filename"]
    assert overrides[0]["run_id"] == "run1"
    assert overrides[0]["change_summary"] == "changed"
    assert "_override" not in overrides[0]
    rows = lib.list_learnings(user_id="u1")
    assert len(rows) == 1 and "_override" not in rows[0]
    assert lib.list_overrides(run_id="nope", user_id="u1") == []

    # route hops threads: record the thread the lib call runs on
    main_thread = threading.get_ident()
    seen_threads = []
    real = lib.list_learnings

    def spy(*args, **kwargs):
        seen_threads.append(threading.get_ident())
        return real(*args, **kwargs)

    monkeypatch.setattr(learnings_routes.lib, "list_learnings", spy)
    out = asyncio.run(learnings_routes.list_learnings_endpoint(
        user=USER))
    assert len(out["learnings"]) == 1
    assert seen_threads and seen_threads[0] != main_thread


# ------------------------------------------------- 7 b64 encode off loop
def test_typed_decision_image_parts_large_off_loop(monkeypatch):
    from backend.api_routes import typed_decisions_routes as routes

    main_thread = threading.get_ident()
    seen_threads = []
    real = routes._image_part

    def spy(raw):
        seen_threads.append(threading.get_ident())
        return real(raw)

    monkeypatch.setattr(routes, "_image_part", spy)
    reference = b"\x89PNG\r\n\x1a\n" + b"x" * 300_000
    target = b"\xff\xd8\xff" + b"y" * 300_000
    parts = asyncio.run(routes._image_parts_async(reference, target))
    assert [p["mime"] for p in parts] == ["image/png", "image/jpeg"]
    assert parts[0]["data_b64"] == real(reference)["data_b64"]
    assert seen_threads and all(t != main_thread for t in seen_threads[:2])


# ------------------------------------------------- 8 auth user only
def test_auth_session_lookup_hydrates_user_only():
    from backend.auth import get_current_user
    from backend.models import AuthSession, User

    maker, seen = _db()
    request = SimpleNamespace(
        cookies={}, headers={}, method="GET",
        state=SimpleNamespace(),
        url=SimpleNamespace(path="/api/chats"))

    async def run():
        async with maker() as db:
            db.add(User(id="u1", username="alice",
                        password_salt="s" * 32, password_hash="h" * 64))
            db.add(AuthSession(
                id="sess1", user_id="u1",
                token_hash=hashlib.sha256(b"tok").hexdigest(),
                # Wall-clock expiry: get_current_user compares to
                # real now, so fixed NOW was a time bomb (expired
                # 2026-12-20, failed every run after).
                expires_at=datetime.now(UTC) + timedelta(days=1)))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            user = await get_current_user(request, "Bearer tok", db)
        assert user.username == "alice"
        assert request.state.auth_kind == "session"
        selects = _selects(seen, "auth_sessions")
        assert selects
        for stmt in selects:
            assert "auth_sessions.id" not in stmt
            assert "auth_sessions.created_at" not in stmt

    asyncio.run(run())
