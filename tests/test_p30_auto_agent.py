"""P30-AUTO-AGENT: global budget estimate-then-record is closed.

Failing-first findings pinned here (the P29 leftover): the run
budget gate (agent / project / global scopes) checked a worst-case
estimate against the ledger, then recorded actual spend at run
close — two concurrent runs could both pass the check before
either recorded, and together spend past a hard-stop cap. Runs now
reserve their worst-case estimate atomically before the model call
and settle the reservation with actual usage at close (exactly
once; a crashed run's reservation expires instead of blocking the
budget forever).

Siblings in the same class: automation agent runs and inline
trigger tasks checked the global budget but never recorded their
spend into it at all; crew start checked without an estimate and
crew worker reruns did not check at all; duplicate budget rows for
one scope (no unique constraint) made the gate read one arbitrary
row while spend landed on another.
Email still has NO send tool (pinned below).
"""
from __future__ import annotations

import asyncio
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


async def _seed_user(db, user_id="user-p30"):
    from backend.models import User

    db.add(User(id=user_id, username=user_id.replace("-", "_"),
                password_salt="00", password_hash="x"))
    await db.commit()
    return user_id


async def _seed_budget(budget_id="bud-p30", **kw):
    from backend.database import AsyncSessionLocal
    from backend.run_guardrails import RunBudget

    async with AsyncSessionLocal() as db:
        await _seed_user(db)
        db.add(RunBudget(id=budget_id, user_id="user-p30",
                         scope="global", scope_id="", **kw))
        await db.commit()


async def _budget_state(budget_id="bud-p30"):
    from backend.database import AsyncSessionLocal
    from backend.run_guardrails import RunBudget

    async with AsyncSessionLocal() as db:
        row = await db.get(RunBudget, budget_id)
        return row.spent_tokens, row.spent_cost_usd


# ---------------------------------------------------------------------------
# Reservation core
# ---------------------------------------------------------------------------

