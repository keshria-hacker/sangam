"""P3-66 — Gotify push notifications: opt-in channel, per-event toggles,
delivery log (pattern only; no gotify code reused).

API tests use the sync TestClient pattern from
test_scheduled_notifications.py; DB seeding/counting goes through
AsyncSessionLocal in asyncio.run, the same file DB. The outbound HTTP
transport is stubbed at ``backend.gotify._http_post`` — no real network.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

# P3-29 precedent: the token is stored encrypted (Fernet), so the
# suite needs a MASTER_KEY — generated per test module, never a real key.
from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from sqlalchemy import select

TOKEN = "tok-abcdefghijklmnop-1234567890"
SERVER = "https://gotify.example.com"


# ---------------------------------------------------------------------------
# Harness (mirrors tests/test_scheduled_notifications.py)
# ---------------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p366-test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p366_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="p366_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(User).where(User.username == username))).scalars().first()
        return row.id


def _configure(client, h, events=None, server=SERVER, token=TOKEN):
    r = client.put(
        "/api/notifications/gotify",
        json={
            "server_url": server,
            "token": token,
            "events": events
            if events is not None
            else {
                "run_finished": True,
                "run_failed": True,
                "agent_needs_input": True,
                "scheduled_task_done": True,
            },
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    return r.json()


class _StubTransport:
    """A stub HTTP transport: records calls, returns a canned status."""

    def __init__(self, status=200, fail_exc=None):
        self.calls: list[dict] = []
        self.status = status
        self.fail_exc = fail_exc

    async def __call__(self, url, json_body):
        self.calls.append({"url": url, "json": json_body})
        if self.fail_exc is not None:
            raise self.fail_exc
        return self.status, '{"ok": true}'


def _stub(monkeypatch, transport):
    import backend.gotify as mod

    monkeypatch.setattr(mod, "_http_post", transport)


async def _attempts(user_id):
    from backend.database import AsyncSessionLocal
    from backend.gotify import GotifyDeliveryAttempt

    async with AsyncSessionLocal() as db:
        rows = (
            (
                await db.execute(
                    select(GotifyDeliveryAttempt).where(GotifyDeliveryAttempt.user_id == user_id)
                )
            )
            .scalars()
            .all()
        )
        return list(rows)


async def _notes(user_id):
    from backend.database import AsyncSessionLocal
    from backend.models import Notification

    async with AsyncSessionLocal() as db:
        rows = (
            (await db.execute(select(Notification).where(Notification.user_id == user_id)))
            .scalars()
            .all()
        )
        return list(rows)


def _record(kind, user_id, dedup_key, title="Run done"):
    """Record one in-app notification (the Gotify hook runs inside)."""
    import asyncio as _asyncio

    from backend.database import AsyncSessionLocal
    from backend.notifications import record_notification

    async def _run():
        async with AsyncSessionLocal() as db:
            note = await record_notification(
                db,
                user_id=user_id,
                dedup_key=dedup_key,
                kind=kind,
                title=title,
                body="body text",
                source_type="workflow",
                source_id="wf-1",
            )
            await db.commit()
            return note

    return _asyncio.run(_run())


# ---------------------------------------------------------------------------
# Settings: validation, masking, toggles
# ---------------------------------------------------------------------------


def test_settings_validation_rejects_bad_url_empty_token_unknown_event(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    # Non-http(s) URL.
    r = client.put(
        "/api/notifications/gotify",
        json={
            "server_url": "ftp://gotify.example.com",
            "token": TOKEN,
            "events": {"run_finished": True},
        },
        headers=h,
    )
    assert r.status_code == 422, r.text
    # Empty host.
    r = client.put(
        "/api/notifications/gotify", json={"server_url": "https://", "token": TOKEN}, headers=h
    )
    assert r.status_code == 422, r.text
    # Credentials embedded in the URL.
    r = client.put(
        "/api/notifications/gotify",
        json={"server_url": "https://user:pass@gotify.example.com", "token": TOKEN},
        headers=h,
    )
    assert r.status_code == 422, r.text
    # Empty token on create.
    r = client.put("/api/notifications/gotify", json={"server_url": SERVER, "token": ""}, headers=h)
    assert r.status_code == 422, r.text
    # Unknown event type.
    r = client.put(
        "/api/notifications/gotify",
        json={"server_url": SERVER, "token": TOKEN, "events": {"carrier_pigeon": True}},
        headers=h,
    )
    assert r.status_code == 422, r.text
    # Non-boolean toggle.
    r = client.put(
        "/api/notifications/gotify",
        json={"server_url": SERVER, "token": TOKEN, "events": {"run_finished": "yes"}},
        headers=h,
    )
    assert r.status_code == 422, r.text


def test_token_masked_on_read_and_never_in_any_response(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    data = _configure(client, h)
    # First 6 + last 4, the provider-keys mask shape.
    assert data["token_masked"] == "tok-ab···7890"
    assert data["configured"] is True
    assert data["server_url"] == SERVER
    assert TOKEN not in client.get("/api/notifications/gotify", headers=h).text
    assert "token_encrypted" not in client.get("/api/notifications/gotify", headers=h).text
    # A PUT that omits the token keeps the stored one (same mask).
    r = client.put(
        "/api/notifications/gotify",
        json={"server_url": SERVER, "events": {"run_finished": False}},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["token_masked"] == "tok-ab···7890"
    assert r.json()["events"]["run_finished"] is False
    assert TOKEN not in r.text
    # A new token replaces the stored one.
    r = client.put(
        "/api/notifications/gotify",
        json={"server_url": SERVER, "token": "new-token-0123456789abcdef"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["token_masked"] == "new-to···cdef"
    assert "new-token-0123456789abcdef" not in r.text


def test_toggles_default_off_and_delete_removes_channel(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    # No events key at all: every toggle defaults off (opt-in).
    r = client.put(
        "/api/notifications/gotify", json={"server_url": SERVER, "token": TOKEN}, headers=h
    )
    assert r.status_code == 200, r.text
    # P3-74 (#55): matrix extended with backup/system events, still OFF.
    assert r.json()["events"] == {
        "run_finished": False,
        "run_failed": False,
        "agent_needs_input": False,
        "backup_succeeded": False,
        "backup_failed": False,
        "scheduled_task_done": False,
        "system_alert": False,
        "calendar_reminder": False,  # P7-8
    }
    r = client.delete("/api/notifications/gotify", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] is True
    assert client.get("/api/notifications/gotify", headers=h).json()["configured"] is False


# ---------------------------------------------------------------------------
# Outbound client: endpoint + payload shape, timeout, failures
# ---------------------------------------------------------------------------


def test_client_posts_correct_endpoint_and_payload(tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch)
    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    import backend.gotify as mod

    http_status, error = asyncio.run(
        mod.send_gotify_message(
            server_url="https://gotify.example.com/",
            token="tok123",
            title="Run done",
            message="The run finished.",
            priority=8,
        )
    )
    assert (http_status, error) == (200, None)
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call["url"] == "https://gotify.example.com/message?token=tok123"
    assert call["json"] == {"title": "Run done", "message": "The run finished.", "priority": 8}


def test_client_401_and_connection_failure_are_honest_failures(tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch)
    import backend.gotify as mod

    transport = _StubTransport(status=401)
    _stub(monkeypatch, transport)
    http_status, error = asyncio.run(
        mod.send_gotify_message(server_url=SERVER, token=TOKEN, title="T", message="M")
    )
    assert http_status == 401
    # P51B127-A: plain sentence, never bare "HTTP 401".
    assert "saved key" in error and "HTTP" not in error

    # A transport failure returns (None, reason) — never raises — and
    # the reason never carries the token-bearing URL.
    transport = _StubTransport(
        fail_exc=ConnectionError(f"connect to {SERVER}/message?token={TOKEN} failed")
    )
    _stub(monkeypatch, transport)
    http_status, error = asyncio.run(
        mod.send_gotify_message(server_url=SERVER, token=TOKEN, title="T", message="M")
    )
    assert http_status is None
    assert error is not None
    assert TOKEN not in error
    assert SERVER not in error
    assert "could not reach" in error  # P51B127-A plain


def test_client_applies_ten_second_timeout(tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch)
    import backend.gotify as mod
    import httpx

    seen: dict = {}

    class _FakeResponse:
        status_code = 200
        text = "{}"
        encoding = "utf-8"

        async def aiter_bytes(self):
            yield b"{}"

    class _FakeClient:
        def __init__(self, timeout=None, **kwargs):
            seen["timeout"] = timeout
            # P5-B: construction goes through the shared-SSL-context
            # factory, so a verified context is passed explicitly.
            seen["verify"] = kwargs.get("verify")

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        def stream(self, method, url, json=None):  # noqa: ARG002 — FIX8: sender streams with a body cap
            seen["url"] = url
            seen["method"] = method

            class _Stream:
                async def __aenter__(self):
                    return _FakeResponse()

                async def __aexit__(self, *exc):
                    return False

            return _Stream()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    http_status, _body = asyncio.run(
        mod._http_post_default(f"{SERVER}/message?token=x", {"title": "T"})
    )
    assert http_status == 200
    assert seen["timeout"] == 10.0
    import ssl

    assert isinstance(seen["verify"], ssl.SSLContext)
    assert mod.GOTIFY_TIMEOUT_SECONDS == 10.0


# ---------------------------------------------------------------------------
# Event wiring through record_notification
# ---------------------------------------------------------------------------


def test_wiring_delivers_when_on_not_when_off_or_unconfigured(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())
    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    _configure(
        client,
        h,
        events={
            "run_finished": True,
            "run_failed": False,
            "agent_needs_input": True,
            "scheduled_task_done": False,
        },
    )
    # run_finished ON: workflow_completed delivers, priority 5.
    _record("workflow_completed", uid, "wf:1")
    assert len(transport.calls) == 1
    assert transport.calls[0]["json"]["priority"] == 5
    assert transport.calls[0]["url"].startswith(f"{SERVER}/message?token=")
    # run_failed OFF: workflow_failed does not deliver.
    _record("workflow_failed", uid, "wf:2")
    assert len(transport.calls) == 1
    # agent_needs_input ON: workflow_attention delivers, priority 8.
    _record("workflow_attention", uid, "wf:3")
    assert len(transport.calls) == 2
    assert transport.calls[1]["json"]["priority"] == 8
    # scheduled_task_done OFF: automation_completed does not deliver.
    _record("automation_completed", uid, "au:1")
    assert len(transport.calls) == 2
    rows = asyncio.run(_attempts(uid))
    assert [(r.event_type, r.status, r.http_status) for r in rows] == [
        ("run_finished", "sent", 200),
        ("agent_needs_input", "sent", 200),
    ]
    # In-app notifications were recorded for all four events.
    assert len(asyncio.run(_notes(uid))) == 4


def test_wiring_unconfigured_user_delivers_nothing(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = asyncio.run(_user_id())
    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    _record("workflow_completed", uid, "wf:1")
    assert transport.calls == []
    assert asyncio.run(_attempts(uid)) == []


def test_wiring_unknown_kind_delivers_nothing(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())
    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    _configure(client, h)
    _record("something_else_entirely", uid, "xx:1")
    assert transport.calls == []
    assert asyncio.run(_attempts(uid)) == []
    assert len(asyncio.run(_notes(uid))) == 1


def test_wiring_dedup_does_not_redeliver(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())
    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    _configure(client, h)
    _record("workflow_completed", uid, "wf:1")
    _record("workflow_completed", uid, "wf:1")
    assert len(transport.calls) == 1
    assert len(asyncio.run(_notes(uid))) == 1
    assert len(asyncio.run(_attempts(uid))) == 1


def test_wiring_backfill_does_not_push(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())
    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    _configure(client, h)

    async def _backfill():
        from backend.database import AsyncSessionLocal
        from backend.notifications import record_notification

        async with AsyncSessionLocal() as db:
            await record_notification(
                db,
                user_id=uid,
                dedup_key="backfill:1",
                kind="workflow_completed",
                title="Old run",
                source_type="workflow",
                source_id="wf-1",
                deliver=False,
            )
            await db.commit()

    asyncio.run(_backfill())
    assert transport.calls == []
    assert asyncio.run(_attempts(uid)) == []
    assert len(asyncio.run(_notes(uid))) == 1


def test_delivery_failure_never_breaks_the_in_app_notification(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())
    _configure(client, h)
    # Transport failure: the in-app row is still recorded, the attempt
    # is a failed row with the real reason — and no token in it.
    transport = _StubTransport(
        fail_exc=ConnectionError(f"connect to {SERVER}/message?token={TOKEN} failed")
    )
    _stub(monkeypatch, transport)
    _record("workflow_completed", uid, "wf:1")
    assert len(asyncio.run(_notes(uid))) == 1
    rows = asyncio.run(_attempts(uid))
    assert len(rows) == 1
    assert rows[0].status == "failed"
    assert rows[0].http_status is None
    assert "could not reach" in (rows[0].error_summary or "")
    assert TOKEN not in (rows[0].error_summary or "")
    # 401: same shape, status recorded, plain reason (P51B127-A).
    transport = _StubTransport(status=401)
    _stub(monkeypatch, transport)
    _record("workflow_failed", uid, "wf:2")
    rows = asyncio.run(_attempts(uid))
    assert len(rows) == 2
    assert rows[1].status == "failed"
    assert rows[1].http_status == 401
    assert "saved key" in rows[1].error_summary
    assert len(asyncio.run(_notes(uid))) == 2


# ---------------------------------------------------------------------------
# Delivery log: contents, owner scoping, retention
# ---------------------------------------------------------------------------


def test_delivery_log_never_contains_the_token(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    _configure(client, h)
    uid = asyncio.run(_user_id())
    _record("workflow_completed", uid, "wf:1")
    r = client.get("/api/notifications/gotify/deliveries", headers=h)
    assert r.status_code == 200, r.text
    assert TOKEN not in r.text
    assert SERVER not in r.text
    row = r.json()["deliveries"][0]
    assert row["event_type"] == "run_finished"
    assert row["status"] == "sent"
    assert row["http_status"] == 200
    assert row["error_summary"] is None

    # Another account sees an empty log and no channel. Sangam is
    # single-account at the register endpoint (a second register 403s),
    # so the other account is seeded directly in the DB, the
    # test_scheduled_notifications.py pattern.
    async def _seed_other():
        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async with AsyncSessionLocal() as db:
            db.add(
                User(
                    username="p366_other",
                    password_salt="00",
                    password_hash=_hash_password("StrongPass123!", "00"),
                )
            )
            await db.commit()

    asyncio.run(_seed_other())
    r = client.post(
        "/api/auth/login",
        json={"username": "p366_other", "password": "StrongPass123!"},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    h2 = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-CSRF-Token": data["csrf_token"],
    }
    assert client.get("/api/notifications/gotify/deliveries", headers=h2).json()["deliveries"] == []
    assert client.get("/api/notifications/gotify", headers=h2).json()["configured"] is False


def test_delivery_log_retention_prunes_past_100(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    _configure(client, h)
    uid = asyncio.run(_user_id())
    for i in range(105):
        _record("workflow_completed", uid, f"wf:{i}")
    rows = asyncio.run(_attempts(uid))
    assert len(rows) == 100
    assert len(transport.calls) == 105


# ---------------------------------------------------------------------------
# Test action
# ---------------------------------------------------------------------------


def test_test_action_success_and_401(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    # Unconfigured: 404, never a fake success.
    r = client.post("/api/notifications/gotify/test", json={}, headers=h)
    assert r.status_code == 404, r.text
    _configure(client, h)
    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    r = client.post("/api/notifications/gotify/test", json={}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "http_status": 200}
    assert transport.calls[0]["json"] == {
        "title": "Sangam test notification",
        "message": "This is a test push notification from Sangam.",
        "priority": 5,
    }
    rows = asyncio.run(_attempts(asyncio.run(_user_id())))
    assert len(rows) == 1
    assert rows[0].event_type == "test"
    assert rows[0].status == "sent"
    # A stubbed 401 reports ok: false with the real reason.
    transport = _StubTransport(status=401)
    _stub(monkeypatch, transport)
    r = client.post("/api/notifications/gotify/test", json={}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is False and body["http_status"] == 401
    assert "saved key" in body["error"]  # P51B127-A plain
