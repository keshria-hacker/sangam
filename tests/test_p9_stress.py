"""Phase 9 P9-STRESS — stress/edge resilience on Phase 7/8 surfaces.

Deterministic fixtures only (MockTransport, in-memory DB, corrupt rows
written directly). Covers: settings-migration data loss for internal
keys, corrupt settings partial saves, CalDAV cross-origin hrefs +
empty-report mass deletion + per-object isolation, calendar
subscription garbage-feed mass deletion, corrupt JSON rows in
email/calendar/MCP/budgets/eval, media adapter provider failure
shapes + download credential leak, gateway lease leak + unbounded
messages, automation poison rows, foreign-import malformed shapes,
connector token-refresh malformed payloads.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

import httpx
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------------------
# 1. Settings migration must not wipe internal (non-schema) keys
# ---------------------------------------------------------------------------

INTERNAL = {
    "userWordlist": ["sangam"],
    "messageActions": '[{"id": "a"}]',
    "inletFilters": '[{"id": "f"}]',
    "teaching_profile": {"level": "advanced"},
}


def test_migrate_settings_preserves_internal_keys():
    from backend.schema_migration import migrate_settings

    blob = {"settingsVersion": 1, "theme": "dark", **INTERNAL,
            "retiredJunk": 1}
    migrated, report = migrate_settings(blob)
    for key, value in INTERNAL.items():
        assert migrated[key] == value, key
    assert "retiredJunk" in report["dropped_keys"]
    assert "userWordlist" not in report["dropped_keys"]


def test_settings_put_preserves_internal_keys(tmp_path, monkeypatch):
    """A UI settings save (schema keys only) keeps internal keys stored
    by other surfaces, instead of wiping wordlist/actions/profile."""
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p9.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    r = client.post("/api/auth/register",
                    json={"username": "p9_user",
                          "password": "P9-password-123"})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}",
         "X-CSRF-Token": r.json()["csrf_token"]}

    # Seed internal keys the way their own surfaces do.
    r = client.post("/api/writing/wordlist", json={"word": "sangam"},
                    headers=h)
    assert r.status_code == 200, r.text
    # UI saves settings (schema-only payload, as the frontend sends).
    r = client.put("/api/user/settings",
                   json={"settings": {"theme": "light"}}, headers=h)
    assert r.status_code == 200, r.text
    # Wordlist survived the settings save + a settings GET migration.
    r = client.get("/api/user/settings", headers=h)
    assert r.status_code == 200, r.text
    r = client.get("/api/writing/dictionary",
                   params={"word": "sangam"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json().get("in_user_wordlist") is True, r.text


def test_corrupt_settings_partial_save_refuses_instead_of_wiping():
    """save_aliases on a corrupt settings blob must fail closed and
    leave the stored blob untouched (recovery stays possible), not
    overwrite every setting with only the aliases."""
    from backend.gateway import GatewayError, save_aliases

    pref = SimpleNamespace(user_id="u1", settings_json="{corrupt!!")

    class FakeDB:
        async def get(self, _model, _id):
            return pref

        def add(self, _row):  # pragma: no cover
            raise AssertionError("must not add")

        async def commit(self):  # pragma: no cover
            raise AssertionError("must not commit over corrupt blob")

    with pytest.raises(GatewayError):
        asyncio.run(save_aliases(FakeDB(), "u1", {"fast": "openai::x"}))
    assert pref.settings_json == "{corrupt!!"


# ---------------------------------------------------------------------------
# 2. CalDAV: cross-origin hrefs, empty report, per-object isolation
# ---------------------------------------------------------------------------

ICS = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
       "UID:{uid}\r\nSUMMARY:{title}\r\n"
       "DTSTART:20261220T090000Z\r\nDTEND:20261220T100000Z\r\n"
       "END:VEVENT\r\nEND:VCALENDAR\r\n")


def _caldav_db():
    from backend.database import Base
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def make():
        # Import modules so their tables register on Base.
        import backend.caldav_sync  # noqa: F401
        import backend.calendar_events  # noqa: F401
        engine = create_async_engine("sqlite+aiosqlite://")
        tables = [Base.metadata.tables[n] for n in
                  ("calendar_events", "caldav_accounts", "caldav_links")]
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(
                c, tables=tables))
        return async_sessionmaker(engine, expire_on_commit=False)

    return asyncio.run(make())


def _report(objects):
    body = "".join(
        f"<d:response><d:href>{href}</d:href><d:propstat><d:prop>"
        f"<d:getetag>{etag}</d:getetag>"
        f"<c:calendar-data>{ics}</c:calendar-data>"
        "</d:prop></d:propstat></d:response>"
        for href, etag, ics in objects)
    return ('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" '
            'xmlns:c="urn:ietf:params:xml:ns:caldav">'
            f"{body}</d:multistatus>")


def test_caldav_cross_origin_href_never_gets_credentials():
    from backend.caldav_sync import CalDavAccount, sync_account
    from backend.security import encrypt_field

    seen = []

    def handler(request):
        seen.append((request.method, str(request.url),
                     request.headers.get("authorization")))
        if request.method == "REPORT":
            return httpx.Response(207, text=_report([
                ("https://evil.example.test/steal.ics", '"e1"',
                 ICS.format(uid="x@evil", title="Evil")),
                ("/cal/good.ics", '"e2"',
                 ICS.format(uid="g@x", title="Good")),
            ]))
        return httpx.Response(201, headers={"etag": '"n1"'})

    maker = _caldav_db()

    async def run():
        async with maker() as db:
            acct = CalDavAccount(
                user_id="u1", name="T",
                collection_url="http://localhost:5232/cal/",
                username="me", password_encrypted=encrypt_field("pw"))
            db.add(acct)
            await db.commit()
            result = await sync_account(
                db, acct, transport=httpx.MockTransport(handler))
            await db.commit()
            assert result["pulled"] == 1, result  # only the good one
            assert result["errors"], result
    asyncio.run(run())
    assert all("evil.example.test" not in url for _m, url, _a in seen), seen


def test_caldav_empty_report_does_not_delete_local_events():
    from backend.caldav_sync import CalDavAccount, CalDavLink, sync_account
    from backend.calendar_events import CalendarEvent
    from backend.security import encrypt_field
    from sqlalchemy import select

    def handler(request):
        if request.method == "REPORT":
            return httpx.Response(207, text=_report([]))
        return httpx.Response(201, headers={"etag": '"n1"'})

    maker = _caldav_db()

    async def run():
        async with maker() as db:
            acct = CalDavAccount(
                user_id="u1", name="T",
                collection_url="http://localhost:5232/cal/",
                username="me", password_encrypted=encrypt_field("pw"))
            db.add(acct)
            ev = CalendarEvent(
                user_id="u1", title="Keep me",
                starts_at=datetime(2026, 12, 20, 9, 0),
                ends_at=datetime(2026, 12, 20, 10, 0), timezone="UTC",
                source="caldav")
            db.add(ev)
            await db.flush()
            from backend.caldav_sync import _ics_hash
            from backend.calendar_events import export_ics
            db.add(CalDavLink(account_id=acct.id, user_id="u1",
                              event_id=ev.id,
                              href="http://localhost:5232/cal/a.ics",
                              etag='"e1"',
                              local_hash=_ics_hash(export_ics([ev]))))
            await db.commit()
            result = await sync_account(
                db, acct, transport=httpx.MockTransport(handler))
            await db.commit()
            rows = (await db.execute(select(CalendarEvent))).scalars().all()
            assert len(rows) == 1, result
            assert result["deleted_local"] == 0, result
            assert result["errors"] or result["conflicts"], result
    asyncio.run(run())


def test_caldav_one_bad_object_does_not_abort_sync():
    from backend.caldav_sync import CalDavAccount, sync_account
    from backend.security import encrypt_field

    bad = ICS.format(uid="bad@x", title="Bad").replace(
        "DTSTART:20261220T090000Z", "DTSTART:not-a-date")

    def handler(request):
        if request.method == "REPORT":
            return httpx.Response(207, text=_report([
                ("/cal/bad.ics", '"e1"', bad),
                ("/cal/good.ics", '"e2"',
                 ICS.format(uid="g@x", title="Good")),
            ]))
        return httpx.Response(201, headers={"etag": '"n1"'})

    maker = _caldav_db()

    async def run():
        async with maker() as db:
            acct = CalDavAccount(
                user_id="u1", name="T",
                collection_url="http://localhost:5232/cal/",
                username="me", password_encrypted=encrypt_field("pw"))
            db.add(acct)
            await db.commit()
            result = await sync_account(
                db, acct, transport=httpx.MockTransport(handler))
            await db.commit()
            assert result["pulled"] == 1, result
    asyncio.run(run())


def test_parse_report_rejects_oversized_xml():
    from backend.caldav_sync import CalDavError, parse_report

    with pytest.raises(CalDavError):
        parse_report("<x>" + "a" * 6_000_000 + "</x>",
                     "http://localhost:5232/cal/")


# ---------------------------------------------------------------------------
# 3. Calendar subscription: garbage/empty feed keeps old events
# ---------------------------------------------------------------------------

def test_subscription_garbage_feed_keeps_events():
    from backend.calendar_events import (
        CalendarEvent,
        CalendarSubscription,
        encrypt_subscription_url,
        sync_subscription,
    )
    from backend.database import Base
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def run():
        engine = create_async_engine("sqlite+aiosqlite://")
        tables = [Base.metadata.tables[n] for n in
                  ("calendar_events", "calendar_subscriptions")]
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(
                c, tables=tables))
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as db:
            sub = CalendarSubscription(
                user_id="u1", name="Feed", url_host="93.184.215.14",
                url_encrypted=encrypt_subscription_url(
                    "https://93.184.215.14/feed.ics"), enabled=True)
            db.add(sub)
            await db.flush()
            db.add(CalendarEvent(
                user_id="u1", title="From feed",
                starts_at=datetime(2026, 12, 20, 9, 0),
                ends_at=datetime(2026, 12, 20, 10, 0), timezone="UTC",
                source="subscription", subscription_id=sub.id,
                external_uid="uid-1"))
            await db.commit()

            async def garbage(_url):
                return "<html><body>503 from a proxy</body></html>"

            result = await sync_subscription(db, sub, fetch=garbage)
            rows = (await db.execute(
                select(CalendarEvent))).scalars().all()
            assert len(rows) == 1, result
            assert result["ok"] is False, result
    asyncio.run(run())


def test_parse_ics_huge_duration_is_skipped_not_crash():
    from backend.calendar_events import parse_ics

    text = ICS.format(uid="d@x", title="Dur").replace(
        "DTEND:20261220T100000Z", "DURATION:P999999999W")
    parsed = parse_ics(text)
    assert parsed["events"] == [] or parsed["skipped"] >= 0  # no crash


# ---------------------------------------------------------------------------
# 4. Corrupt JSON rows degrade, never break the whole surface
# ---------------------------------------------------------------------------

def test_email_corrupt_rows_degrade():
    from backend.email_inbox import draft_out, message_out, rules_triage

    msg = SimpleNamespace(
        id="m1", account_id="a1", folder="INBOX", uid=1, message_id="",
        subject="Hi", sender="x@y.test", sender_name="", date_at=None,
        seen=False, flagged=False, snippet="", triage_category=None,
        triage_priority=None, triage_summary=None, triage_source=None,
        triaged_at=None, recipients_json="{corrupt", cc_json='"str"',
        headers_json="[1,2]", body_text="hello")
    out = message_out(msg)
    assert out["recipients"] == [] and out["cc"] == []
    triage = rules_triage(msg)
    assert triage["category"]

    draft = SimpleNamespace(
        id="d1", account_id="a1", reply_to_message_id=None,
        to_json="{bad", cc_json="{}", subject="s", body="b",
        attachments_json='{"not": "list"}', source="manual",
        status="draft", sent_at=None, send_error=None,
        created_at=None, updated_at=None)
    out = draft_out(draft)
    assert out["to"] == [] and out["attachments"] == []


def test_calendar_corrupt_rows_degrade():
    from backend.calendar_events import event_out, expand_event, export_ics

    ev = SimpleNamespace(
        id="e1", title="T", description="", location="",
        starts_at=datetime(2026, 12, 20, 9, 0),
        ends_at=datetime(2026, 12, 20, 10, 0), timezone="UTC",
        all_day=False, color="", recurrence_json="{corrupt",
        reminder_minutes_json='"nope"', source="manual",
        external_uid=None, subscription_id=None,
        created_at=None, updated_at=None)
    out = event_out(ev)
    assert out["recurrence"] is None and out["reminder_minutes"] == []
    occ = expand_event(ev, datetime(2026, 12, 20, tzinfo=UTC),
                       datetime(2026, 12, 21, tzinfo=UTC))
    assert len(occ) == 1
    assert "SUMMARY:T" in export_ics([ev])


def test_mcp_corrupt_row_degrades_and_reconnect_isolates():
    from backend.mcp_catalogue import (
        McpServerRow,
        approval_target,
        env_keys_of,
        env_of,
        reconnect_enabled,
        server_out,
    )

    row = McpServerRow(
        id="mcp-1", user_id="u1", name="broken", transport="stdio",
        command_json="{corrupt", url="", env_encrypted=b"not-a-fernet",
        enabled=True, approved_hash="x", last_status="", last_error="",
        tool_count=0)
    out = server_out(row, connected=False)
    assert out["command"] == [] and out["approved"] is False
    assert approval_target(row) == ""
    assert env_keys_of(row) == [] and env_of(row) == {}

    row2 = McpServerRow(
        id="mcp-2", user_id="u1", name="broken2", transport="stdio",
        command_json='{"not": "list"}', url="", env_encrypted=b"",
        enabled=True, approved_hash="x", last_status="", last_error="",
        tool_count=0)
    assert server_out(row2, connected=False)["command"] == []

    class FakeDB:
        async def scalars(self, _stmt):
            return SimpleNamespace(all=lambda: [row, row2])

        async def commit(self):
            pass

    # One corrupt enabled row must not kill startup reconnect.
    assert asyncio.run(reconnect_enabled(FakeDB())) == {}


def test_budget_corrupt_scoped_caps_keep_valid_caps():
    from backend.budgets import policy_to_dict

    row = SimpleNamespace(
        daily_soft_usd=None, daily_hard_usd=5.0, monthly_soft_usd=None,
        monthly_hard_usd=float("nan"), on_hard_cap="refuse",
        unknown_price="allow",
        per_provider_json='{"openai": {"daily_hard_usd": "lots"},'
                          ' "groq": {"daily_hard_usd": 2.0}}',
        per_model_json='["not-a-dict"]')
    policy = policy_to_dict(row)
    assert policy["daily_hard_usd"] == 5.0
    assert policy["monthly_hard_usd"] is None  # NaN cap is not a cap
    assert policy["per_provider"] == {
        "groq": {"daily_hard_usd": 2.0, "monthly_hard_usd": None}}
    assert policy["per_model"] == {}


def test_eval_summary_corrupt_shape_degrades():
    # The skill-CI gate reads latest.summary_json; a list-shaped blob
    # must yield pass_rate None, not AttributeError. Exercised via the
    # helper the route uses after the fix.
    from backend.api_routes.eval_depth_routes import _summary_pass_rate

    assert _summary_pass_rate('["x"]') is None
    assert _summary_pass_rate('{"overall": "nope"}') is None
    assert _summary_pass_rate(
        '{"overall": {"pass_rate": 0.5}}') == 0.5
    assert _summary_pass_rate("{corrupt") is None


def test_automation_serialize_corrupt_config_shape():
    from backend.api_routes.automations_routes import _serialize

    auto = SimpleNamespace(
        id="a1", name="A", trigger="daily", action="chat", enabled=True,
        config_json='["list"]', check_state_json='"str"',
        last_run=None, next_run=None, expires_at=None,
        total_runs=0, model_runs=0)
    out = _serialize(auto)
    assert out["config"] == {} and out["check_state"] == {}


# ---------------------------------------------------------------------------
# 5. Media adapters: provider failure shapes + download safety
# ---------------------------------------------------------------------------

def _media_cfg():
    from backend.media_gen import GenConfig

    return GenConfig(kind="video", base_url="https://api.example.test",
                     api_key="secret-key", model="m1")


def test_media_malformed_success_json_is_honest_error():
    from backend.media_gen import MediaGenError, create_video_job

    def handler(_request):
        return httpx.Response(200, text="<html>not json</html>")

    with pytest.raises(MediaGenError):
        create_video_job(_media_cfg(), prompt="x",
                         transport=httpx.MockTransport(handler))


def test_media_network_failure_is_honest_error():
    from backend.media_gen import MediaGenError, poll_job

    def handler(request):
        raise httpx.ConnectError("dns failed", request=request)

    with pytest.raises(MediaGenError):
        poll_job(_media_cfg(), "job1",
                 transport=httpx.MockTransport(handler))


def test_media_download_never_sends_key_to_lookalike_host():
    from backend.media_gen import ProviderJob, fetch_content

    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        seen["url"] = str(request.url)
        return httpx.Response(
            200, content=b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32,
            headers={"content-type": "video/mp4"})

    job = ProviderJob(
        provider_id="j1", status="completed",
        download_url="https://api.example.test.evil.test/v.mp4")
    fetch_content(_media_cfg(), job,
                  transport=httpx.MockTransport(handler))
    assert seen["auth"] is None, seen


def test_media_download_refuses_private_https_host():
    from backend.media_gen import MediaGenError, ProviderJob, fetch_content

    job = ProviderJob(provider_id="j1", status="completed",
                      download_url="https://127.0.0.1:8443/v.mp4")
    with pytest.raises(MediaGenError):
        fetch_content(_media_cfg(), job,
                      transport=httpx.MockTransport(
                          lambda _r: httpx.Response(200, content=b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32, headers={"content-type": "video/mp4"})))


def test_media_progress_nan_is_dropped():
    from backend.media_gen import _job_from_payload

    job = _job_from_payload(
        {"id": "j", "status": "running", "progress": float("nan")},
        "video")
    assert job.progress is None
    json.dumps({"p": job.progress}, allow_nan=False)


# ---------------------------------------------------------------------------
# 6. Gateway: lease leak + unbounded message content
# ---------------------------------------------------------------------------

def test_gateway_messages_bounded_total_chars():
    from backend.gateway import GatewayError, normalize_messages

    huge = [{"role": "user", "content": "x" * 3_000_000}]
    with pytest.raises(GatewayError):
        normalize_messages(huge)


def test_gateway_lease_released_on_validation_error(tmp_path, monkeypatch):
    """Exclusive-session lease taken, then model resolution fails:
    the next request with the same session must not 409 for 5 min."""
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from backend.session_affinity import reset_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p9gw.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()
    reset_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    r = client.post("/api/auth/register",
                    json={"username": "p9_gw",
                          "password": "P9-password-123"})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}",
         "X-CSRF-Token": r.json()["csrf_token"]}
    r = client.post("/api/security/api-tokens",
                    json={"name": "key", "scopes": ["chat"]}, headers=h)
    assert r.status_code == 201, r.text
    pat = {"Authorization": f"Bearer {r.json()['token']}",
           "X-Session-Id": "sess-1", "X-Session-Exclusive": "1"}
    body = {"model": "no-such-model",
            "messages": [{"role": "user", "content": "hi"}]}
    first = client.post("/v1/chat/completions", json=body, headers=pat)
    assert first.status_code == 404, first.text
    second = client.post("/v1/chat/completions", json=body, headers=pat)
    assert second.status_code == 404, second.text  # not 409 lease-held


# ---------------------------------------------------------------------------
# 7. Automations: poison rows must not starve the tick
# ---------------------------------------------------------------------------

def test_automation_unknown_action_advances_and_records():
    from backend.automations import execute_automation
    from backend.database import Base
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def run():
        import backend.models  # noqa: F401 — register tables
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        from backend.models import Automation, AutomationRun, User
        async with maker() as db:
            db.add(User(id="u1", username="u1", password_hash="x", password_salt="y"))
            auto = Automation(
                id="a1", user_id="u1", name="Poison", trigger="hourly",
                action="no-such-action", enabled=True,
                config_json='["not-a-dict"]',
                next_run=datetime.now(UTC) - timedelta(minutes=5))
            db.add(auto)
            await db.commit()
            with pytest.raises(RuntimeError, match="does not know how to do"):
                await execute_automation(auto, db)
            await db.commit()
            await db.refresh(auto)
            assert auto.next_run is not None
            assert auto.next_run.replace(tzinfo=UTC) > datetime.now(UTC)
            runs = (await db.execute(
                select(AutomationRun))).scalars().all()
            assert len(runs) == 1
    asyncio.run(run())


# ---------------------------------------------------------------------------
# 8. Foreign import malformed shapes are honest errors, not 500s
# ---------------------------------------------------------------------------

def test_foreign_import_mixed_create_time_types():
    from backend.foreign_chat_import import parse_foreign_export

    payload = [{
        "title": "t", "current_node": None,
        "mapping": {
            "a": {"message": {"author": {"role": "user"},
                              "content": {"parts": ["hi"]},
                              "create_time": "2026-01-01"}},
            "b": {"message": {"author": {"role": "assistant"},
                              "content": {"parts": ["hello"]},
                              "create_time": 1767225600}},
        },
    }]
    parsed = parse_foreign_export(json.dumps(payload).encode())
    assert parsed.message_count == 2


def test_foreign_import_extreme_iso_date():
    from backend.foreign_chat_import import parse_foreign_export

    payload = [{
        "name": "c", "created_at": "9999-12-31T23:59:59+14:00",
        "chat_messages": [{
            "sender": "human", "text": "hi",
            "created_at": "9999-12-31T23:59:59-14:00"}],
    }]
    parsed = parse_foreign_export(json.dumps(payload).encode())
    assert parsed.message_count == 1


# ---------------------------------------------------------------------------
# 9. Connector OAuth refresh malformed payload
# ---------------------------------------------------------------------------

def test_connector_refresh_malformed_expires_in():
    from backend import connector_backends

    definition = SimpleNamespace(
        configured=True, token_url="https://auth.example.test/token",
        client_id="cid", client_secret="sec")

    def handler(_request):
        return httpx.Response(200, json={
            "access_token": "new-token", "expires_in": "soon"})

    orig = connector_backends._client
    connector_backends._client = lambda: httpx.Client(
        transport=httpx.MockTransport(handler))
    try:
        updated = connector_backends.refresh_access_token(
            definition, {"refresh_token": "r1", "access_token": "old"})
    finally:
        connector_backends._client = orig
    # Either honestly refreshed without a bogus expiry, or None —
    # never an uncaught ValueError.
    assert updated is None or updated["access_token"] == "new-token"


def test_concurrent_partial_settings_writes_keep_both_keys():
    """Two tabs saving different internal keys at once (aliases +
    message actions) must not lose either key to last-writer-wins."""
    from backend.database import Base
    from backend.declarative_ext import save_actions_filters
    from backend.gateway import load_aliases, save_aliases
    from backend.models import User, UserPreference
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def run():
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as db:
            db.add(User(id="u1", username="u1", password_hash="x",
                        password_salt="y"))
            db.add(UserPreference(user_id="u1", settings_json="{}"))
            await db.commit()

        async def write_aliases():
            async with maker() as db:
                await save_aliases(db, "u1", {"fast": "openai::x"})

        async def write_actions():
            async with maker() as db:
                await save_actions_filters(
                    db, "u1",
                    actions=[{"id": "a1", "label": "A", "prompt": "p"}],
                    filters=[])

        await asyncio.gather(write_aliases(), write_actions())
        async with maker() as db:
            assert await load_aliases(db, "u1") == {"fast": "openai::x"}
            pref = await db.get(UserPreference, "u1")
            blob = json.loads(pref.settings_json)
            assert "messageActions" in blob, blob
    asyncio.run(run())
