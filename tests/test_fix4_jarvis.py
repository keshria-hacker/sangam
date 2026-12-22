"""FIX4-JARVIS: telling/undo/night/workflow/delegate/settings fixes.

Fix-and-perfect round 4, phases stopped: no new features, only
defects in the Jarvis systems (quiet hours, dedupe, escalation,
ack; undo conflict/retention; night caps/report; workflow draft/
activate/exactly-once; delegate; open_surface; settings-by-agent).
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _db(tmp_path, monkeypatch, name="fix4.db"):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    reset_engine_for_testing()
    _register_models()

    async def _create_all():
        from backend.database import AsyncSessionLocal
        from backend.models import User

        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSessionLocal() as db:
            db.add(User(id="u1", username="fix4_user",
                        password_salt="00", password_hash="x"))
            db.add(User(id="u2", username="fix4_other",
                        password_salt="00", password_hash="x"))
            await db.commit()

    asyncio.run(_create_all())
    return "u1"


def _run(coro):
    return asyncio.run(coro)


# --- telling ---------------------------------------------------------------

def test_telling_quiet_hold_follows_current_prefs(tmp_path, monkeypatch):
    """Created before quiet hours, shown during them (and the
    reverse: held for a window since shortened) — the hold follows
    the prefs in force now."""
    from backend.database import AsyncSessionLocal
    from backend.telling import digest, save_prefs, tell

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            await save_prefs(db, owner, {
                "quiet_start": "22:00", "quiet_end": "07:00",
                "timezone": "UTC"})
            await tell(db, user_id=owner, source="job",
                       importance="needs-you", title="Job failed",
                       dedupe_key="job:1",
                       now=datetime(2026, 12, 17, 21, 59))
            await db.commit()
            during = await digest(db, user_id=owner,
                                  now=datetime(2026, 12, 17, 23, 0))
            assert during["needs_you"] == []
            assert during["held_count"] == 1
            # Quiet shortened to end 23:30: at 23:45 it shows even
            # though deliver_after stamped the old 07:00 end for a
            # telling created inside the old window.
            await tell(db, user_id=owner, source="job",
                       importance="info", title="Done",
                       dedupe_key="job:2",
                       now=datetime(2026, 12, 17, 23, 5))
            await db.commit()
            await save_prefs(db, owner, {"quiet_end": "23:30"})
            after = await digest(db, user_id=owner,
                                 now=datetime(2026, 12, 17, 23, 45))
            assert len(after["needs_you"]) == 1
            assert len(after["info"]) == 1
            assert after["held_count"] == 0

    _run(_go())


def test_telling_acked_upgrades_to_urgent_reopens(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.telling import acknowledge, digest, tell

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            event, created, _ = await tell(
                db, user_id=owner, source="budget",
                importance="needs-you", title="Budget warning",
                dedupe_key="budget:daily:2026-12-17",
                now=datetime(2026, 12, 17, 10, 0))
            assert created
            await acknowledge(db, user_id=owner, event_id=event.id,
                              now=datetime(2026, 12, 17, 10, 5))
            # Same importance repeat: stays acknowledged.
            again, created, _ = await tell(
                db, user_id=owner, source="budget",
                importance="needs-you", title="Budget warning",
                dedupe_key="budget:daily:2026-12-17",
                now=datetime(2026, 12, 17, 11, 0))
            assert not created and again.status == "acknowledged"
            # Crossing the hard cap is a new, urgent fact: reopens.
            urgent, created, _ = await tell(
                db, user_id=owner, source="budget",
                importance="urgent", title="Budget cap reached",
                dedupe_key="budget:daily:2026-12-17",
                now=datetime(2026, 12, 17, 12, 0))
            await db.commit()
            assert urgent.status == "pending"
            assert urgent.importance == "urgent"
            assert urgent.acknowledged_at is None
            payload = await digest(db, user_id=owner,
                                   now=datetime(2026, 12, 17, 12, 1))
            assert payload["counts"]["urgent"] == 1

    _run(_go())


def test_telling_partial_prefs_save_merges_and_equal_quiet_refused(
        tmp_path, monkeypatch):
    import pytest
    from backend.database import AsyncSessionLocal
    from backend.telling import load_prefs, save_prefs, validate_prefs

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            await save_prefs(db, owner, {
                "quiet_start": "21:00", "quiet_end": "06:00",
                "timezone": "Asia/Kolkata",
                "sources": {"budget": False}})
            await save_prefs(db, owner, {"enabled": False})
            prefs, _blob = await load_prefs(db, owner)
            assert prefs["enabled"] is False
            assert prefs["quiet_start"] == "21:00"
            assert prefs["timezone"] == "Asia/Kolkata"
            assert prefs["sources"]["budget"] is False
            assert prefs["sources"]["job"] is True

    _run(_go())
    with pytest.raises(ValueError):
        validate_prefs({"quiet_start": "22:00", "quiet_end": "22:00"})


def test_telling_long_dedupe_keys_do_not_collide(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.telling import tell

    owner = _db(tmp_path, monkeypatch)
    prefix = "notif:" + "x" * 220

    async def _go():
        async with AsyncSessionLocal() as db:
            _e1, c1, _ = await tell(
                db, user_id=owner, source="job", importance="info",
                title="One", dedupe_key=prefix + "a",
                now=datetime(2026, 12, 17, 10, 0))
            _e2, c2, _ = await tell(
                db, user_id=owner, source="job", importance="info",
                title="Two", dedupe_key=prefix + "b",
                now=datetime(2026, 12, 17, 10, 1))
            await db.commit()
            assert c1 and c2

    _run(_go())


def test_telling_ack_all_leaves_quiet_held_unseen(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.telling import acknowledge_all, save_prefs, tell

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            await save_prefs(db, owner, {
                "quiet_start": "22:00", "quiet_end": "07:00",
                "timezone": "UTC"})
            await tell(db, user_id=owner, source="job",
                       importance="info", title="Held",
                       dedupe_key="job:held",
                       now=datetime(2026, 12, 17, 23, 0))
            await tell(db, user_id=owner, source="job",
                       importance="urgent", title="Urgent",
                       dedupe_key="job:urgent",
                       now=datetime(2026, 12, 17, 23, 0))
            await db.commit()
            count = await acknowledge_all(
                db, user_id=owner, now=datetime(2026, 12, 17, 23, 5))
            await db.commit()
            assert count == 1  # only the visible urgent one

    _run(_go())


def test_telling_reminders_page_past_acknowledged(tmp_path, monkeypatch):
    """50 acknowledged old reminders must not hide the 51st due one."""
    from backend.database import AsyncSessionLocal
    from backend.life_models import LifeEntry
    from backend.telling import collect_sources, pending_events

    owner = _db(tmp_path, monkeypatch)
    moment = datetime(2026, 12, 17, 12, 0)

    async def _go():
        async with AsyncSessionLocal() as db:
            for i in range(51):
                db.add(LifeEntry(
                    id=f"life{i:03d}", user_id=owner, kind="reminder",
                    title=f"R{i}", note="", done=False,
                    due_at=moment - timedelta(hours=51 - i),
                    created_at=moment, updated_at=moment))
            await db.commit()
            await collect_sources(db, user_id=owner, now=moment)
            await db.commit()
            pending = await pending_events(db, owner)
            assert len(pending) == 50
            # Acknowledge all 50, collect again: the 51st surfaces.
            for event in pending:
                event.status = "acknowledged"
            await db.commit()
            counts = await collect_sources(db, user_id=owner, now=moment)
            await db.commit()
            assert counts["reminder"] == 1
            pending = await pending_events(db, owner)
            assert [e.title for e in pending] == ["Reminder due: R50"]

    _run(_go())


# --- undo journal ----------------------------------------------------------

def test_undo_note_edit_conflict_and_recreate_exists(tmp_path, monkeypatch):
    import pytest
    from backend.database import AsyncSessionLocal
    from backend.quick_note_models import QuickNote
    from backend.undo_journal import (
        UndoError,
        journal_add,
        note_snapshot,
        state_fingerprint,
        undo_entry,
    )

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            note = QuickNote(id="n1", user_id=owner, title="New",
                             body="edited", pinned=False)
            db.add(note)
            await db.flush()
            entry = await journal_add(
                db, owner, action="update_note", surface="create.documents",
                label="Edited note", inverse_kind="note_restore",
                payload={"mode": "update",
                         "note": {"id": "n1", "title": "Old",
                                  "body": "before", "pinned": False},
                         "after_fingerprint": state_fingerprint(
                             note_snapshot(note))})
            await db.commit()
            entry_id = entry.id
            # A newer edit lands; undo must refuse, not overwrite.
            note.body = "even newer"
            await db.commit()
            with pytest.raises(UndoError, match="changed since"):
                await undo_entry(db, owner, entry_id)
            fresh = await db.get(QuickNote, "n1")
            assert fresh.body == "even newer"
            # Recreate-mode undo over an existing note refuses too.
            entry2 = await journal_add(
                db, owner, action="delete_note",
                surface="create.documents", label="Deleted note",
                inverse_kind="note_restore",
                payload={"mode": "recreate",
                         "note": {"id": "n1", "title": "Old",
                                  "body": "before", "pinned": False}})
            await db.commit()
            with pytest.raises(UndoError, match="exists again"):
                await undo_entry(db, owner, entry2.id)

    _run(_go())


def test_undo_stuck_null_updated_at_recovers(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.undo_journal import list_entries
    from backend.undo_journal_models import UndoJournalEntry

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            db.add(UndoJournalEntry(
                id="stuck1", user_id=owner, action="set_setting",
                surface="settings", label="Stuck",
                inverse_kind="setting_restore", payload_json="{}",
                status="undoing", updated_at=None))
            await db.commit()
            entries = await list_entries(db, owner)
            assert [e["id"] for e in entries] == ["stuck1"]
            assert entries[0]["status"] == "pending"

    _run(_go())


def test_undo_journal_circular_payload_journaled_safely(tmp_path, monkeypatch):
    import json

    from backend.database import AsyncSessionLocal
    from backend.undo_journal import journal_add

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            payload = {"note": {"id": "n1"}}
            payload["self"] = payload
            entry = await journal_add(
                db, owner, action="update_note",
                surface="create.documents", label="x",
                inverse_kind="note_restore", payload=payload)
            # FIX35/37 superseded FIX4's skip: scrub depth-caps the
            # cycle with a redacted marker, so the real inverse
            # (note id) is journaled and never crashes the action.
            assert entry is not None
            stored = json.loads(entry.payload_json)
            assert stored["note"] == {"id": "n1"}
            assert "[redacted" in entry.payload_json

    _run(_go())


def test_undo_file_restore_refuses_secret_and_symlink(tmp_path, monkeypatch):
    import pytest
    from backend.database import AsyncSessionLocal
    from backend.undo_journal import UndoError, journal_add, undo_entry

    owner = _db(tmp_path, monkeypatch)
    root = tmp_path / "ws"
    root.mkdir()
    secret = root / ".env"
    secret.write_text("NEW=1\n", encoding="utf-8")
    real = root / "real.txt"
    real.write_text("after", encoding="utf-8")
    link = root / "link.txt"
    link.symlink_to(real)

    async def _go():
        async with AsyncSessionLocal() as db:
            for path in (secret, link):
                entry = await journal_add(
                    db, owner, action="write_file", surface="work.code",
                    label="Wrote", inverse_kind="file_restore",
                    payload={"path": str(path), "root": str(root),
                             "existed": True,
                             "previous_content": "OLD=1\n",
                             "after_sha256": ""})
                await db.commit()
                with pytest.raises(UndoError):
                    await undo_entry(db, owner, entry.id)
            assert secret.read_text(encoding="utf-8") == "NEW=1\n"
            assert real.read_text(encoding="utf-8") == "after"

    _run(_go())


def test_undo_automation_recreate_drops_redacted_keys(tmp_path, monkeypatch):
    import json as _json

    from backend.database import AsyncSessionLocal
    from backend.models import Automation
    from backend.undo_journal import journal_add, undo_entry

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            entry = await journal_add(
                db, owner, action="delete_automation",
                surface="work.automations", label="Deleted",
                inverse_kind="automation_restore",
                payload={"mode": "recreate", "automation_id": "a1",
                         "automation": {
                             "id": "a1", "name": "Hook", "trigger": "daily",
                             "action": "chat",
                             "config": {"message": "hi",
                                        "webhook_secret":
                                            "[redacted — never journaled]",
                                        "headers": {"Authorization":
                                            "[redacted — never journaled]",
                                            "X-Ok": "1"}},
                             "enabled": True, "expires_at": None}})
            await db.commit()
            await undo_entry(db, owner, entry.id)
            auto = await db.get(Automation, "a1")
            config = _json.loads(auto.config_json)
            assert config == {"message": "hi",
                              "headers": {"X-Ok": "1"}}
            assert auto.enabled is False

    _run(_go())


# --- night -----------------------------------------------------------------

def test_night_partial_prefs_merge_and_corrupt_caps_fail_closed(
        tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.models import UserPreference
    from backend.night import load_prefs, save_prefs

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            await save_prefs(db, owner, {
                "max_budget_usd_per_item": 0.10,
                "max_budget_usd_per_night": 0.20,
                "max_items_per_night": 2})
            await save_prefs(db, owner, {"enabled": False})
            prefs, _blob = await load_prefs(db, owner)
            assert prefs["enabled"] is False
            assert prefs["max_budget_usd_per_item"] == 0.10
            assert prefs["max_items_per_night"] == 2
            # Corrupt stored caps: fail closed, never widen to defaults.
            pref = await db.get(UserPreference, owner)
            pref.settings_json = (
                '{"night": {"enabled": true,'
                ' "max_budget_usd_per_item": "junk",'
                ' "max_budget_usd_per_night": 0.2,'
                ' "max_items_per_night": 2}}')
            await db.commit()
            prefs, _blob = await load_prefs(db, owner)
            assert prefs["enabled"] is False
            assert prefs["max_budget_usd_per_item"] == 0.0

    _run(_go())


def test_night_runtime_per_item_cap_rechecked(tmp_path, monkeypatch):
    """Cap lowered after queueing: the item parks needs-you, no run."""
    from backend.database import AsyncSessionLocal
    from backend.night import queue_item, run_due, save_prefs

    owner = _db(tmp_path, monkeypatch)
    moment = datetime(2026, 12, 17, 23, 0)

    async def _go():
        async with AsyncSessionLocal() as db:
            item, created = await queue_item(
                db, user_id=owner, kind="agent", title="Research",
                task="do it", budget_usd_cap=0.90,
                run_after=moment, now=moment)
            assert created
            await db.commit()
            await save_prefs(db, owner, {
                "max_budget_usd_per_item": 0.10,
                "max_budget_usd_per_night": 0.20})
            result = await run_due(db, now=moment, force=True,
                                   user_id=owner)
            assert result["ran"][0]["status"] == "needs_you"
            await db.refresh(item)
            assert item.status == "needs_you"
            assert item.started_at is None

    _run(_go())


def test_night_dedupe_mismatch_refused_and_report_date_validated(
        tmp_path, monkeypatch):
    import pytest
    from backend.database import AsyncSessionLocal
    from backend.night import morning_report, queue_item

    owner = _db(tmp_path, monkeypatch)
    moment = datetime(2026, 12, 17, 20, 0)

    async def _go():
        async with AsyncSessionLocal() as db:
            item, created = await queue_item(
                db, user_id=owner, kind="briefing", title="Brief",
                dedupe_key="k1", now=moment)
            assert created
            again, created = await queue_item(
                db, user_id=owner, kind="briefing", title="Brief",
                dedupe_key="k1", now=moment)
            assert not created and again.id == item.id
            with pytest.raises(ValueError, match="different task"):
                await queue_item(
                    db, user_id=owner, kind="chat", title="Brief",
                    task="different message",
                    dedupe_key="k1", now=moment)
            await db.rollback()
            with pytest.raises(ValueError, match="night_date"):
                await morning_report(db, user_id=owner,
                                     night_date="not-a-date", now=moment)

    _run(_go())


def test_night_stale_running_null_started_recovers(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.night import run_due
    from backend.night_models import NightItem

    owner = _db(tmp_path, monkeypatch)
    moment = datetime(2026, 12, 17, 23, 0)

    async def _go():
        async with AsyncSessionLocal() as db:
            db.add(NightItem(
                id="stucknight1", user_id=owner, kind="agent",
                title="Stuck", task="x", budget_usd_cap=0.5,
                status="running", night_date="2026-12-17",
                run_after=moment, started_at=None,
                created_at=moment, updated_at=moment))
            await db.commit()
            result = await run_due(db, now=moment, user_id=owner)
            assert result["recovered_interrupted"] == 1
            item = await db.get(NightItem, "stucknight1")
            assert item.status == "interrupted"

    _run(_go())


# --- workflow / delegate / settings / surface ------------------------------

def _run_as(owner_id, coro):
    from backend.auth import tool_owner_id

    async def _wrap():
        token = tool_owner_id.set(owner_id)
        try:
            return await coro
        finally:
            tool_owner_id.reset(token)

    return asyncio.run(_wrap())


def test_workflow_enabled_string_false_never_activates(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, Workflow
    from backend.tools.feature_tools import (
        set_automation_enabled_handler,
        set_workflow_enabled_handler,
    )

    owner = _db(tmp_path, monkeypatch)

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(Workflow(id="wf1", user_id=owner, name="W",
                            definition_json="{}", trigger="daily@08:00",
                            enabled=False))
            db.add(Automation(id="au1", user_id=owner, name="A",
                              trigger="daily", action="chat",
                              config_json="{}", enabled=True,
                              next_run=datetime(2026, 12, 18, 8, 0)))
            await db.commit()

    _run(_seed())
    result = _run_as(owner, set_workflow_enabled_handler("wf1", "false"))
    assert "error" in result
    result = _run_as(owner, set_automation_enabled_handler("au1", "false"))
    assert "error" in result
    # Real off clears the stale next_run.
    result = _run_as(owner, set_automation_enabled_handler("au1", False))
    assert result["ok"] is True

    async def _check():
        async with AsyncSessionLocal() as db:
            wf = await db.get(Workflow, "wf1")
            auto = await db.get(Automation, "au1")
            assert wf.enabled is False
            assert auto.enabled is False and auto.next_run is None

    _run(_check())


def test_get_workflow_redacts_definition_secrets(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow
    from backend.tools.feature_tools import (
        get_workflow_handler,
        update_workflow_handler,
    )

    owner = _db(tmp_path, monkeypatch)
    definition = {"nodes": [
        {"id": "start", "type": "trigger", "config": {"kind": "manual"}},
        {"id": "call", "type": "http_request", "config": {
            "url": "https://example.invalid",
            "headers": {"Authorization": "Bearer sekret-value-123"}}},
    ], "edges": [{"from": "start", "to": "call"}]}

    async def _seed():
        import json as _json

        async with AsyncSessionLocal() as db:
            db.add(Workflow(id="wf2", user_id=owner, name="Hook",
                            definition_json=_json.dumps(definition),
                            trigger="manual", enabled=False))
            await db.commit()

    _run(_seed())
    result = _run_as(owner, get_workflow_handler("wf2"))
    assert result["ok"] is True
    assert "sekret-value-123" not in str(result)
    # Saving the redacted copy back is refused, secret survives.
    refused = _run_as(owner, update_workflow_handler(
        "wf2", definition=result["definition"]))
    assert "error" in refused and "redacted" in refused["error"]


def test_delegate_corrupt_tool_names_fail_closed():
    from types import SimpleNamespace

    import pytest
    from backend.api_routes.agents_routes import _agent_tool_names

    with pytest.raises(ValueError, match="tool list is damaged"):
        _agent_tool_names(SimpleNamespace(tool_names="{not json"))
    with pytest.raises(ValueError, match="tool list is damaged"):
        _agent_tool_names(SimpleNamespace(tool_names='[{"x": 1}]'))
    # Empty still means the default set (creation semantics).
    assert _agent_tool_names(SimpleNamespace(tool_names="[]"))
    assert _agent_tool_names(SimpleNamespace(
        tool_names='["web_search"]')) == ["web_search"]


def test_settings_coerce_and_switch_auto_and_surface_underscore(
        tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch

    from backend.capability_manifest import resolve_surface
    from backend.tools.surface_tools import (
        _coerce_setting_value,
        switch_model_handler,
    )

    assert resolve_surface("create_image") == "create.image"
    assert resolve_surface("work_night") == "work.night"
    assert _coerce_setting_value("fontSize", True)[0] is False
    assert _coerce_setting_value("fontSize", "nan")[0] is False
    assert _coerce_setting_value("fontSize", float("inf"))[0] is False
    assert _coerce_setting_value("fontSize", "16") == (True, 16)

    owner = _db(tmp_path, monkeypatch)
    models = [SimpleNamespace(
        id="cloud-1", name="Cloud One", provider_id="openai",
        provider="openai",
        capabilities=SimpleNamespace(tools=True))]
    with patch("backend.llm.list_models",
               new=AsyncMock(return_value=models)):
        result = _run_as(owner, switch_model_handler("auto"))
    assert result["ok"] is True
    assert result["model_id"] == ""
    assert "Auto" in result["message"]