def test_concurrent_reservations_cannot_overshoot_token_cap(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p30-reserve.db")

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import (
            check_budget,
            reserve_budget,
            settle_budget_reservations,
        )

        await _seed_budget(token_cap=1000, cost_cap_usd=0.0,
                           hard_stop=True)
        verdicts = await asyncio.gather(*(
            reserve_budget("user-p30", "global", None,
                           estimated_tokens=600,
                           estimated_cost_usd=None)
            for _ in range(4)))
        allowed = [v for v in verdicts if v.allowed]
        # A plain check (non-reserving path) also sees the in-flight
        # reservation: spent 0 + reserved 600 + estimate 600 > cap.
        async with AsyncSessionLocal() as db:
            plain = await check_budget(
                db, "user-p30", "global", None, estimated_tokens=600)
        # Settle the winner with actual usage; a second settle of
        # the same reservation must not double-record.
        await settle_budget_reservations(
            allowed[0].reservation_ids, actual_tokens=100,
            actual_cost_usd=0.0)
        await settle_budget_reservations(
            allowed[0].reservation_ids, actual_tokens=100,
            actual_cost_usd=0.0)
        spent = await _budget_state()
        # Headroom is back: 100 spent + 600 estimate fits the cap.
        again = await reserve_budget(
            "user-p30", "global", None, estimated_tokens=600,
            estimated_cost_usd=None)
        await settle_budget_reservations(
            again.reservation_ids, actual_tokens=0, actual_cost_usd=0.0)
        return verdicts, plain, spent, again

    verdicts, plain, spent, again = _run(_probe())
    assert sum(1 for v in verdicts if v.allowed) == 1, verdicts
    assert all("did not start" in v.reason
               for v in verdicts if not v.allowed), verdicts
    assert plain.allowed is False, plain
    assert spent == (100, 0.0), spent
    assert again.allowed is True, again
    assert _run(_budget_state()) == (100, 0.0)


def test_reservation_cost_axis_warn_only_and_no_budget(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p30-cost.db")

    async def _probe():
        from backend.run_guardrails import (
            reserve_budget,
            settle_budget_reservations,
        )

        # No budget row: allowed, nothing reserved.
        none = await reserve_budget(
            "user-p30", "global", None, estimated_tokens=10,
            estimated_cost_usd=1.0)
        await _seed_budget(token_cap=0, cost_cap_usd=1.0,
                           hard_stop=True, spent_cost_usd=0.5)
        over = await reserve_budget(
            "user-p30", "global", None, estimated_tokens=10,
            estimated_cost_usd=0.6)
        fits = await reserve_budget(
            "user-p30", "global", None, estimated_tokens=10,
            estimated_cost_usd=0.5)
        await settle_budget_reservations(
            fits.reservation_ids, actual_tokens=5, actual_cost_usd=0.25)
        # Unknown price (None) cannot prove a cost crossing; the
        # token axis still reserves.
        unknown = await reserve_budget(
            "user-p30", "global", None, estimated_tokens=10,
            estimated_cost_usd=None)
        await settle_budget_reservations(
            unknown.reservation_ids, actual_tokens=0, actual_cost_usd=0.0)
        return none, over, fits, unknown

    none, over, fits, unknown = _run(_probe())
    assert none.allowed and none.reservation_ids == ()
    assert over.allowed is False and "spending limit" in over.reason, over
    assert fits.allowed and fits.reservation_ids, fits
    assert unknown.allowed, unknown
    tokens, cost = _run(_budget_state())
    assert tokens == 5 and cost == pytest.approx(0.75)


def test_warn_only_budget_reserves_but_never_refuses(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p30-warn.db")

    async def _probe():
        from backend.run_guardrails import (
            reserve_budget,
            settle_budget_reservations,
        )

        await _seed_budget(token_cap=100, hard_stop=False,
                           spent_tokens=90)
        verdict = await reserve_budget(
            "user-p30", "global", None, estimated_tokens=600,
            estimated_cost_usd=None)
        await settle_budget_reservations(
            verdict.reservation_ids, actual_tokens=50,
            actual_cost_usd=0.0)
        return verdict

    verdict = _run(_probe())
    assert verdict.allowed is True, verdict
    assert verdict.warning, verdict
    assert _run(_budget_state()) == (140, 0.0)


def test_invalid_hard_stop_budget_reservation_fails_closed(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p30-invalid.db")

    async def _probe():
        from backend.run_guardrails import reserve_budget

        await _seed_budget(cost_cap_usd=float("inf"), hard_stop=True)
        return await reserve_budget(
            "user-p30", "global", None, estimated_tokens=10,
            estimated_cost_usd=0.1)

    verdict = _run(_probe())
    assert verdict.allowed is False, verdict
    assert "not a valid" in verdict.reason, verdict


def test_expired_reservation_stops_blocking_but_settle_still_records(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p30-expire.db")

    async def _probe():
        from datetime import UTC, datetime, timedelta

        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import (
            BudgetReservation,
            reserve_budget,
            settle_budget_reservations,
        )
        from sqlalchemy import update

        await _seed_budget(token_cap=1000, hard_stop=True)
        crashed = await reserve_budget(
            "user-p30", "global", None, estimated_tokens=900,
            estimated_cost_usd=None)
        assert crashed.allowed
        # The run crashed: its reservation ages past the TTL.
        async with AsyncSessionLocal() as db:
            await db.execute(update(BudgetReservation).values(
                created_at=datetime.now(UTC) - timedelta(days=2)))
            await db.commit()
        fresh = await reserve_budget(
            "user-p30", "global", None, estimated_tokens=900,
            estimated_cost_usd=None)
        # The crashed run finally settles (or is reconciled): its
        # actual spend still lands exactly once.
        await settle_budget_reservations(
            crashed.reservation_ids, actual_tokens=10,
            actual_cost_usd=0.0)
        await settle_budget_reservations(
            crashed.reservation_ids, actual_tokens=10,
            actual_cost_usd=0.0)
        await settle_budget_reservations(
            fresh.reservation_ids, actual_tokens=0, actual_cost_usd=0.0)
        return fresh

    fresh = _run(_probe())
    assert fresh.allowed is True, fresh
    assert _run(_budget_state()) == (10, 0.0)


def test_duplicate_budget_rows_tightest_wins_and_spend_lands_on_both(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p30-dupe.db")

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import (
            RunBudget,
            record_run_spend,
            reserve_budget,
        )

        await _seed_budget("bud-loose", token_cap=10_000,
                           hard_stop=True)
        async with AsyncSessionLocal() as db:
            db.add(RunBudget(id="bud-tight", user_id="user-p30",
                             scope="global", scope_id="",
                             token_cap=100, hard_stop=True))
            await db.commit()
        verdict = await reserve_budget(
            "user-p30", "global", None, estimated_tokens=600,
            estimated_cost_usd=None)
        await record_run_spend("user-p30", "global", None, 10, 0.0)
        return verdict

    verdict = _run(_probe())
    assert verdict.allowed is False, verdict
    assert _run(_budget_state("bud-loose")) == (10, 0.0)
    assert _run(_budget_state("bud-tight")) == (10, 0.0)


# ---------------------------------------------------------------------------
# Entry paths: automations + inline triggers reserve and record
# ---------------------------------------------------------------------------

def _usage_agent(monkeypatch, calls, delay=0.0):
    from backend import code_agent

    async def fake_run_agent(task, model_id, db, user_id=None,  # noqa: PLR0917
                             max_iterations=5, on_usage_detail=None,
                             **kwargs):
        calls.append(task)
        if delay:
            await asyncio.sleep(delay)
        if on_usage_detail is not None:
            on_usage_detail({"total_tokens": 123, "cost_usd": 0.01})
        yield SimpleNamespace(kind="answer", content="All done.")

    monkeypatch.setattr(code_agent, "run_agent", fake_run_agent)


def test_concurrent_automations_share_one_global_budget(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p30-auto.db")
    calls = []
    _usage_agent(monkeypatch, calls, delay=0.4)

    async def _probe():
        from backend.automations import execute_automation
        from backend.database import AsyncSessionLocal
        from backend.models import Automation

        # Worst-case estimate per run: prompt*5 + 5*4096 output
        # ~= 20.5k tokens. Cap 25k fits one run, never two at once.
        await _seed_budget(token_cap=25_000, hard_stop=True)
        async with AsyncSessionLocal() as db:
            for auto_id in ("auto-a", "auto-b"):
                db.add(Automation(
                    id=auto_id, user_id="user-p30", name=auto_id,
                    trigger="daily", action="agent",
                    config_json=json.dumps(
                        {"model": "mock::weak", "task": "summarise"}),
                    enabled=True))
            await db.commit()

        async def _attempt(auto_id):
            async with AsyncSessionLocal() as db:
                auto = await db.get(Automation, auto_id)
                try:
                    return await execute_automation(auto, db)
                except Exception as exc:  # noqa: BLE001 — asserted below
                    return {"ok": False, "status": "raised",
                            "error": str(exc)}

        return await asyncio.gather(_attempt("auto-a"),
                                    _attempt("auto-b"))

    outcomes = _run(_probe())
    assert len(calls) == 1, (outcomes, calls)
    statuses = sorted(o.get("status") for o in outcomes)
    assert statuses == ["budget_blocked", "completed"], outcomes
    # The winning run's actual usage landed in the global ledger
    # (automation runs previously never recorded spend there).
    tokens, cost = _run(_budget_state())
    assert tokens == 123 and cost == pytest.approx(0.01)


def test_inline_trigger_task_records_global_spend(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p30-trigger.db")
    calls = []
    _usage_agent(monkeypatch, calls)

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import RunTrigger, _execute_trigger_target

        await _seed_budget(token_cap=100_000, hard_stop=True)
        async with AsyncSessionLocal() as db:
            trigger = RunTrigger(
                id="trig-p30", user_id="user-p30", name="T", kind="api",
                target_kind="agent_task",
                config_json=json.dumps(
                    {"task": "do it", "model": "mock::weak"}))
            db.add(trigger)
            await db.commit()
            return await _execute_trigger_target(db, trigger, None)

    _run(_probe())
    assert len(calls) == 1
    tokens, cost = _run(_budget_state())
    assert tokens == 123 and cost == pytest.approx(0.01)


def test_budget_list_shows_in_flight_reservation(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p30-list.db")
    creds = {"username": "p30_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    created = client.post(
        "/api/run-budgets", headers=headers,
        json={"scope": "global", "token_cap": 1000, "hard_stop": True})
    assert created.status_code == 201, created.text

    async def _reserve():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from backend.run_guardrails import reserve_budget
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User).where(
                User.username == "p30_user"))).scalars().first()
        return await reserve_budget(
            user.id, "global", None, estimated_tokens=600,
            estimated_cost_usd=None)

    verdict = _run(_reserve())
    assert verdict.allowed and verdict.reservation_ids
    listed = client.get("/api/run-budgets", headers=headers)
    assert listed.status_code == 200, listed.text
    budget = listed.json()["budgets"][0]
    assert budget["spent_tokens"] == 0
    assert budget["reserved_tokens"] == 600, budget


def test_infinite_budget_cap_refused_at_save(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p30-inf.db")
    creds = {"username": "p30_inf", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"],
               "Content-Type": "application/json"}
    # JSON 1e999 parses to infinity in Python: a cap that can
    # never fire must not be stored.
    r = client.post(
        "/api/run-budgets", headers=headers,
        content='{"scope": "global", "cost_cap_usd": 1e999,'
                ' "hard_stop": true}')
    assert r.status_code == 422, r.text


# ---------------------------------------------------------------------------
# Standing rule: email never auto-sends
# ---------------------------------------------------------------------------

def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
