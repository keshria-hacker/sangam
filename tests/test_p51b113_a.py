"""P51B113-A — CalDAV sync + agent calendar tools plain states.

Batch 112-F left CalDAV ``last_error`` speaking HTTP codes /
raw exceptions and the agent calendar window error terse.
Probed at base: 401/403/404/500/301 all read "CalDAV REPORT
failed with HTTP <code>"; a connect failure stored the raw
exception (address + password + token) as ``last_error``; a
malformed address escaped as a bare ValueError; per-event
errors echoed server links and codes. All plain now, with
the next step in words and no echo of typed secrets/links.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

SECRET = "SECRETpw99"
JARGON = ("HTTP", "REPORT", "XML", "entity", "ingest", "CalDAV",
          "credentials", "href", "localhost", SECRET, "evil.example")


def _plain(message: str) -> None:
    assert message.endswith("."), message
    for word in JARGON:
        assert word not in message, (word, message)


def test_collection_address_refusals_plain_no_echo():
    import pytest
    from backend.caldav_sync import CalDavError, validate_collection_url

    for bad in ("", "not a url", "http://example.com/cal/",
                f"https://user:{SECRET}@example.com/cal/",
                "ftp://example.com/cal/", "https://127.0.0.1/cal/",
                "https://[::1/cal"):
        with pytest.raises(CalDavError) as caught:
            validate_collection_url(bad)
        _plain(str(caught.value))
    # Real shape still passes (loopback test server).
    assert validate_collection_url(
        "http://localhost:5232/cal") == "http://localhost:5232/cal/"


def test_server_reply_refusals_plain():
    import pytest
    from backend.caldav_sync import CalDavError, parse_report

    for bad in ("<broken", "<!DOCTYPE x [<!ENTITY a 'b'>]><x/>",
                "<x>" + "a" * 6_000_000 + "</x>"):
        with pytest.raises(CalDavError) as caught:
            parse_report(bad, "https://example.com/cal/")
        _plain(str(caught.value))


def _sync(handler, *, password_encrypted=None, local_event=False):
    from datetime import datetime

    import backend.models  # noqa: F401 — registers FK tables
    import httpx
    from backend.caldav_sync import CalDavAccount, sync_account
    from backend.calendar_events import CalendarEvent
    from backend.database import Base
    from backend.security import encrypt_field
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def run():
        engine = create_async_engine("sqlite+aiosqlite://")
        tables = [Base.metadata.tables[n] for n in
                  ("calendar_events", "caldav_accounts", "caldav_links")]
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(
                c, tables=tables))
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as db:
            acct = CalDavAccount(
                user_id="u1", name="Test",
                collection_url="http://localhost:5232/cal/",
                username="me",
                password_encrypted=(password_encrypted
                                    if password_encrypted is not None
                                    else encrypt_field(SECRET)))
            db.add(acct)
            if local_event:
                db.add(CalendarEvent(
                    user_id="u1", title="Local event",
                    starts_at=datetime(2026, 12, 21, 9, 0),
                    ends_at=datetime(2026, 12, 21, 10, 0),
                    timezone="UTC"))
            await db.commit()
            result = await sync_account(
                db, acct, transport=httpx.MockTransport(handler))
            await db.commit()
            return result, acct.last_error
        await engine.dispose()

    return asyncio.run(run())


def test_sync_failures_plain_last_error_no_secret_echo():
    import httpx

    expected = {
        401: "did not accept the username or password",
        403: "refused access",
        404: "could not be found on the server",
        301: "different address",
        429: "wait before syncing again",
        500: "server had a problem",
        418: "would not complete the sync",
    }
    for code, phrase in expected.items():
        result, last_error = _sync(
            lambda _req, c=code: httpx.Response(c, text="no"))
        assert result["ok"] is False
        assert phrase in result["error"], (code, result)
        assert last_error == result["error"]
        _plain(result["error"])

    def boom(request):
        raise httpx.ConnectError(
            f"cannot connect https://user:{SECRET}@host/cal "
            "token=abc123", request=request)

    result, last_error = _sync(boom)
    assert "could not be synced just now" in result["error"]
    assert last_error == result["error"]
    _plain(result["error"])
    assert "abc123" not in result["error"]

    # Unreadable saved password: plain, not a raised 500.
    result, last_error = _sync(
        lambda _req: httpx.Response(207, text="<x/>"),
        password_encrypted=b"not-a-real-ciphertext")
    assert result["ok"] is False
    assert "saved password" in result["error"]
    assert last_error == result["error"]
    _plain(result["error"])


def test_sync_per_event_errors_plain_and_valid_sync_passes():
    import httpx

    body = (
        '<d:response><d:href>https://evil.example/x.ics</d:href>'
        '<d:propstat><d:prop><d:getetag>"e"</d:getetag>'
        '<c:calendar-data>BEGIN:VCALENDAR</c:calendar-data>'
        '</d:prop></d:propstat></d:response>'
        '<d:response><d:href>/cal/bad.ics</d:href>'
        '<d:propstat><d:prop><d:getetag>"e2"</d:getetag>'
        '<c:calendar-data>not a calendar</c:calendar-data>'
        '</d:prop></d:propstat></d:response>')
    xml = ('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" '
           'xmlns:c="urn:ietf:params:xml:ns:caldav">'
           f'{body}</d:multistatus>')
    result, last_error = _sync(lambda _req: httpx.Response(207, text=xml))
    assert result["ok"] is True and last_error is None
    assert len(result["errors"]) == 2, result
    for message in result["errors"]:
        _plain(message)

    # Push refused by the server: plain credential sentence.
    empty = ('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" '
             'xmlns:c="urn:ietf:params:xml:ns:caldav"></d:multistatus>')

    def handler(request):
        if request.method == "REPORT":
            return httpx.Response(207, text=empty)
        return httpx.Response(401)

    result, _ = _sync(handler, local_event=True)
    assert result["ok"] is True and result["pushed"] == 0
    assert any("did not accept the username or password" in m
               for m in result["errors"]), result
    for message in result["errors"]:
        _plain(message)


def test_agent_calendar_window_and_not_found_plain(monkeypatch):
    # Point the handlers at a real empty calendar table.
    import backend.models  # noqa: F401
    from backend.database import Base
    from backend.tools import builtin
    from backend.tools.builtin import (
        calendar_delete_event_handler,
        calendar_list_events_handler,
        calendar_update_event_handler,
        tool_owner_id,
    )
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    engine = create_async_engine("sqlite+aiosqlite://")

    async def _create():
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(
                c, tables=[Base.metadata.tables["calendar_events"]]))

    asyncio.run(_create())
    monkeypatch.setattr(builtin, "AsyncSessionLocal",
                        async_sessionmaker(engine,
                                           expire_on_commit=False))

    async def run():
        tool_owner_id.set("u1")
        backwards = await calendar_list_events_handler(
            "2026-01-02T00:00:00Z", "2026-01-01T00:00:00Z")
        assert "after the start" in backwards["error"]
        same = await calendar_list_events_handler(
            "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z")
        assert "after the start" in same["error"]
        too_wide = await calendar_list_events_handler(
            "2026-01-01T00:00:00Z", "2027-06-01T00:00:00Z")
        assert "400 days" in too_wide["error"]
        for out in (backwards, same, too_wide):
            assert "window capped" not in out["error"]
            assert out["error"].endswith(".")
        tool_owner_id.set(None)
        signed_out = await calendar_list_events_handler()
        assert signed_out["error"].startswith("Sign in first")
        tool_owner_id.set("u1")
        for out in (await calendar_update_event_handler("missing"),
                    await calendar_delete_event_handler("missing")):
            assert "could not be found" in out["error"], out
            assert out["error"].endswith(".")

    asyncio.run(run())
