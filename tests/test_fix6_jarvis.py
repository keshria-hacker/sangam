"""FIX6-JARVIS: deeper agent-harness/Jarvis hunt. Fix-only, phases
stopped, no new tools. Each test reproduces a defect first."""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _db(tmp_path, monkeypatch, name="fix6.db"):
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
            db.add(User(id="u1", username="fix6_user",
                        password_salt="00", password_hash="x"))
            await db.commit()
    asyncio.run(_create_all())
    return "u1"


def _run(coro):
    return asyncio.run(coro)


# --- telling retention -----------------------------------------------------

def test_telling_pending_important_retention_bounded_safely(
        tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.telling import prune_tellings
    from backend.telling_models import TellingEvent
    from sqlalchemy import select

    owner = _db(tmp_path, monkeypatch)
    now = datetime(2026, 12, 18, 12, 0)

    def row(rid, importance, age_days, updated_days=None):
        created = now - timedelta(days=age_days)
        updated = now - timedelta(
            days=age_days if updated_days is None else updated_days)
        return TellingEvent(
            id=rid, user_id=owner, source="job", importance=importance,
            title=rid, dedupe_key=f"{owner}:{rid}", status="pending",
            created_at=created, updated_at=updated, deliver_after=created)

    async def _go():
        async with AsyncSessionLocal() as db:
            db.add_all([
                row("ancient-urgent", "urgent", 400),
                row("ancient-needs", "needs-you", 400),
                # Live source still re-telling (updated fresh): kept
                # however old its first telling is.
                row("live-urgent", "urgent", 400, updated_days=0),
                row("recent-urgent", "urgent", 120),
                row("recent-needs", "needs-you", 120),
            ])
            await db.commit()
            pruned = await prune_tellings(db, user_id=owner, now=now)
            await db.commit()
            left = {r.id for r in (await db.execute(
                select(TellingEvent))).scalars().all()}
            return pruned, left

    pruned, left = _run(_go())
    assert pruned == 2, (pruned, left)
    assert left == {"live-urgent", "recent-urgent", "recent-needs"}


def test_telling_pending_important_hard_cap(tmp_path, monkeypatch):
    # A flood of pending needs-you/urgent inside the age window is
    # still bounded: oldest needs-you go first, urgent last.
    from backend import telling
    from backend.database import AsyncSessionLocal
    from backend.telling_models import TellingEvent
    from sqlalchemy import select

    owner = _db(tmp_path, monkeypatch)
    monkeypatch.setattr(telling, "PENDING_IMPORTANT_MAX_PER_USER", 3)
    now = datetime(2026, 12, 18, 12, 0)

    async def _go():
        async with AsyncSessionLocal() as db:
            for i in range(3):
                stamp = now - timedelta(days=10 - i)
                db.add(TellingEvent(
                    id=f"needs-{i}", user_id=owner, source="job",
                    importance="needs-you", title=f"n{i}",
                    dedupe_key=f"{owner}:n{i}", status="pending",
                    created_at=stamp, updated_at=stamp,
                    deliver_after=stamp))
            for i in range(2):
                stamp = now - timedelta(days=20 - i)
                db.add(TellingEvent(
                    id=f"urgent-{i}", user_id=owner, source="job",
                    importance="urgent", title=f"u{i}",
                    dedupe_key=f"{owner}:u{i}", status="pending",
                    created_at=stamp, updated_at=stamp,
                    deliver_after=stamp))
            await db.commit()
            pruned = await telling.prune_tellings(
                db, user_id=owner, now=now)
            await db.commit()
            left = {r.id for r in (await db.execute(
                select(TellingEvent))).scalars().all()}
            return pruned, left

    pruned, left = _run(_go())
    assert pruned == 2
    assert left == {"needs-2", "urgent-0", "urgent-1"}, left


def test_telling_deleted_notification_resolves(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.telling import collect_sources, pending_events, tell

    owner = _db(tmp_path, monkeypatch)
    now = datetime(2026, 12, 18, 12, 0)

    async def _go():
        async with AsyncSessionLocal() as db:
            event, created, _ = await tell(
                db, user_id=owner, source="job", importance="needs-you",
                title="Job failed", dedupe_key="notif:gone-1",
                surface="work", now=now)
            assert created and event is not None
            await db.commit()
            # The inbox row is gone (deleted/pruned): the telling
            # must resolve instead of nagging pending forever.
            await collect_sources(db, user_id=owner, now=now)
            await db.commit()
            return [e.title for e in await pending_events(db, owner)]

    assert _run(_go()) == []


# --- night queue -----------------------------------------------------------

def test_night_long_dedupe_key_requeue_after_finish(
        tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.night import queue_item

    owner = _db(tmp_path, monkeypatch)
    now = datetime(2026, 12, 18, 12, 0)
    long_key = "k" * 250

    async def _go():
        async with AsyncSessionLocal() as db:
            item, created = await queue_item(
                db, user_id=owner, kind="chat", title="Hi", task="hello",
                dedupe_key=long_key, now=now,
                run_after=(now + timedelta(hours=10)).isoformat())
            assert created
            item.status = "done"
            await db.commit()
            first_id = item.id
        async with AsyncSessionLocal() as db:
            item2, created2 = await queue_item(
                db, user_id=owner, kind="chat", title="Hi", task="hello",
                dedupe_key=long_key, now=now,
                run_after=(now + timedelta(hours=10)).isoformat())
            await db.commit()
            return first_id, item2.id, created2, item2.status

    first_id, second_id, created2, status = _run(_go())
    assert created2 and second_id != first_id and status == "queued"


def test_night_overlong_fields_refused_not_truncated(
        tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.night import queue_item

    owner = _db(tmp_path, monkeypatch)
    now = datetime(2026, 12, 18, 12, 0)

    async def _go():
        async with AsyncSessionLocal() as db:
            for kwargs in ({"title": "t" * 201, "task": "x"},
                           {"title": "ok", "task": "x" * 8001},
                           {"title": "ok", "task": "x",
                            "model": "m" * 201}):
                try:
                    await queue_item(
                        db, user_id=owner, kind="chat", now=now, **kwargs)
                except ValueError:
                    await db.rollback()
                else:
                    raise AssertionError(f"truncated silently: {kwargs}")

    _run(_go())


def test_night_morning_signature_tracks_items_not_only_counts():
    from types import SimpleNamespace

    from backend.night import _report_signature

    def item(rid, status):
        return SimpleNamespace(id=rid, status=status)

    a = [item("1", "done"), item("2", "failed")]
    b = [item("1", "done"), item("3", "failed")]  # same counts
    c = [item("2", "failed"), item("1", "done")]  # same items, reordered
    assert _report_signature(a) != _report_signature(b)
    assert _report_signature(a) == _report_signature(c)


def test_night_and_undo_limit_junk_does_not_crash(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.night import list_items, run_due
    from backend.undo_journal import list_entries

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            assert await list_items(
                db, user_id=owner, limit=float("inf")) == []
            assert await list_entries(
                db, owner, limit=float("inf")) == []
            out = await run_due(db, user_id=owner, limit=float("nan"))
            assert out["ran"] == []

    _run(_go())


# --- secret scrub ----------------------------------------------------------

def test_scrub_payload_secret_key_siblings_and_auth_token_json():
    from backend.undo_journal import scrub_payload

    out = scrub_payload({
        "cvv": "123", "jwt": "shortsecret", "salt": "abc123",
        "private": "x", "auth": "shortsecret", "passphrase": "hunter2",
        "pwd": "hunter2", "pin": "1234",
        "card_number": "4111111111111111",
        "connection_string": "Server=x;User Id=y",
        "definition_json": '{"headers": {"Authorization": '
                           '"Token abcdefghij", "X-Api-Key": "k"}}',
        "key": "theme",  # setting_restore payload shape survives
        "previous": "dark",
    })
    text = str(out)
    for secret in ("123", "shortsecret", "abc123", "hunter2", "1234",
                   "4111111111111111", "abcdefghij"):
        assert secret not in text, (secret, out)
    assert out["key"] == "theme" and out["previous"] == "dark"


def test_journal_label_is_secret_scrubbed(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.undo_journal import journal_add, list_entries

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            entry = await journal_add(
                db, owner, action="create_note", surface="x",
                label="Created note 'api_key=supersecretvalue'",
                inverse_kind="note_delete", payload={"note_id": "n1"})
            await db.commit()
            assert entry is not None
            return await list_entries(db, owner)

    entries = _run(_go())
    assert "supersecretvalue" not in str(entries)


# --- approval / destructive bash -------------------------------------------

def test_destructive_bash_more_variants():
    from backend.permission_policy import DEFAULT_POLICY as policy

    for cmd in ("rm -rf /home", "rm -rf /home/", "rm -rf ${HOME}",
                "rm -rf $HOME/.", "rm -rf ..", "rm -rf .", "rm -rf *",
                "rm -rf /opt", "rm -rf /lib", "rm -rf /srv",
                "git push -f origin main", "git push origin +main",
                "git push --force origin HEAD:main",
                "chmod -R 777 /etc", "chown -R user /",
                'dd if=x of="/dev/sda"', "tee /dev/sda < x"):
        decision = policy.evaluate(
            "run_bash", {"command": cmd}, approval_policy="automatic")
        assert decision.decision == "deny", cmd
    # Scoped deletes/publish: not denied, never-Always ask.
    for cmd in ("rm -rf ./build", "rm -rf build/*", "rm -rf /tmp/x",
                "git push origin main", "git push -f origin feature",
                "git push --force-with-lease origin main"):
        decision = policy.evaluate(
            "run_bash", {"command": cmd}, approval_policy="automatic")
        assert decision.decision == "ask", cmd
    assert policy.evaluate("run_bash", {"command": "chmod -R 755 ./build"},
                           approval_policy="automatic").decision == "ask"
    for cmd in ("tee build.log < x",):
        decision = policy.evaluate(
            "run_bash", {"command": cmd}, approval_policy="automatic")
        assert decision.decision == "allow", cmd


def test_approval_tray_concurrent_defer_and_tray():
    import threading

    from backend.agent_runtime.approval import AsyncApprovalChannel

    channel = AsyncApprovalChannel()
    errors = []

    def defer_many():
        try:
            for i in range(600):
                channel.defer("r", "delete_note", {"id": str(i)},
                              owner_id="u1")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    def read_many():
        try:
            for _ in range(600):
                channel.tray(owner_id="u1", filter_owner=True)
                channel.pending(owner_id="u1", filter_owner=True)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=defer_many),
               threading.Thread(target=read_many)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


# --- executor dedupe --------------------------------------------------------

def test_executor_dedupes_diary_and_git_commit():
    from backend.tools.executor import _DEDUPE_CREATE_TOOLS

    assert "diary_write" in _DEDUPE_CREATE_TOOLS
    assert "git_commit" in _DEDUPE_CREATE_TOOLS


# --- instant commands --------------------------------------------------------

def test_instant_reminder_leading_time_and_invalid_time():
    from backend.instant_commands import parse_instant_command

    plan = parse_instant_command("remind me in 2 hours to call home")
    assert plan and plan["title"] == "call home"
    assert plan["due"] == {"kind": "in_minutes", "minutes": 120}
    plan = parse_instant_command("remind me tomorrow to call home")
    assert plan and plan["title"] == "call home"
    assert plan["due"]["kind"] == "day_at"
    # A stated but invalid time must not save a no-time reminder.
    assert parse_instant_command(
        "remind me to call in 0 minutes") is None
    assert parse_instant_command(
        "remind me to call tomorrow at 25 pm") is None


def test_instant_note_about_strips_filler():
    from backend.instant_commands import parse_instant_command

    plan = parse_instant_command("create a note about cats")
    assert plan and plan["text"] == "cats"
    plan = parse_instant_command("note: about cats")
    assert plan and plan["text"] == "about cats"  # explicit colon: verbatim


# --- workflows from prompt ---------------------------------------------------

def test_ai_assist_edit_refuses_oversize_definition(monkeypatch):
    from backend import workflows

    async def fake_model(db, user_id=None):
        return "fake-model"

    async def fake_stream(*args, **kwargs):
        yield "{}"

    monkeypatch.setattr("backend.llm.default_model_id", fake_model)
    monkeypatch.setattr("backend.llm.stream_completion", fake_stream)
    big = {"nodes": [{"id": f"n{i}", "type": "text",
                      "config": {"template": "x" * 200}}
                     for i in range(60)], "edges": []}

    async def _go():
        try:
            await workflows.ai_assist(
                "edit", "add a step", big, db=object(), user_id="u1")
        except workflows.WorkflowError as exc:
            return str(exc)
        raise AssertionError("oversize edit drafted from a truncation")

    message = _run(_go())
    assert "too large" in message or "too big" in message


# --- delegation ---------------------------------------------------------------

def test_clean_wait_junk_numbers():
    from backend.tools.feature_tools import _clean_wait

    assert _clean_wait(float("nan"), 0.0)[1] is not None
    assert _clean_wait(float("inf"), 0.0)[1] is not None
    assert _clean_wait(5, 0.0) == (5.0, None)


def test_resolve_agent_beyond_newest_200(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.models import CustomAgent
    from backend.tools.feature_tools import _resolve_agent

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            db.add(CustomAgent(
                id="agent-old", user_id=owner, name="Old Specialist",
                created_at=datetime(2020, 1, 1, tzinfo=UTC)))
            for i in range(205):
                db.add(CustomAgent(
                    id=f"agent-{i}", user_id=owner, name=f"Agent {i}",
                    created_at=datetime(2026, 1, 1, tzinfo=UTC)
                    + timedelta(minutes=i)))
            await db.commit()
        by_id, err = await _resolve_agent(owner, "agent-old")
        assert err is None and by_id.id == "agent-old"
        by_name, err = await _resolve_agent(owner, "Old Specialist")
        assert err is None and by_name.id == "agent-old"

    _run(_go())


def test_undo_descriptor_deduped_and_test_node_honest():
    from backend.tools.undo import undo_descriptor

    # A deduped queue result created nothing: offering "Undo =
    # cancel" would cancel the original task from a repeat call.
    out = undo_descriptor("queue_for_night", {
        "ok": True, "created": False,
        "item": {"id": "n1", "status": "queued"}})
    assert out["kind"] == "none", out
    out = undo_descriptor("delegate_to_agent", {
        "ok": True,
        "delegation": {"id": "r1", "status": "done",
                       "deduplicated": True}})
    assert out["kind"] == "none", out
    out = undo_descriptor("test_workflow_node", {"ok": True})
    assert "nothing was saved" not in out["reason"]
