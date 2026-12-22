"""FIX3-CHAT (fix-and-perfect round 3): chat/Jarvis defect fixes.

No new features. Backend behaviour tests for telling/night/undo
races and honesty gaps, static pins for the frontend races (the
FIX2-CHAT style; behaviour probe-verified separately).
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _db(tmp_path, monkeypatch, name="fix3.db"):
    from backend.config import settings
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path / name}")
    reset_engine_for_testing()

    async def _create():
        _register_models()
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    from backend.database import AsyncSessionLocal

    async def _seed():
        from backend.models import User
        async with AsyncSessionLocal() as db:
            db.add(User(id="u1", username="u1", password_salt="00",
                        password_hash="x"))
            await db.commit()

    asyncio.run(_seed())
    return AsyncSessionLocal


NOW = datetime(2026, 12, 18, 12, 0)  # naive UTC, outside default quiet


# --- telling ---------------------------------------------------------------

def test_telling_disabled_or_source_off_never_speaks_or_shows(tmp_path, monkeypatch):
    Session = _db(tmp_path, monkeypatch)

    async def run():
        from backend.telling import digest, tell, validate_prefs

        async with Session() as db:
            prefs = validate_prefs({"quiet_start": None, "quiet_end": None,
                                    "speak_urgent": True})
            await tell(db, user_id="u1", source="job", importance="urgent",
                       title="Job failed", dedupe_key="j1", now=NOW, prefs=prefs)
            await db.commit()
            out = await digest(db, user_id="u1", now=NOW, prefs=prefs, blob={})
            assert out["speak"]["text"]  # baseline: speaks when on
            off = validate_prefs({"enabled": False, "quiet_start": None,
                                  "quiet_end": None, "speak_urgent": True})
            out = await digest(db, user_id="u1", now=NOW, prefs=off, blob={})
            assert out["speak"]["text"] == "" and out["needs_you"] == []
            src_off = validate_prefs({"quiet_start": None, "quiet_end": None,
                                      "speak_urgent": True,
                                      "sources": {"job": False}})
            out = await digest(db, user_id="u1", now=NOW, prefs=src_off, blob={})
            assert out["speak"]["text"] == "" and out["needs_you"] == []

    asyncio.run(run())


def test_telling_stale_reminder_calendar_notification_resolve(tmp_path, monkeypatch):
    Session = _db(tmp_path, monkeypatch)

    async def run():
        from backend.calendar_models import CalendarEvent
        from backend.life_models import LifeEntry
        from backend.models import Notification
        from backend.telling import collect_sources, pending_events, validate_prefs

        prefs = validate_prefs({"quiet_start": None, "quiet_end": None})
        async with Session() as db:
            entry = LifeEntry(user_id="u1", kind="reminder", title="Pay rent",
                              due_at=NOW - timedelta(hours=1), done=False)
            event = CalendarEvent(user_id="u1", title="Dentist",
                                  starts_at=NOW + timedelta(minutes=30),
                                  ends_at=NOW + timedelta(hours=1))
            note = Notification(user_id="u1", kind="workflow_failed",
                                title="WF failed", body="", dedup_key="n1", source_type="workflow", source_id="wf1",
                                read=False, created_at=NOW)
            db.add_all([entry, event, note])
            await db.commit()
            await collect_sources(db, user_id="u1", now=NOW, prefs=prefs)
            await db.commit()
            assert len(await pending_events(db, "u1")) == 3
            # The world moves on: reminder done, event moved to tomorrow,
            # notification read in the inbox. None may keep nagging.
            entry.done = True
            event.starts_at = NOW + timedelta(days=1)
            event.ends_at = NOW + timedelta(days=1, hours=1)
            note.read = True
            await db.commit()
            await collect_sources(db, user_id="u1", now=NOW, prefs=prefs)
            await db.commit()
            assert await pending_events(db, "u1") == []

    asyncio.run(run())


def test_telling_calendar_title_freshens_and_budget_single_row(tmp_path, monkeypatch):
    Session = _db(tmp_path, monkeypatch)

    async def run():
        from backend.calendar_models import CalendarEvent
        from backend.telling import collect_sources, pending_events, tell, validate_prefs

        prefs = validate_prefs({"quiet_start": None, "quiet_end": None})
        async with Session() as db:
            db.add(CalendarEvent(user_id="u1", title="Call",
                                 starts_at=NOW + timedelta(minutes=60),
                                 ends_at=NOW + timedelta(minutes=90)))
            await db.commit()
            await collect_sources(db, user_id="u1", now=NOW, prefs=prefs)
            await db.commit()
            later = NOW + timedelta(minutes=55)
            await collect_sources(db, user_id="u1", now=later, prefs=prefs)
            await db.commit()
            rows = await pending_events(db, "u1")
            assert len(rows) == 1 and "in 5 minutes" in rows[0].title
            # Budget warning then cap: one row, upgraded, not two nags.
            await tell(db, user_id="u1", source="budget", importance="needs-you",
                       title="Daily budget nearly used", dedupe_key="budget:daily:x",
                       now=NOW, prefs=prefs)
            await tell(db, user_id="u1", source="budget", importance="urgent",
                       title="Daily budget cap reached", dedupe_key="budget:daily:x",
                       now=NOW, prefs=prefs)
            await db.commit()
            budget = [r for r in await pending_events(db, "u1") if r.source == "budget"]
            assert len(budget) == 1 and budget[0].importance == "urgent"

    asyncio.run(run())


def test_telling_backfill_newest_not_starved(tmp_path, monkeypatch):
    Session = _db(tmp_path, monkeypatch)

    async def run():
        from backend.models import Notification
        from backend.telling import collect_sources, pending_events, validate_prefs

        prefs = validate_prefs({"quiet_start": None, "quiet_end": None})
        async with Session() as db:
            for i in range(105):
                db.add(Notification(user_id="u1", kind="workflow_failed",
                                    title=f"WF {i}", body="", dedup_key=f"n{i}", source_type="workflow", source_id="wf1",
                                    read=False,
                                    created_at=NOW - timedelta(hours=105 - i)))
            await db.commit()
            await collect_sources(db, user_id="u1", now=NOW, prefs=prefs)
            await db.commit()
            titles = {r.title for r in await pending_events(db, "u1")}
            assert "WF 104" in titles  # newest told, not starved by oldest 100

    asyncio.run(run())


# --- night -----------------------------------------------------------------

def test_night_cancel_is_cas_and_held_items_do_not_starve(tmp_path, monkeypatch):
    src = (ROOT / "mainfiles/backend/night.py").read_text(encoding="utf-8")
    body = src.split("async def cancel_item")[1].split("async def")[0]
    assert 'NightItem.status == "queued"' in body and "update(NightItem)" in body
    # Held (quiet-hours) items must not consume the whole run-due batch.
    run_due = src.split("async def run_due")[1].split("async def _tell_finished")[0]
    assert "offset" in run_due or "batch" in run_due


def test_night_stale_recovery_spares_active_run_and_caps_lock():
    src = (ROOT / "mainfiles/backend/night.py").read_text(encoding="utf-8")
    assert "_ACTIVE_RUNS" in src
    recover = src.split("async def _recover_stale")[1].split("async def")[0]
    assert "_ACTIVE_RUNS" in recover
    assert "_CAP_LOCKS" in src  # cap check + claim serialised per night


# --- undo ------------------------------------------------------------------

def test_undo_scrub_covers_generic_key_and_auth():
    from backend.undo_journal import scrub_payload

    out = scrub_payload({"key": "sk-live-123", "auth": "Bearer abc",
                         "access_key": "AKIA123", "name": "keep me"})
    assert out["key"] != "sk-live-123"
    assert out["auth"] != "Bearer abc"
    assert out["access_key"] != "AKIA123"
    assert out["name"] == "keep me"


def test_undo_stuck_undoing_recovers_and_note_conflict_guard(tmp_path, monkeypatch):
    Session = _db(tmp_path, monkeypatch)

    async def run():
        from backend.quick_note_models import QuickNote
        from backend.undo_journal import (
            UndoError,
            journal_add,
            list_entries,
            note_snapshot,
            state_fingerprint,
            undo_entry,
        )

        async with Session() as db:
            note = QuickNote(user_id="u1", title="Shopping", body="milk")
            db.add(note)
            await db.flush()
            entry = await journal_add(
                db, "u1", action="create_note", surface="notes",
                label="Created note", inverse_kind="note_delete",
                payload={"note_id": note.id,
                         "after_fingerprint": state_fingerprint(note_snapshot(note))})
            await db.commit()
            # Edited since creation: undo must refuse, not delete newer work.
            note.body = "milk, eggs, bread"
            await db.commit()
            try:
                await undo_entry(db, "u1", entry.id)
                raise AssertionError("undo deleted an edited note")
            except UndoError:
                pass
            assert await db.get(QuickNote, note.id) is not None
            # A claim orphaned by a dead process returns to pending.
            from backend.undo_journal_models import UndoJournalEntry
            row = await db.get(UndoJournalEntry, entry.id)
            row.status = "undoing"
            row.updated_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=2)
            await db.commit()
            listed = await list_entries(db, "u1")
            assert [e["id"] for e in listed] == [entry.id]

    asyncio.run(run())


def test_undo_setting_after_guard_and_night_requeue_caps(tmp_path, monkeypatch):
    Session = _db(tmp_path, monkeypatch)

    async def run():
        import json as _json

        from backend.models import UserPreference
        from backend.night import queue_item
        from backend.night import save_prefs as save_night
        from backend.undo_journal import UndoError, journal_add, undo_entry

        async with Session() as db:
            db.add(UserPreference(user_id="u1", settings_json=_json.dumps(
                {"theme": "dark"})))
            await db.flush()
            entry = await journal_add(
                db, "u1", action="set_setting", surface="settings",
                label="Theme", inverse_kind="setting_restore",
                payload={"key": "theme", "previous": "light", "after": "dark"})
            await db.commit()
            # User changed it again since: undo must not fight the newer change.
            pref = await db.get(UserPreference, "u1")
            pref.settings_json = _json.dumps({"theme": "sepia"})
            await db.commit()
            try:
                await undo_entry(db, "u1", entry.id)
                raise AssertionError("undo overwrote a newer setting")
            except UndoError:
                pass
            # Night requeue respects a since-lowered cap.
            item, _ = await queue_item(
                db, user_id="u1", kind="briefing", title="Brief",
                run_after=(datetime.now(UTC) + timedelta(hours=6)).isoformat())
            await db.commit()
            from backend.night import cancel_item
            await cancel_item(db, user_id="u1", item_id=item.id)
            await db.commit()
            entry2 = await journal_add(
                db, "u1", action="cancel_night", surface="night",
                label="Cancelled", inverse_kind="night_requeue",
                payload={"item_id": item.id})
            await db.commit()
            await save_night(db, "u1", {"enabled": False})
            try:
                await undo_entry(db, "u1", entry2.id)
                raise AssertionError("requeued while night work is off")
            except UndoError:
                pass

    asyncio.run(run())


# --- chat stream honesty ---------------------------------------------------

def test_cache_hit_is_honest_in_details_and_thinking():
    route = (ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(
        encoding="utf-8")
    assert "cache_hit" in route
    chat = _read("features/chat/chat.js")
    assert "cache_hit" in chat or "from cache" in chat.lower()


# --- frontend races (static pins) ------------------------------------------

def test_voice_transcription_token_and_discard_stops_mic():
    voice = _read("features/voice/controller.js")
    assert "dictToken" in voice  # stale transcription cannot deliver later
    assert "recordStream?.getTracks().forEach" in voice


def test_voice_speak_supersede_guards():
    voice = _read("features/voice/controller.js")
    assert "if (fetchController === controller)" in voice
    assert "token !== speechToken" in voice.split("async function browserSpeak")[1][:900]


def test_voice_ptt_release_during_prompt_and_barge_single_start():
    voice = _read("features/voice/controller.js")
    assert "dictStarting" in voice.split("wirePushToTalk")[1]
    session = _read("features/voice/session.js")
    assert "bargeStarting" in session


def test_response_controller_flushes_on_incomplete_end():
    rc = _read("features/chat/response_controller.js")
    body = rc.split("case RESPONSE_EVENT_TYPES.MESSAGE_END:")[1][:500]
    assert "flushBuffers()" in body.split("emit(\"error\"")[0]  # FIX6: internal flush


def test_draft_recovery_logout_resets_account():
    draft = _read("features/chat/draft_recovery.js")
    body = draft.split("clearDraftRecoveryForLogout")[1][:600]
    assert "storageKey = null" in body


def test_thinking_programmatic_toggle_race():
    view = _read("features/chat/message_view.js")
    assert "programmaticOpen" in view
