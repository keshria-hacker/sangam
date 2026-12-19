"""FIX34-D hunt — speed/performance/memory/security.

6 defect groups fixed:

1. PAT fetch/execution doors still open: research job run (web
   fetch into the store), artifact render-check (headless
   Chromium executing artifact HTML/JS), chat tool-call retry
   (re-executing a saved tool call). Session-only now.
2. Connectors N+1: list re-queried the primary oauth row per
   connected connector despite rows already loaded (13 queries
   at 12 connected); multi-app search loaded a connection per
   registry definition, connected or not, search-capable or
   not. One query / one prefilter now.
3. Notebook light lists: sources/notes/transforms/insights
   hauled every row whole (200 x 5 KB = ~1.0-1.4 MB payload
   each) for screens showing a ref, a 120-char preview, a
   200-char preview, or nothing. Preview-capped in SQL,
   heavy fields omitted, truncation labelled.
4. Arena leaderboard hydrated 1,000 vote rows whole (prompt +
   models_compared) to count winner/loser. Two columns now.
5. Secret scrub leaked credential *_key prefixes
   (session_key=, jwt_key=, ...), text/data/string/material-
   suffixed labels (password_text=, secret_material=), pass
   phrase is/colon form, and conn_str/connection_string
   values, in both mirrored pattern lists.
6. Cassette record loaded the whole upstream body before its
   1 MB budget check. Capped mid-stream now; capture still
   aborts, never truncates.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _db():
    import importlib
    import pkgutil

    import backend
    import backend.account_security_models  # noqa: F401
    import backend.lan_pairing  # noqa: F401
    import backend.models  # noqa: F401
    import backend.note_graph_models  # noqa: F401

    for mod in pkgutil.iter_modules(backend.__path__):
        if mod.name.endswith("_models"):
            importlib.import_module(f"backend.{mod.name}")
    from backend.database import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    seen = {"n": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context,  # noqa: PLR0917
               executemany):
        seen["n"] += 1

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    maker = async_sessionmaker(engine, class_=AsyncSession,
                               expire_on_commit=False)
    return maker, seen


def _user(db):
    from backend.models import User

    db.add(User(id="u1", username="u1", password_salt="s",
                password_hash="x"))
    return SimpleNamespace(id="u1")


# ---------------------------------------------------------------- G1 PAT

def test_pat_fetch_execution_doors_session_only():
    from backend.account_security import pat_allows

    blocked = [
        "/api/research/jobs/job1/run",
        "/api/artifacts/art1/render-check",
        "/api/chats/c1/messages/m1/tool-calls/t1/retry",
    ]
    for path in blocked:
        for scopes in (["admin-lite"], ["chat"], ["read"], ["notify"]):
            assert not pat_allows(scopes, "POST", path), (scopes, path)
    # Reads and ordinary writes unchanged.
    assert pat_allows(["read"], "GET", "/api/research/jobs/job1")
    assert pat_allows(["admin-lite"], "POST", "/api/research/jobs")
    assert pat_allows(["admin-lite"], "GET", "/api/artifacts/art1")
    assert pat_allows(["admin-lite"], "POST", "/api/chats/c1/messages")


# ---------------------------------------------------------------- G2 N+1

def test_connectors_list_one_query_and_search_prefilter():
    from backend.api_routes.connectors_routes import list_connectors
    from backend.connector_service import connector_search_all
    from backend.connectors import ConnectorDefinition, get_registry, register_connector
    from backend.models import ProviderKey

    maker, seen = _db()
    # Register bench connectors (search-capable, no backend) and
    # clean them up afterwards so the registry is unchanged.
    added = []
    for i in range(4):
        name = f"fix34bench{i}"
        if name not in get_registry():
            register_connector(ConnectorDefinition(
                name=name, label=name, authorize_url="https://x.test/a",
                token_url="https://x.test/t", scopes=[],
                capabilities=["search"], permissions=["read"]))
            added.append(name)

    async def run():
        async with maker() as db:
            user = _user(db)
            for name in added[:3]:  # 3 connected, 1 not
                db.add(ProviderKey(
                    id=f"pk-{name}", user_id="u1",
                    provider_id=f"oauth:{name}",
                    api_key=json.dumps(
                        {"access_token": "t", "permissions": ["read"]})))
            # A second pool row for one connector: primary order
            # (priority, oldest) must pick the same row the old
            # per-connector query picked.
            db.add(ProviderKey(
                id="pk-second", user_id="u1",
                provider_id=f"oauth:{added[0]}", priority=5,
                api_key=json.dumps(
                    {"access_token": "t2", "permissions": ["write"]})))
            await db.commit()
        async with maker() as db:
            seen["n"] = 0
            out = await list_connectors(db=db, user=user)
            assert seen["n"] == 1, seen
            by_name = {c["name"]: c for c in out["connectors"]}
            assert by_name[added[0]]["connected"] is True
            assert by_name[added[0]]["granted_permissions"] == ["read"]
            assert by_name[added[3]]["connected"] is False
            assert by_name[added[3]]["granted_permissions"] is None
        async with maker() as db:
            seen["n"] = 0
            out = await connector_search_all(db, "u1", "hello")
            # 1 prefilter + 1 load per connected search-capable
            # connector; unconnected/non-search definitions pay
            # no query. (Builtins are unconnected here.)
            assert seen["n"] == 1 + 3, seen
            assert out["connectors"] == []
            assert {e["connector"] for e in out["errors"]} == set(added[:3])

    try:
        asyncio.run(run())
    finally:
        for name in added:
            get_registry().pop(name, None)


# ---------------------------------------------------------------- G3 lists

def test_notebook_light_lists():
    from backend.api_routes.notebooks_routes import (
        list_notebook_insights,
        list_notebook_notes,
        list_notebook_sources,
        list_notebook_transforms,
    )
    from backend.models import (
        Notebook,
        NotebookInsight,
        NotebookNote,
        NotebookSource,
        NotebookTransform,
    )

    maker, _seen = _db()

    async def run():
        async with maker() as db:
            user = _user(db)
            db.add(Notebook(id="nb1", user_id="u1", name="NB"))
            db.add(NotebookNote(id="n1", notebook_id="nb1", user_id="u1",
                                title="T", content="x" * 5000))
            db.add(NotebookNote(id="n2", notebook_id="nb1", user_id="u1",
                                title="S", content="short"))
            db.add(NotebookSource(
                id="s1", notebook_id="nb1", user_id="u1", kind="note",
                ref="r1", summary_text="y" * 5000))
            db.add(NotebookTransform(
                id="t1", notebook_id="nb1", user_id="u1", name="tr",
                prompt="p" * 2000, output="o" * 5000, source_ids="[]"))
            db.add(NotebookInsight(
                id="i1", notebook_id="nb1", user_id="u1",
                transform_name="x", content="z" * 5000))
            await db.commit()
        async with maker() as db:
            notes = (await list_notebook_notes(
                "nb1", db=db, user=user))["notes"]
            assert notes[0]["content"] == "x" * 120
            assert notes[0]["content_truncated"] is True
            assert "outgoing_links" not in notes[0]
            assert notes[1]["content"] == "short"
            assert notes[1]["content_truncated"] is False
            sources = (await list_notebook_sources(
                "nb1", db=db, user=user))["sources"]
            assert "summary_text" not in sources[0]
            assert sources[0]["ref"] == "r1"
            transforms = (await list_notebook_transforms(
                "nb1", db=db, user=user))["transforms"]
            assert transforms[0]["output"] == "o" * 200
            assert transforms[0]["output_truncated"] is True
            assert "prompt" not in transforms[0]
            assert "source_ids" not in transforms[0]
            insights = (await list_notebook_insights(
                "nb1", db=db, user=user))["insights"]
            assert insights[0]["content"] == "z" * 500
            assert insights[0]["content_truncated"] is True

    asyncio.run(run())


# ---------------------------------------------------------------- G4 arena

def test_arena_leaderboard_light_columns():
    from backend.api_routes.compare_routes import arena_leaderboard
    from backend.models import ArenaResult, BlindPreference

    maker, seen = _db()

    async def run():
        async with maker() as db:
            user = _user(db)
            for i in range(10):
                db.add(ArenaResult(
                    id=f"a{i}", user_id="u1", prompt="q" * 500,
                    winner_model="m1" if i < 7 else "m2",
                    loser_model="m2" if i < 7 else "m1",
                    models_compared="m1,m2"))
                db.add(BlindPreference(
                    id=f"b{i}", user_id="u1", prompt="q" * 500,
                    winner_model="m2", loser_model="m1",
                    models_compared="m1,m2"))
            await db.commit()
        async with maker() as db:
            seen["n"] = 0
            board = await arena_leaderboard(db=db, user=user, blind=False)
            assert seen["n"] == 1
            assert board["total_votes"] == 10
            top = board["leaderboard"][0]
            assert top == {"model": "m1", "wins": 7, "losses": 3,
                           "win_rate": 0.7}
            blind = await arena_leaderboard(db=db, user=user, blind=True)
            assert blind["blind"] is True
            assert blind["leaderboard"][0]["model"] == "m2"
            assert blind["leaderboard"][0]["wins"] == 10

    asyncio.run(run())


# ---------------------------------------------------------------- G5 scrub

@pytest.mark.parametrize("text", [
    "session_key=abc123def456",
    "cookie_key=abc123def456",
    "jwt_key=abc123def456",
    "hmac_key=abc123def456",
    "aes_key=abc123def456",
    "vault_key=abc123def456",
    "kms_key=abc123def456",
    "backup_key=abc123def456",
    "device_key=abc123def456",
    "admin_key=abc123def456",
    "deployment_key=abc123def456",
    "unlock_key=abc123def456",
    "tenant_key=abc123def456",
    "database_key=abc123def456",
    "password_text=hunter2x9",
    "secret_data=abc123def456",
    "token_string=abc123def456",
    "secret_material=abc123def456",
    "key_material=abc123def456",
    "pass phrase is hunter2x9",
    "pass-phrase: hunter2x9",
    "conn_str=abc123def456",
    "connection_string=Server=x;UserId=u;Password=hunter2x9",
])
def test_scrub_new_shapes_redacted_both_lists(text):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    for out in (redact_secrets(text), redact_error_message(text)):
        assert "abc123def456" not in out, (text, out)
        assert "hunter2x9" not in out, (text, out)


@pytest.mark.parametrize("text", [
    "sort_key=abc123",
    "cache_key=abc123",
    "primary_key=abc123",
    "public_key=abc123def456",
    "token_count=42",
    "pass phrase is required",
    "license key is required",
    "product key features",
    "secretary=abc123",
    "passwordless=true",
])
def test_scrub_survivors_unchanged(text):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    assert redact_secrets(text) == text
    assert redact_error_message(text) == text


# ---------------------------------------------------------------- G6 cassette

def test_cassette_record_caps_mid_stream(tmp_path):
    import httpx

    from backend.cassette import CassetteTransport

    async def gen():
        for _ in range(32):
            yield b"x" * (1024 * 1024)

    def handler(req):
        return httpx.Response(200, content=gen())

    transport = CassetteTransport(
        tmp_path, mode="record", upstream=httpx.MockTransport(handler))

    async def run():
        tracemalloc.start()
        try:
            async with httpx.AsyncClient(transport=transport) as client:
                with pytest.raises(RuntimeError, match="over budget"):
                    await client.get("https://example.test/big")
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        # Aborted just past the 1 MB budget, not after holding
        # the whole 32 MB body.
        assert peak < 8 * 1024 * 1024, peak

    asyncio.run(run())


def test_cassette_record_small_body_still_records(tmp_path):
    import httpx

    from backend.cassette import CassetteTransport

    def handler(req):
        return httpx.Response(200, json={"ok": True})

    transport = CassetteTransport(
        tmp_path, mode="record", upstream=httpx.MockTransport(handler))

    async def run():
        async with httpx.AsyncClient(transport=transport) as client:
            resp = await client.get("https://example.test/small")
            assert resp.status_code == 200
            assert resp.json() == {"ok": True}
        assert list(tmp_path.glob("*.yaml"))

    asyncio.run(run())
