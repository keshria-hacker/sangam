"""P29-AUTO-AGENT: automation (non-workflow) cap claims are atomic.

Failing-first findings pinned here (the P28 leftover):
- ``max_runs`` / ``max_model_runs`` / ``max_model_runs_per_day``
  were count-then-increment in Python: two runs that both passed
  the lease (takeover after a stalled heartbeat, lease fallback,
  another process) could both pass the cap and both spend, and
  the loser's counter write overwrote the winner's. Cap slots are
  now claimed with conditional UPDATEs (+ a running history row
  for the daily window) committed before any model call.
- Stored caps save-time validation refuses still failed open in
  places: a daily cap or per-run budget above the save-time
  maximum, and a daily cap whose timezone is not a real zone
  (the window silently fell back to UTC).
- Siblings in the same class: ``record_run_spend`` accumulated
  the global budget ledger read-modify-write (concurrent spends
  overwrote each other) and accepted non-finite amounts; a stored
  hard-stop budget with a non-finite/negative cap never fired;
  an inline trigger agent task skipped the global budget gate
  and crashed on non-text task/model shapes.
Email still has NO send tool (pinned below); AI-drafted
automations still never auto-activate (neighbour suites pin it).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


async def _seed_user(db, user_id="user-p29"):
    from backend.models import User

    db.add(User(id=user_id, username=user_id.replace("-", "_"),
                password_salt="00", password_hash="x"))
    await db.commit()
    return user_id


def _fake_agent(monkeypatch, calls, delay=0.0):
    from backend import code_agent

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        calls.append(task)
        if delay:
            await asyncio.sleep(delay)
        yield SimpleNamespace(kind="answer", content="All done.")

    monkeypatch.setattr(code_agent, "run_agent", fake_run_agent)


async def _seed_auto(auto_id, config, action="agent", **kw):
    from backend.database import AsyncSessionLocal
    from backend.models import Automation

    async with AsyncSessionLocal() as db:
        await _seed_user(db)
        db.add(Automation(
            id=auto_id, user_id="user-p29", name="P29",
            trigger="daily", action=action,
            config_json=json.dumps(config), enabled=True, **kw))
        await db.commit()


async def _auto_state(auto_id):
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        auto = await db.get(Automation, auto_id)
        runs = (await db.execute(select(AutomationRun).where(
            AutomationRun.automation_id == auto_id))).scalars().all()
        return auto, runs


# ---------------------------------------------------------------------------
# Atomic cap claims under concurrency (lease bypassed on purpose: the
# claim itself, not the lease, must stop the duplicate spend)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cap_key", [
    "max_runs", "max_model_runs", "max_model_runs_per_day"])
def test_concurrent_runs_claim_one_cap_slot(tmp_path, monkeypatch, cap_key):
    _db_client(tmp_path, monkeypatch, f"p29-{cap_key}.db")
    calls = []
    _fake_agent(monkeypatch, calls, delay=0.4)

    async def _probe():
        from backend.automations import _execute_automation_once
        from backend.database import AsyncSessionLocal
        from backend.models import Automation

        await _seed_auto("auto-cap", {
            "model": "mock::weak", "task": "summarise", cap_key: 1})

        async def _attempt():
            async with AsyncSessionLocal() as db:
                auto = await db.get(Automation, "auto-cap")
                try:
                    return await _execute_automation_once(auto, db)
                except Exception as exc:  # noqa: BLE001 — asserted below
                    return {"ok": False, "status": "raised",
                            "error": str(exc)}

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    outcomes = _run(_probe())
    assert len(calls) == 1, (cap_key, outcomes, calls)
    ran = [o for o in outcomes if o.get("status") == "completed"]
    refused = [o for o in outcomes if o.get("status") != "completed"]
    assert len(ran) == 1, outcomes
    assert len(refused) == 3, outcomes
    assert all(o.get("model_invoked") is False for o in refused), outcomes
    assert all("cap" in str(o.get("detail") or o.get("error") or "")
               for o in refused), outcomes
    auto, runs = _run(_auto_state("auto-cap"))
    assert auto.model_runs == 1, (cap_key, auto.model_runs)
    # max_runs counts every execution that claimed a slot; the other
    # caps count executions too, but never past the model cap.
    assert auto.total_runs >= 1
    if cap_key == "max_runs":
        assert auto.total_runs == 1
    assert sum(1 for r in runs if r.model_invoked) == 1, \
        [(r.status, r.model_invoked) for r in runs]
    # The task text is preserved for the next run, untouched.
    assert json.loads(auto.config_json)["task"] == "summarise"


def test_cap_refusal_preserves_pending_check_change(tmp_path, monkeypatch):
    """A daily-cap refusal must not advance check state: the change
    is still pending and fires once the cap allows it again."""
    _db_client(tmp_path, monkeypatch, "p29-pending.db")
    calls = []
    _fake_agent(monkeypatch, calls)
    ws = tmp_path / "ws"
    (ws / "watched.txt").write_text("v1", encoding="utf-8")
    config = {"model": "mock::weak", "task": "summarise the change",
              "max_model_runs_per_day": 1,
              "check": {"kind": "file", "path": "watched.txt",
                        "fire_on_first": True}}

    async def _probe():
        from backend.automations import execute_automation
        from backend.database import AsyncSessionLocal
        from backend.models import Automation, AutomationRun
        from sqlalchemy import update

        await _seed_auto("auto-pending", config)
        async with AsyncSessionLocal() as db:
            auto = await db.get(Automation, "auto-pending")
            first = await execute_automation(auto, db)
        (ws / "watched.txt").write_text("v2", encoding="utf-8")
        async with AsyncSessionLocal() as db:
            auto = await db.get(Automation, "auto-pending")
            refused = await execute_automation(auto, db)
            state = json.loads(auto.check_state_json or "{}")
        # Day rolls over (history ages out): the pending change fires.
        async with AsyncSessionLocal() as db:
            from datetime import UTC, datetime, timedelta

            await db.execute(update(AutomationRun).values(
                created_at=datetime.now(UTC) - timedelta(days=2)))
            await db.commit()
            auto = await db.get(Automation, "auto-pending")
            third = await execute_automation(auto, db)
        return first, refused, state, third

    first, refused, state, third = _run(_probe())
    assert first["status"] == "changed", first
    assert refused["status"] == "budget_blocked", refused
    assert "daily cap" in refused["detail"]
    assert "v1" in state.get("excerpt", ""), state  # not advanced
    assert third["status"] == "changed", third
    assert len(calls) == 2
    assert "v2" in calls[1]


def test_failed_model_run_still_consumes_claimed_slot(tmp_path, monkeypatch):
    """A model call that fails spent money: the claim stands, so
    failures cannot bypass the cap by retrying."""
    _db_client(tmp_path, monkeypatch, "p29-failed.db")
    from backend import code_agent

    calls = []

    async def failing_agent(task, model_id, db, user_id=None,
                            max_iterations=5):
        calls.append(task)
        yield SimpleNamespace(kind="error", content="provider down")

    monkeypatch.setattr(code_agent, "run_agent", failing_agent)

    async def _probe():
        from backend.automations import execute_automation
        from backend.database import AsyncSessionLocal
        from backend.models import Automation

        await _seed_auto("auto-fail", {
            "model": "mock::weak", "task": "summarise",
            "max_model_runs": 1})
        results = []
        for _ in range(2):
            async with AsyncSessionLocal() as db:
                auto = await db.get(Automation, "auto-fail")
                try:
                    results.append(await execute_automation(auto, db))
                except Exception as exc:  # noqa: BLE001
                    results.append({"status": "raised", "error": str(exc)})
        return results

    results = _run(_probe())
    assert len(calls) == 1, results
    assert results[1]["status"] == "capped", results
    auto, runs = _run(_auto_state("auto-fail"))
    assert auto.model_runs == 1
    assert sum(1 for r in runs if r.model_invoked) == 1


def test_no_model_or_task_does_not_consume_model_slot(tmp_path, monkeypatch):
    """Pre-spend validation failures are not model spend (P18): the
    model slot is claimed only when the model will really be called."""
    _db_client(tmp_path, monkeypatch, "p29-notask.db")
    calls = []
    _fake_agent(monkeypatch, calls)

    async def _probe():
        from backend.automations import execute_automation
        from backend.database import AsyncSessionLocal
        from backend.models import Automation

        await _seed_auto("auto-notask", {
            "model": "mock::weak", "task": "  ", "max_model_runs": 1})
        async with AsyncSessionLocal() as db:
            auto = await db.get(Automation, "auto-notask")
            with contextlib.suppress(Exception):
                await execute_automation(auto, db)

    _run(_probe())
    assert calls == []
    auto, runs = _run(_auto_state("auto-notask"))
    assert auto.model_runs == 0
    assert runs and runs[0].model_invoked is False


# ---------------------------------------------------------------------------
# Invalid stored caps fail closed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("config", [
    {"max_model_runs_per_day": 10_001},
    {"max_model_runs_per_day": "1"},
    {"max_model_runs_per_day": 1.5},
    {"max_model_runs_per_day": True},
    {"max_model_runs_per_day": 1, "timezone": "Nope/Zone"},
    {"max_model_runs_per_day": 1, "timezone": 5},
    {"budget_usd_per_run": 10_001},
    {"budget_usd_per_run": "5"},
    {"budget_usd_per_run": True},
])
def test_invalid_stored_daily_and_budget_caps_fail_closed(
        tmp_path, monkeypatch, config):
    _db_client(tmp_path, monkeypatch,
               f"p29-invalid-{abs(hash(json.dumps(config, sort_keys=True)))}.db")
    calls = []
    _fake_agent(monkeypatch, calls)

    async def _probe():
        from backend.automations import execute_automation
        from backend.database import AsyncSessionLocal
        from backend.models import Automation

        await _seed_auto("auto-invalid", {
            "model": "mock::weak", "task": "summarise", **config})
        async with AsyncSessionLocal() as db:
            auto = await db.get(Automation, "auto-invalid")
            return await execute_automation(auto, db)

    result = _run(_probe())
    assert calls == [], (config, result)
    assert result["ok"] is False, result
    assert result["model_invoked"] is False
    _auto, runs = _run(_auto_state("auto-invalid"))
    assert len(runs) == 1 and runs[0].model_invoked is False


# ---------------------------------------------------------------------------
# Budget/spend siblings
# ---------------------------------------------------------------------------

def test_record_run_spend_accumulates_atomically(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p29-spend.db")

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import RunBudget, record_run_spend

        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(RunBudget(id="bud-p29", user_id="user-p29",
                             scope="global", scope_id="",
                             token_cap=10_000, cost_cap_usd=100.0,
                             hard_stop=True))
            await db.commit()
        await asyncio.gather(*(
            record_run_spend("user-p29", "global", None, 10, 0.5)
            for _ in range(8)))
        # Non-finite amounts never enter the ledger.
        await record_run_spend("user-p29", "global", None,
                               5, float("inf"))
        await record_run_spend("user-p29", "global", None,
                               5, float("nan"))
        async with AsyncSessionLocal() as db:
            row = await db.get(RunBudget, "bud-p29")
            return row.spent_tokens, row.spent_cost_usd

    tokens, cost = _run(_probe())
    assert tokens == 80, tokens
    assert cost == pytest.approx(4.0), cost


@pytest.mark.parametrize("caps", [
    # NaN cannot be stored (SQLite writes NULL, the column is
    # NOT NULL); infinity and negatives can, and never fired.
    {"cost_cap_usd": float("inf")},
    {"cost_cap_usd": -5.0},
    {"token_cap": -5},
])
def test_stored_invalid_hard_stop_budget_fails_closed(
        tmp_path, monkeypatch, caps):
    _db_client(tmp_path, monkeypatch,
               f"p29-budget-{abs(hash(json.dumps(caps, sort_keys=True)))}.db")

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import RunBudget, check_budget

        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(RunBudget(id="bud-bad", user_id="user-p29",
                             scope="global", scope_id="",
                             hard_stop=True, **caps))
            await db.commit()
            return await check_budget(db, "user-p29", "global")

    verdict = _run(_probe())
    assert verdict.allowed is False, (caps, verdict)
    assert "not a valid" in verdict.reason, verdict.reason


def test_inline_trigger_task_respects_global_budget(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p29-trigger.db")
    calls = []
    _fake_agent(monkeypatch, calls)

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import (
            RunBudget,
            RunTrigger,
            _execute_trigger_target,
        )

        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(RunBudget(id="bud-trig", user_id="user-p29",
                             scope="global", scope_id="",
                             token_cap=100, spent_tokens=100,
                             hard_stop=True))
            trigger = RunTrigger(
                id="trig-p29", user_id="user-p29", name="T", kind="api",
                target_kind="agent_task",
                config_json=json.dumps(
                    {"task": "do it", "model": "mock::weak"}))
            db.add(trigger)
            await db.commit()
            with pytest.raises(RuntimeError, match="[Bb]udget"):
                await _execute_trigger_target(db, trigger, None)
            # Non-text shapes refuse plainly, never crash raw.
            trigger.config_json = json.dumps(
                {"task": ["do"], "model": 5})
            await db.commit()
            with pytest.raises(RuntimeError, match="empty|text"):
                await _execute_trigger_target(db, trigger, None)

    _run(_probe())
    assert calls == []


# ---------------------------------------------------------------------------
# Standing rule: email never auto-sends
# ---------------------------------------------------------------------------

def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
