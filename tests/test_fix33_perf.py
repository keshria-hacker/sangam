"""FIX33-D hunt — speed/performance/memory/reliability/security.

7 defect groups fixed:

1. DNS resolution (socket.getaddrinfo, no timeout) ran on the
   event loop from many async paths, stalling every chat stream;
   some paths resolved twice. Async twins via to_thread, double
   resolves removed, LAN candidate enumeration TTL-cached.
2. code_workspace file_preview loaded huge files whole (64 MB ->
   67.2 MB peak) to show 60k chars; stale-save hash likewise.
   Capped/streamed reads, identical output. Tree walk via
   scandir DirEntry instead of per-entry syscalls.
3. File-trigger fingerprint materialised every path in a watched
   tree before its 10,000-entry bound (30k files -> 27.8 MB peak
   per 30 s poll). Streamed walk + bounded nsmallest; same
   entries/fingerprint. Code-graph fingerprint streamed too.
4. PAT fetch/execution doors still open: knowledge ingest-url,
   artifacts import-external, research pixel-read, security
   poc-run, notebook URL source (fetch-on-add), media fetch_url
   job (downloader subprocess). Session-only now.
5. PAT auth paid 3 queries/request, device auth 4. Joined: 1 and
   2, same error details/order.
6. Secret scrub leaked space/is-form key labels (license key V)
   and base/id/value/hex-suffixed labels (secret_key_base=,
   token_value=) in both mirrored pattern lists.
7. Notebook link-index rebuild hauled every note whole and
   regex-parsed it on the loop per note write, rebuilding the
   title index per note. Light titles, content only for
   link-bearing notes, parse off-loop, index built once.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import socket
import sys
import threading
import time
import tracemalloc
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
SECRET = "Zx9Qw8Er7Ty6Ui5Op4"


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
    seen = {"n": 0, "statements": []}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context,  # noqa: PLR0917
               executemany):
        seen["n"] += 1
        seen["statements"].append(statement)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    maker = async_sessionmaker(engine, class_=AsyncSession,
                               expire_on_commit=False)
    return maker, seen


def _request(path="/api/chats", method="GET", pat=False):
    headers = {"authorization": "Bearer sg_pat_test123"} if pat else {}
    return SimpleNamespace(headers=headers, method=method,
                           state=SimpleNamespace(),
                           url=SimpleNamespace(path=path), cookies={})


# ---------------------------------------------------------------- G1 DNS

def test_dns_resolution_off_event_loop():
    import backend.ingest_url as iu

    main_ident = threading.get_ident()
    calls = []

    def slow_getaddrinfo(host, port, *a, **k):
        calls.append(threading.get_ident())
        time.sleep(0.2)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                 ("93.184.216.34", 0))]

    async def run():
        lags = []

        async def heartbeat():
            last = time.perf_counter()
            for _ in range(15):
                await asyncio.sleep(0.02)
                now = time.perf_counter()
                lags.append(now - last - 0.02)
                last = now

        task = asyncio.create_task(heartbeat())
        await asyncio.sleep(0.01)
        target = await iu.resolve_url_async("https://example.com/")
        await task
        return target, max(lags)

    orig = iu.socket.getaddrinfo
    iu.socket.getaddrinfo = slow_getaddrinfo
    try:
        target, max_lag = asyncio.run(run())
    finally:
        iu.socket.getaddrinfo = orig
    assert target.host == "example.com"
    assert len(calls) == 1  # resolved exactly once
    assert calls[0] != main_ident  # not on the event-loop thread
    assert max_lag < 0.08  # loop kept beating during 200 ms DNS


def test_lan_candidates_ttl_cached(monkeypatch):
    import backend.lan_pairing as lp

    calls = {"n": 0}

    def fake_uncached():
        calls["n"] += 1
        return ["192.168.1.5"]

    monkeypatch.setattr(lp, "_lan_candidates_uncached", fake_uncached)
    monkeypatch.setattr(lp, "_lan_candidates_cache", None)
    assert lp._lan_candidates() == ["192.168.1.5"]
    assert lp._lan_candidates() == ["192.168.1.5"]
    assert calls["n"] == 1


# ------------------------------------------------------- G2 code workspace

def test_file_preview_huge_file_capped_read(tmp_path):
    from backend.code_workspace import file_preview

    (tmp_path / "big.txt").write_bytes(b"x" * (16 * 1024 * 1024))
    tracemalloc.start()
    out = file_preview(tmp_path, "big.txt")
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 2 * 1024 * 1024
    assert len(out["content"]) == 60000
    assert out["truncated"] is True
    assert out["sha256"] is None
    assert out["size"] == 16 * 1024 * 1024


def test_file_preview_small_file_hash_intact(tmp_path):
    from backend.code_workspace import file_preview

    data = b"hello\nworld\n"
    (tmp_path / "a.txt").write_bytes(data)
    out = file_preview(tmp_path, "a.txt")
    assert out["content"] == "hello\nworld\n"
    assert out["truncated"] is False
    assert out["sha256"] == hashlib.sha256(data).hexdigest()


def test_workspace_tree_entries_order_scope_symlink(tmp_path):
    from backend.code_workspace import workspace_tree

    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "inner.txt").write_text("i", encoding="utf-8")
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    try:
        (tmp_path / "link.txt").symlink_to(tmp_path / "a.txt")
    except OSError:
        pytest.skip("symlinks unavailable")
    out = workspace_tree(tmp_path)
    paths = [(e["path"], e["type"]) for e in out["entries"]]
    # Directories first, then files alphabetical; the symlink
    # keeps its resolved target rel (pre-existing semantics).
    assert paths == [("sub", "directory"), ("sub/inner.txt", "file"),
                     ("a.txt", "file"), ("b.txt", "file"),
                     ("a.txt", "file")]
    scoped = workspace_tree(tmp_path, "sub")
    assert [e["path"] for e in scoped["entries"]] == ["sub/inner.txt"]


# ---------------------------------------------------------- G3 fingerprints

def test_trigger_fingerprint_entries_and_symlinks(tmp_path):
    from backend.workflows import _file_trigger_fingerprint

    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "b.txt").write_text("b", encoding="utf-8")
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    try:
        (tmp_path / "link.txt").symlink_to(tmp_path / "a.txt")
        (tmp_path / "linkdir").symlink_to(tmp_path / "d")
    except OSError:
        pytest.skip("symlinks unavailable")
    fp, payload = _file_trigger_fingerprint(tmp_path, ".")
    assert payload["files"] == ["a.txt", "d/b.txt"]
    assert fp.startswith("file:v2:")
    fp2, _ = _file_trigger_fingerprint(tmp_path, ".")
    assert fp2 == fp  # stable


def test_trigger_fingerprint_bounded_entries(tmp_path):
    from backend.workflows import _file_trigger_fingerprint

    for i in range(101):
        sub = tmp_path / f"d{i:03d}"
        sub.mkdir()
        for j in range(100):
            (sub / f"f{j:03d}.txt").write_text("x", encoding="utf-8")
    tracemalloc.start()
    _fp, payload = _file_trigger_fingerprint(tmp_path, ".")
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert len(payload["files"]) == 10_000
    assert payload["files"] == sorted(payload["files"])
    assert peak < 8 * 1024 * 1024


def test_trigger_single_file_digest(tmp_path):
    from backend.workflows import _file_trigger_fingerprint

    data = b"y" * (3 * 1024 * 1024 // 2)
    p = tmp_path / "one.bin"
    p.write_bytes(data)
    fp, payload = _file_trigger_fingerprint(p, "one.bin")
    assert fp == "file:v2:" + hashlib.sha256(data).hexdigest()[:16]
    assert payload == {"path": "one.bin"}


def test_code_graph_fingerprint_digest(tmp_path):
    from backend.code_graph import _file_fingerprint

    data = b"z" * (2 * 1024 * 1024 + 5)
    p = tmp_path / "mod.py"
    p.write_bytes(data)
    size, _mtime_ns, digest = _file_fingerprint(p)
    assert size == len(data)
    assert digest == hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------- G4 PAT doors

@pytest.mark.parametrize("path", [
    "/api/knowledge/ingest-url",
    "/api/artifacts/import-external",
    "/api/research/pixel-read",
    "/api/security-review/poc-run",
])
def test_pat_fetch_execution_doors_blocked(path):
    from backend.account_security import pat_allows

    assert pat_allows(["admin-lite"], "POST", path) is False
    assert pat_allows(["chat"], "POST", path) is False
    assert pat_allows(["read"], "POST", path) is False


def test_pat_ordinary_writes_still_allowed():
    from backend.account_security import pat_allows

    assert pat_allows(["admin-lite"], "POST", "/api/notebooks") is True
    assert pat_allows(["admin-lite"], "POST", "/api/media-jobs") is True
    assert pat_allows(["admin-lite"], "GET", "/api/knowledge/files") is True


def test_pat_notebook_url_source_guard():
    from backend.api_routes.notebooks_routes import SourceIn, add_notebook_source
    from fastapi import HTTPException

    maker, _seen = _db()
    user = SimpleNamespace(id="u1")

    async def run():
        async with maker() as db:
            with pytest.raises(HTTPException) as exc:
                await add_notebook_source(
                    "nb1",
                    SourceIn(kind="url", ref="https://example.com/",
                             context_mode="full"),
                    _request(pat=True), db=db, user=user)
            assert exc.value.status_code == 403
            # Excluded URL source fetches nothing: guard passes and
            # the handler reaches the notebook lookup (404 here).
            with pytest.raises(HTTPException) as exc2:
                await add_notebook_source(
                    "nb1",
                    SourceIn(kind="url", ref="https://example.com/",
                             context_mode="excluded"),
                    _request(pat=True), db=db, user=user)
            assert exc2.value.status_code == 404

    asyncio.run(run())


def test_pat_media_fetch_url_guard():
    from backend.api_routes.media_jobs_routes import MediaJobIn, create_media_job
    from fastapi import BackgroundTasks, HTTPException

    maker, _seen = _db()
    user = SimpleNamespace(id="u1")

    async def run():
        async with maker() as db:
            with pytest.raises(HTTPException) as exc:
                await create_media_job(
                    MediaJobIn(kind="fetch_url",
                               prompt="https://example.com/v"),
                    BackgroundTasks(), _request(pat=True),
                    db=db, user=user)
            assert exc.value.status_code == 403
            # Other kinds are not shape-blocked: an unknown kind
            # reaches ordinary validation (422), not the PAT guard.
            with pytest.raises(HTTPException) as exc2:
                await create_media_job(
                    MediaJobIn(kind="nope"), BackgroundTasks(),
                    _request(pat=True), db=db, user=user)
            assert exc2.value.status_code == 422

    asyncio.run(run())


# ---------------------------------------------------------------- G5 auth

def _seed_auth(maker, *, lan=True, pat_revoked=False, device_revoked=False):
    from backend.account_security import PersonalApiToken
    from backend.lan_pairing import PairedDevice
    from backend.models import User, UserPreference
    from backend.token_hash import hash_token

    async def seed():
        async with maker() as db:
            db.add(User(id="u1", username="a", password_salt="s",
                        password_hash="h"))
            db.add(UserPreference(
                user_id="u1",
                settings_json=json.dumps({"LAN_ENABLED": lan})))
            db.add(PersonalApiToken(
                id="pat1", user_id="u1", name="t",
                token_hash=hash_token("sg_pat_test123"),
                prefix="sg_pat_test", scopes_json='["admin-lite"]',
                # Wall-clock last_used/expires below: auth compares
                # to real now, so fixed NOW was a time bomb — the
                # >60s-stale touch added an UPDATE to the PAT query
                # count and the device read device_expired instead
                # of lan_disabled (both failed from 2026-12-20).
                created_at=NOW, last_used_at=datetime.now(UTC),
                revoked_at=NOW if pat_revoked else None))
            db.add(PairedDevice(
                id="dev1", user_id="u1", device_name="phone",
                token_hash=hash_token("devtoken123"), created_at=NOW,
                expires_at=datetime.now(UTC) + timedelta(days=1),
                last_used_at=datetime.now(UTC),
                revoked_at=NOW if device_revoked else None))
            await db.commit()

    asyncio.run(seed())


def test_auth_pat_one_query_device_two():
    from backend.auth import get_current_user

    maker, seen = _db()
    _seed_auth(maker)

    async def run():
        async with maker() as db:
            seen["n"] = 0
            user = await get_current_user(
                _request(), "Bearer sg_pat_test123", db)
            assert user.id == "u1"
            assert seen["n"] == 1
        async with maker() as db:
            seen["n"] = 0
            user = await get_current_user(
                _request(), "Bearer devtoken123", db)
            assert user.id == "u1"
            assert seen["n"] == 2

    asyncio.run(run())


def test_auth_error_details_preserved():
    from backend.auth import get_current_user
    from fastapi import HTTPException

    maker, _seen = _db()
    _seed_auth(maker, lan=False, pat_revoked=True, device_revoked=True)

    async def run():
        async with maker() as db:
            with pytest.raises(HTTPException) as exc:
                await get_current_user(_request(),
                                       "Bearer sg_pat_test123", db)
            assert exc.value.detail == "token_revoked"
        async with maker() as db:
            with pytest.raises(HTTPException) as exc:
                await get_current_user(_request(),
                                       "Bearer devtoken123", db)
            assert exc.value.detail == "device_revoked"
        async with maker() as db:
            with pytest.raises(HTTPException) as exc:
                await get_current_user(_request(),
                                       "Bearer sg_pat_unknown", db)
            assert exc.value.status_code == 401

    asyncio.run(run())

    maker2, _seen2 = _db()
    _seed_auth(maker2, lan=False)

    async def run_lan_off():
        async with maker2() as db:
            with pytest.raises(HTTPException) as exc:
                await get_current_user(_request(),
                                       "Bearer devtoken123", db)
            assert exc.value.detail == "lan_disabled"

    asyncio.run(run_lan_off())


# --------------------------------------------------------------- G6 scrub

@pytest.mark.parametrize("label", [
    "license key", "licence key", "activation key", "product key",
    "serial key", "recovery key", "security key", "consumer key",
    "app key", "client key", "server key", "service key",
    "account key",
])
def test_scrub_space_form_key_labels(label):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    for text in (f"{label} {SECRET}", f"my {label} is {SECRET}"):
        assert SECRET not in redact_secrets(text)
        assert SECRET not in redact_error_message(text)


@pytest.mark.parametrize("label", [
    "secret_key_base", "api_key_id", "api_key_value",
    "access_key_id", "aws_access_key_id", "private_key_hex",
    "signing_key_id", "encryption_key_id", "master_key_id",
    "token_value", "password_value", "secret_value",
    "credential_value", "auth_token_value", "session_token_value",
    "refresh_token_value", "access_token_value",
    "client_secret_value",
])
def test_scrub_suffixed_secret_labels(label):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    for text in (f"{label}={SECRET}", f"{label}: {SECRET}"):
        assert SECRET not in redact_secrets(text)
        assert SECRET not in redact_error_message(text)


@pytest.mark.parametrize("text", [
    "license key is required",
    "product key features list",
    f"public_key={SECRET}",
    "token_count=5",
    "tokenCount=5",
    "secretary=alice123",
    "passwordless login is enabled",
])
def test_scrub_negatives_survive(text):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    assert redact_secrets(text) == text
    assert redact_error_message(text) == text


# ------------------------------------------------- G7 notebook index rebuild

def test_notebook_index_rebuild_links():
    from backend.api_routes.notebooks_routes import _rebuild_note_index
    from backend.models import Notebook, NotebookNote
    from backend.note_graph_models import NoteLinkIndex

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(Notebook(id="nb1", user_id="u1", name="n"))
            db.add(NotebookNote(id="n1", notebook_id="nb1", user_id="u1",
                                title="Alpha",
                                content="see [[Beta]] and [g](Gamma.md)"))
            db.add(NotebookNote(id="n2", notebook_id="nb1", user_id="u1",
                                title="Beta", content="plain, no links"))
            db.add(NotebookNote(id="n3", notebook_id="nb1", user_id="u1",
                                title="Gamma", content="back [[alpha]]"))
            await db.commit()
        async with maker() as db:
            seen["n"] = 0
            seen["statements"].clear()
            await _rebuild_note_index(db, "nb1")
            rows = (await db.execute(select(
                NoteLinkIndex.source_note_id,
                NoteLinkIndex.target_title,
                NoteLinkIndex.target_note_id,
                NoteLinkIndex.kind))).all()
        got = {(r[0], r[1], r[2], r[3]) for r in rows}
        assert got == {("n1", "Beta", "n2", "wikilink"),
                       ("n1", "Gamma", "n3", "markdown"),
                       ("n3", "alpha", "n1", "wikilink")}
        # Content hauled only for link-bearing notes: the content
        # SELECT filters on the link shapes.
        content_selects = [s for s in seen["statements"]
                           if "notebook_notes" in s and "content" in s
                           and s.lstrip().upper().startswith("SELECT")]
        assert content_selects
        assert all("LIKE" in s.upper() for s in content_selects)

    asyncio.run(run())
