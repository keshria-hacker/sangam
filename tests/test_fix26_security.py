"""FIX26-SEC (fix-and-perfect round 26, worker D): regression pins.

Defects found by the sweep and fixed here:
1. Chat approval wait: an Allow landing after the last poll but
   before the timeout claim was reported as a denial; a cancelled
   turn left its approval pending in the tray/telling.
2. Hook approval queue: pending requests never expired — five
   stale heads blocked every new request into fallback, and a
   decision could land long after the agent fell back.
3. Phone-approval store: a corrupt expiry crashed issue/consume,
   NaN/inf/missing expiry never expired, one bad row emptied the
   store, and spent tokens appended forever.
4. Durable tasks: complete/fail were not claim-owner scoped (a
   stale worker could finish the re-claimed worker's run), and a
   claimed row with NULL claimed_at was never reconciled.
5. Telling: ack/ack-all could dismiss a telling upgraded since
   the read, unseen at its new level; two polls could both
   escalate (re-told twice, breaking re-told-once).
6. PAT doors: telling settings/ack/spoken, memory review,
   proposal reject/rollback, calendar/watched-folder sync, and
   browser form-review mint were admin-lite reachable.
7. Secret scrub: reversed OTP forms, seed/recovery words,
   device PIN labels; PII: GSTIN.

SAFETY: synthetic secrets only, built dynamically; no network.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _setup_db(tmp_path, monkeypatch, name="fix26.db"):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


# ---------------------------------------------------------------------------
# 6. PAT doors
# ---------------------------------------------------------------------------

def test_pat_telling_memory_proposal_sync_doors_closed():
    from backend.account_security import pat_allows

    blocked = [
        ("PUT", "/api/telling/settings"),
        ("POST", "/api/telling/ack-all"),
        ("POST", "/api/telling/spoken"),
        ("POST", "/api/telling/ev-1/ack"),
        ("POST", "/api/memory/mem-1/review"),
        ("POST", "/api/ledgers/improvement/proposals/p-1/reject"),
        ("POST", "/api/ledgers/improvement/proposals/p-1/rollback"),
        ("POST", "/api/eval-suites/s-1/proposals/p-1/reject"),
        ("POST", "/api/eval-suites/s-1/proposals/p-1/rollback"),
        ("POST", "/api/calendar/subscriptions/sub-1/sync"),
        ("POST", "/api/knowledge/watched-folders/src-1/sync"),
        ("POST", "/api/knowledge/watched-folders/src-1/check"),
        ("POST", "/api/security/runs/run-1/browser/review"),
    ]
    for method, path in blocked:
        assert pat_allows(["admin-lite"], method, path) is False, path
        assert pat_allows(["admin-lite"], method,
                          path.replace("/api/", "/api/v1/", 1)) is False
    # Reads and ordinary admin-lite writes unchanged.
    assert pat_allows(["admin-lite"], "GET", "/api/telling/settings")
    assert pat_allows(["read"], "GET", "/api/telling/digest")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["notify"], "POST", "/api/notify")


# ---------------------------------------------------------------------------
# 7. Secret scrub + PII
# ---------------------------------------------------------------------------

def test_scrub_reversed_otp_seed_words_device_pin():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets_and_pii

    code = "483" + "920"
    samples = [
        f"{code} is your OTP",
        f"{code} is your verification code",
        f"Your code is {code}",
        f"Use code {code} to sign in",
        f"confirmation code: {code}",
        f"otp for login is {code} do not share",
        "seed words: abandon ability able about above absent "
        "absorb abstract absurd abuse access accident",
        "recovery words: abandon ability able about above absent "
        "absorb abstract absurd abuse access accident",
        "mpin: 123456",
        "screen lock pin 1234",
        "phone unlock code is 123456",
        "windows hello pin 1234",
    ]
    for sample in samples:
        for scrub in (redact_secrets_and_pii, redact_error_message):
            out = scrub(sample)
            assert code not in out, (sample, out)
            assert "abandon ability" not in out, (sample, out)
            assert "123456" not in out, (sample, out)
    # Ordinary sentences survive.
    for sample in ("your code is ready", "unlock code is required",
                   "the seed words are listed in the manual",
                   "confirmation code is required"):
        assert redact_secrets_and_pii(sample) == sample, sample
    # GSTIN is PII-redacted whole.
    gstin = "22" + "ABCDE1234F" + "1Z5"
    assert gstin not in redact_secrets_and_pii(f"gstin {gstin}")


# ---------------------------------------------------------------------------
# 2 + 3. Hook queue expiry, phone token store
# ---------------------------------------------------------------------------

def test_hook_queue_stale_pending_expires():
    from backend.hook_monitor import ApprovalQueue

    queue = ApprovalQueue()
    stale = [queue.enqueue("s", "agent", "tool", f"cmd{i}")
             for i in range(5)]
    for item in stale:
        item.created_at = time.time() - 10000
    assert queue.pending() == []
    assert all(item.status == "expired" for item in stale)
    # A stale head can no longer be decided, and new work queues.
    assert queue.decide(stale[0].id, "allow")["ok"] is False
    fresh = queue.enqueue("s", "agent", "tool", "new")
    assert fresh.status == "pending"
    assert queue.decide(fresh.id, "allow")["ok"] is True


def test_phone_token_corrupt_rows_fail_closed_alone(tmp_path):
    from backend.phone_approval import PhoneApprovalStore, _tokens_from_raw

    good = {"id": "pa-good", "approval_id": "a1", "token_hash": "h1",
            "fingerprint": "f1", "used": False,
            "created_at": time.time(), "expires_at": time.time() + 600}
    raw = [good,
           {**good, "id": "pa-soon", "expires_at": "soon"},
           {**good, "id": "pa-nan", "expires_at": float("nan")},
           {**good, "id": "pa-inf", "expires_at": float("inf")},
           {k: v for k, v in good.items() if k != "expires_at"},
           {**good, "id": "pa-used", "used": "false"},
           "not-a-dict"]
    tokens = _tokens_from_raw(raw)
    assert [t.id for t in tokens] == ["pa-good"]
    assert _tokens_from_raw("junk") == []

    # Issue/consume still work with a corrupt row in the file, and
    # spent history is pruned on issue.
    store_path = tmp_path / "phone.json"
    store = PhoneApprovalStore(store_path)
    issued = store.issue("a1", "tool", "cmd", "sess")
    result = store.consume(issued["token"], "a1", "tool", "cmd",
                           "allow", "sess")
    assert result["ok"] is True
    for i in range(5):
        store._tokens.append(type(store._tokens[0])(
            id=f"pa-old-{i}", approval_id="a", token_hash=f"h{i}",
            fingerprint="f", used=True,
            created_at=time.time() - 10000,
            expires_at=time.time() - 9000))
    store.issue("a2", "tool", "cmd", "sess")
    assert all(not t.expired for t in store._tokens)


# ---------------------------------------------------------------------------
# 1. Chat approval wait
# ---------------------------------------------------------------------------

def test_chat_approval_allow_at_timeout_is_honoured(monkeypatch):
    from backend.agent_runtime.approval import CHANNEL
    from backend.providers import _chat_approval

    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "0.3")
    tool = SimpleNamespace(name="delete_note", arguments={}, id="c1")

    async def _run():
        async def _approve_late():
            await asyncio.sleep(0.35)
            pending = CHANNEL.pending(owner_id="fix26-user",
                                      filter_owner=True)
            assert pending
            CHANNEL.decide(pending[0].id, True, source="chat",
                           owner_id="fix26-user", filter_owner=True)

        task = asyncio.create_task(_approve_late())
        allowed = await _chat_approval(tool, db=None,
                                       user_id="fix26-user")
        await task
        return allowed

    assert asyncio.run(_run()) is True


def test_chat_approval_cancel_closes_tray_item(monkeypatch):
    from backend.agent_runtime.approval import CHANNEL
    from backend.providers import _chat_approval

    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "30")
    tool = SimpleNamespace(name="delete_note", arguments={}, id="c2")

    async def _run():
        task = asyncio.create_task(_chat_approval(
            tool, db=None, user_id="fix26-cancel"))
        await asyncio.sleep(0.1)
        pending = CHANNEL.pending(owner_id="fix26-cancel",
                                  filter_owner=True)
        assert len(pending) == 1
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return CHANNEL.get(pending[0].id)

    item = asyncio.run(_run())
    assert item.status == "denied"
    assert CHANNEL.pending(owner_id="fix26-cancel",
                           filter_owner=True) == []


# ---------------------------------------------------------------------------
# 4. Durable tasks
# ---------------------------------------------------------------------------

def test_durable_complete_fail_claim_owner_and_null_reconcile(
        tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    async def _run():
        from backend.database import AsyncSessionLocal
        from backend.durable_tasks import (
            claim_specific_task,
            complete_task,
            enqueue_task,
            fail_task,
            get_task,
            reconcile_stale_tasks,
        )

        async with AsyncSessionLocal() as db:
            row = await enqueue_task(db, user_id="u1", kind="agent",
                                     title="t", payload={"task": "x"})
            claimed = await claim_specific_task(
                db, task_id=row.id, user_id="u1", worker_id="w-a")
            assert claimed is not None
            # A stale/other worker cannot finish this claim.
            assert await complete_task(
                db, task_id=row.id, user_id="u1",
                worker_id="w-b") is False
            assert await fail_task(
                db, task_id=row.id, user_id="u1", error="boom",
                worker_id="w-b") is None
            fresh = await get_task(db, task_id=row.id, user_id="u1")
            assert fresh.status == "claimed"
            assert fresh.claimed_by == "w-a"
            assert fresh.attempts == 0
            # The claim owner still can.
            assert await complete_task(
                db, task_id=row.id, user_id="u1",
                worker_id="w-a") is True

            # NULL claimed_at reconciles instead of sticking forever.
            row2 = await enqueue_task(db, user_id="u1", kind="agent",
                                      title="t2", payload={"task": "y"})
            await claim_specific_task(db, task_id=row2.id,
                                      user_id="u1", worker_id="w-a")
            stuck = await get_task(db, task_id=row2.id, user_id="u1")
            stuck.claimed_at = None
            await db.commit()
        assert await reconcile_stale_tasks() == 1
        async with AsyncSessionLocal() as db:
            fresh = await get_task(db, task_id=row2.id, user_id="u1")
            assert fresh.status == "queued"
            assert fresh.claimed_by is None

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 5. Telling ack / escalate
# ---------------------------------------------------------------------------

def test_telling_ack_and_escalate_conditional(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch, "fix26-telling.db")

    async def _run():
        from backend.database import AsyncSessionLocal
        from backend.telling import (
            acknowledge,
            escalate_due,
            load_prefs,
            tell,
        )

        noon = datetime(2026, 12, 19, 12, 0)
        async with AsyncSessionLocal() as db:
            prefs, _blob = await load_prefs(db, "u1")
            event, created, _ = await tell(
                db, user_id="u1", source="budget",
                importance="needs-you", title="Budget warning",
                dedupe_key="budget:daily:2026-12-19", now=noon,
                prefs=prefs)
            assert created
            await db.commit()
            event_id = event.id

            # Escalation claims once; a second poll re-tells nothing.
            later = noon + timedelta(hours=5)
            due = await escalate_due(db, user_id="u1", prefs=prefs,
                                     now=later)
            await db.commit()
            assert [e.id for e in due] == [event_id]
            assert await escalate_due(db, user_id="u1", prefs=prefs,
                                      now=later) == []

            # Ack still works at the level that was read.
            acked = await acknowledge(db, user_id="u1",
                                      event_id=event_id, now=later)
            await db.commit()
            assert acked.status == "acknowledged"
            # Idempotent, owner-scoped.
            again = await acknowledge(db, user_id="u1",
                                      event_id=event_id, now=later)
            assert again.status == "acknowledged"
            assert await acknowledge(db, user_id="other",
                                     event_id=event_id) is None

    asyncio.run(_run())


def test_telling_ack_loses_to_upgrade():
    """The conditional update is the guard: when it matches no row
    (importance changed since the read), the upgraded telling is
    returned still pending instead of acknowledged unseen."""
    from backend.telling import acknowledge

    event = SimpleNamespace(id="ev-1", user_id="u1", status="pending",
                            importance="needs-you",
                            acknowledged_at=None, ack_via="",
                            updated_at=None)
    statements = []

    class _FakeDb:
        async def get(self, _model, _id):
            return event

        async def execute(self, statement):
            statements.append(str(statement))
            return SimpleNamespace(rowcount=0)

        async def flush(self):
            pass

        async def refresh(self, row):
            row.importance = "urgent"
            row.status = "pending"

    result = asyncio.run(acknowledge(_FakeDb(), user_id="u1",
                                     event_id="ev-1"))
    assert result.status == "pending"
    assert result.importance == "urgent"
    assert "importance" in statements[0]
