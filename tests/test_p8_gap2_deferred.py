"""P8-GAP-2: quick notes/share/activity, CalDAV, telemetry, folder
knowledge, text proposals, MCP Apps, podcast bed/MP3 honesty."""
from __future__ import annotations

import asyncio
import io
import os
import struct
import sys
import wave
from datetime import UTC, datetime
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    import backend.caldav_sync  # noqa: F401
    import backend.ledgers  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    import backend.telemetry_export  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/gap2.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="gap2_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_quick_notes_share_activity_owner_scope(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    note = client.post("/api/quick-notes", headers=h, json={
        "title": "Idea <b>x</b>", "body": "line1\n<script>bad</script>",
        "pinned": True}).json()
    assert note["pinned"] and not note["shared"]
    listed = client.get("/api/quick-notes?q=idea", headers=h).json()["notes"]
    assert [n["id"] for n in listed] == [note["id"]]
    share = client.post(f"/api/quick-notes/{note['id']}/share",
                        headers=h, json={"days": 7}).json()
    # SB-08: fragment+POST snapshot; body is JSON text, rendered
    # by the shell with textContent (never as HTML).
    assert share["url"].startswith("/api/notes/shared#")
    page = client.post("/api/notes/shared",
                       content=share["url"].split("#")[1])
    assert page.status_code == 200
    assert "<script>bad</script>" in page.json()["body"]
    # Other account: 404, no leak.
    # Second account seeded directly (single-user register 403s).
    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def _seed():
        salt = _secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="gap2_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()
    asyncio.run(_seed())
    other = TestClient(client.app)
    login = other.post("/api/auth/login", json={
        "username": "gap2_other", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    h2 = {"Authorization": f"Bearer {login.json()['access_token']}",
          "X-CSRF-Token": login.json()["csrf_token"]}
    assert other.patch(f"/api/quick-notes/{note['id']}", headers=h2,
                       json={"title": "hijack"}).status_code == 404
    assert other.get("/api/quick-notes", headers=h2).json()["notes"] == []
    # Revoke kills the link.
    client.delete(f"/api/quick-notes/{note['id']}/share", headers=h)
    assert client.post("/api/notes/shared",
                       content=share["url"].split("#")[1]).status_code == 404
    activity = client.get("/api/activity", headers=h).json()["items"]
    assert any(i["kind"] == "note" for i in activity)


def test_telemetry_off_by_default_and_secret_write_only(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    cfg = client.get("/api/telemetry/config", headers=h).json()
    assert cfg["enabled"] is False and cfg["secret_set"] is False
    assert client.post("/api/telemetry/export", headers=h).status_code == 422
    bad = client.put("/api/telemetry/config", headers=h, json={
        "kind": "otlp", "endpoint": "http://example.com/v1/traces",
        "enabled": True})
    assert bad.status_code == 422  # https only off localhost
    ok = client.put("/api/telemetry/config", headers=h, json={
        "kind": "langfuse", "endpoint": "http://localhost:3000/api/public/ingestion",
        "secret": "pk:sk-secret-value", "enabled": True})
    assert ok.status_code == 200
    assert ok.json()["secret_set"] is True
    assert "sk-secret-value" not in ok.text


def test_text_proposal_lifecycle(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    prop = client.post("/api/ledgers/improvement/proposals", headers=h, json={
        "title": "Be concrete", "key": "prompt_addendum",
        "to_text": "Always give concrete numbers.",
        "eval_cases": [{"must_include": "concrete"},
                       {"must_exclude": "maybe"}]}).json()
    assert prop["eval_result"]["passes"] is True
    pid = prop["id"]
    assert client.post(f"/api/ledgers/improvement/proposals/{pid}/apply",
                       headers=h).status_code == 409  # not approved yet
    client.post(f"/api/ledgers/improvement/proposals/{pid}/approve", headers=h)
    applied = client.post(f"/api/ledgers/improvement/proposals/{pid}/apply",
                          headers=h).json()
    assert applied["applied_value"] == "Always give concrete numbers."
    rolled = client.post(f"/api/ledgers/improvement/proposals/{pid}/rollback",
                         headers=h).json()
    assert rolled["restored_value"] == ""


def test_folder_knowledge_and_mcp_apps_and_podcast_bed():
    from backend.agent_mcp import app_resource_uri, handle_mcp_message
    from backend.media_pipeline.audio import mix_music_bed, wav_to_mp3
    from backend.personalization import parse_folder_defaults

    folders = parse_folder_defaults(
        '{"Work": {"model": "m1", "knowledge_notebook_id": "nb123",'
        ' "instructions": "brief"}}')
    assert folders["Work"]["knowledge_notebook_id"] == "nb123"

    class Agent:
        id = "a1"
        name = "Helper <x>"
        tool_names = "[]"
    agent = Agent()
    listed = asyncio.run(handle_mcp_message(
        None, agent, "u", {"jsonrpc": "2.0", "id": 1,
                           "method": "resources/list"}))
    uri = listed["result"]["resources"][0]["uri"]
    assert uri == app_resource_uri(agent)
    read = asyncio.run(handle_mcp_message(
        None, agent, "u", {"jsonrpc": "2.0", "id": 2,
                           "method": "resources/read",
                           "params": {"uri": uri}}))
    content = read["result"]["contents"][0]
    assert content["mimeType"] == "text/html;profile=mcp-app"
    assert "Helper &lt;x&gt;" in content["text"]

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"".join(struct.pack("<h", 1000) for _ in range(8000)))
    mixed = mix_music_bed(buf.getvalue(), "calm")
    with wave.open(io.BytesIO(mixed), "rb") as wav:
        assert wav.getnframes() > 8000  # intro+outro added
    try:
        wav_to_mp3(buf.getvalue())
    except ValueError as exc:
        assert "ffmpeg" in str(exc)
    else:
        pass  # ffmpeg present: real MP3 produced


ICS_REMOTE = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
              "UID:remote-1@example.test\r\nSUMMARY:Remote event\r\n"
              "DTSTART:20261220T090000Z\r\nDTEND:20261220T100000Z\r\n"
              "END:VEVENT\r\nEND:VCALENDAR\r\n")


def test_caldav_two_way_sync_and_conflict():
    import httpx
    from backend.caldav_sync import CalDavAccount, sync_account
    from backend.calendar_events import CalendarEvent
    from backend.database import Base
    from backend.security import encrypt_field
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    store = {"/cal/remote-1.ics": {"etag": '"e1"', "ics": ICS_REMOTE}}
    base = "http://localhost:5232/cal/"

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "REPORT":
            body = "".join(
                f"<d:response><d:href>{href}</d:href><d:propstat><d:prop>"
                f"<d:getetag>{obj['etag']}</d:getetag>"
                f"<c:calendar-data>{obj['ics']}</c:calendar-data>"
                "</d:prop></d:propstat></d:response>"
                for href, obj in store.items())
            return httpx.Response(207, text=(
                '<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" '
                'xmlns:c="urn:ietf:params:xml:ns:caldav">'
                f"{body}</d:multistatus>"))
        if request.method == "PUT":
            if_match = request.headers.get("if-match")
            if path in store and if_match and if_match != store[path]["etag"]:
                return httpx.Response(412)
            if path in store and request.headers.get("if-none-match") == "*":
                return httpx.Response(412)
            etag = f'"e{len(store) + 10}"'
            store[path] = {"etag": etag, "ics": request.content.decode()}
            return httpx.Response(201, headers={"etag": etag})
        if request.method == "DELETE":
            store.pop(path, None)
            return httpx.Response(204)
        return httpx.Response(405)

    async def run():
        engine = create_async_engine("sqlite+aiosqlite://")
        tables = [Base.metadata.tables[n] for n in
                  ("calendar_events", "caldav_accounts", "caldav_links")]
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(
                c, tables=tables))
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as db:
            acct = CalDavAccount(user_id="u1", name="Test",
                                 collection_url=base, username="me",
                                 password_encrypted=encrypt_field("pw"))
            db.add(acct)
            local = CalendarEvent(
                user_id="u1", title="Local event",
                starts_at=datetime(2026, 12, 21, 9, 0),
                ends_at=datetime(2026, 12, 21, 10, 0), timezone="UTC")
            db.add(local)
            await db.commit()
            transport = httpx.MockTransport(handler)
            first = await sync_account(db, acct, transport=transport)
            await db.commit()
            assert first["ok"] and first["pulled"] == 1 and first["pushed"] == 1, first
            assert any("Local event" in o["ics"] for o in store.values())
            # Remote edit + local edit of same event -> conflict, no overwrite.
            from sqlalchemy import select
            ev = (await db.execute(select(CalendarEvent).where(
                CalendarEvent.title == "Remote event"))).scalars().first()
            ev.title = "Locally renamed"
            store["/cal/remote-1.ics"] = {
                "etag": '"e2"',
                "ics": ICS_REMOTE.replace("Remote event", "Remotely renamed")}
            await db.commit()
            second = await sync_account(db, acct, transport=transport)
            await db.commit()
            assert second["conflicts"], second
            assert "Remotely renamed" in store["/cal/remote-1.ics"]["ics"]
            # Local delete of pushed event -> remote DELETE next sync.
            await db.delete(local)
            await db.commit()
            third = await sync_account(db, acct, transport=transport)
            await db.commit()
            assert third["deleted_remote"] == 1, third
    asyncio.run(run())


def test_telemetry_export_payloads_metadata_only():
    import httpx
    from backend.database import Base
    from backend.ledgers import EgressEvent
    from backend.security import encrypt_field
    from backend.telemetry_export import TelemetryConfig, export_now
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = request.content.decode()
        return httpx.Response(200, json={})

    async def run():
        engine = create_async_engine("sqlite+aiosqlite://")
        tables = [Base.metadata.tables[n] for n in
                  ("egress_events", "telemetry_configs")]
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(
                c, tables=tables))
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as db:
            db.add(EgressEvent(
                id="e1", user_id="u1", run_kind="chat", run_ref="m1",
                destination_kind="provider", destination_label="Provider X",
                host="api.example.test", locality="remote",
                categories_json="{}", bytes_approx=42,
                created_at=datetime.now(UTC)))
            cfg = TelemetryConfig(
                user_id="u1", kind="otlp",
                endpoint="http://localhost:4318/v1/traces",
                secret_encrypted=encrypt_field("tok123"), enabled=True)
            db.add(cfg)
            await db.commit()
            result = await export_now(
                db, cfg, transport=httpx.MockTransport(handler))
            assert result["ok"] and result["events"] == 1
            assert captured["auth"] == "Bearer tok123"
            assert "resourceSpans" in captured["body"]
            assert "api.example.test" in captured["body"]
            cfg.enabled = False
            with pytest.raises(Exception, match="off"):
                await export_now(db, cfg,
                                 transport=httpx.MockTransport(handler))
    asyncio.run(run())
