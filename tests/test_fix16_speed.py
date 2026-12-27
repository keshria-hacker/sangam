"""FIX16 hunt — speed / performance / memory (fix round 16).

Measured before (base 3f3d8060, probes on the throttled VM):
backend.hooks + backend.security_guardrails compiled at startup
only to register 6 tables (security_guardrails ~35-62 ms self);
agent import/duplicate name allocation queried one FULL
CustomAgent row per suffix (51 queries at 50 copies) and looped
forever on a 100-char base (suffix truncated away); the knowledge
graph hauled 100 files' extracted_text + 50 chats' summary/memory
columns for display fields and ran structure extraction on the
loop; artifact sheet/deck/poster validation ran on the loop
(15,000-cell workbook ~38 ms) and update queried the artifact
type twice; document-edit base64 decode (~16 ms at the 8 MiB body
tier) and generated-media decode (8 MiB ~34 ms) ran on the loop;
agent_approvals / uploaded_files / project link reverse lookups
were full scans (seeded 20,000 rows: ~1.18 / ~64 / ~0.99 ms per
query); session leases, browser registries, motion detect cache
and combo state were unbounded (5,000 leases made get_pin scan
~0.5 ms per call). First load unchanged: 453,080 B gz merged (UI batch CSS)
(budget 455,000). Owner speed is fast — protected, no frontend
change this round.
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix16.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _sql_counter():
    from backend.database import get_engine
    from sqlalchemy import event

    counter = {"n": 0, "stmts": []}

    @event.listens_for(get_engine().sync_engine, "before_cursor_execute")
    def _count(_conn, _cursor, statement, *_args):
        counter["n"] += 1
        counter["stmts"].append(statement)

    return counter


async def _seed_user(db, uid="u1"):
    from backend.models import User

    db.add(User(id=uid, username=f"user-{uid}",
                password_salt="s", password_hash="h"))
    await db.flush()


# ---------------------------------------------------------------- startup

def test_startup_defers_hooks_and_security_guardrails():
    code = (
        "import sys, backend.main\n"
        "heavy = ['backend.hooks', 'backend.security_guardrails']\n"
        "print([m for m in heavy if m in sys.modules])\n"
        "from backend.database import Base\n"
        "print(len(Base.metadata.tables))\n"
        "print(sorted(t for t in Base.metadata.tables\n"
        "             if t.startswith('security_')\n"
        "             or t == 'agent_approvals'))\n"
        # The heavy modules still resolve, re-exporting the SAME
        # classes the light modules registered.
        "from backend.hooks import AgentApproval\n"
        "from backend.agent_approval_models import AgentApproval as Light\n"
        "from backend.security_guardrails import SecurityRun\n"
        "from backend.security_models import SecurityRun as LightRun\n"
        "assert AgentApproval is Light and SecurityRun is LightRun\n"
        "print('lazy-ok')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT / "mainfiles",
        capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = proc.stdout.splitlines()
    assert lines[0] == "[]", proc.stdout
    assert lines[1] == "192"  # base 189 (pin was stale) + RAA-F 3 tables, proc.stdout
    assert "agent_approvals" in lines[2] and "security_runs" in lines[2]
    assert lines[-1] == "lazy-ok"


# ---------------------------------------------------------------- N+1

def test_agent_name_allocation_one_light_query(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes.agents_routes import _allocate_agent_name
    from backend.database import AsyncSessionLocal
    from backend.models import CustomAgent

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(CustomAgent(user_id="u1", name="Helper",
                               system_prompt="x" * 5000))
            for i in range(2, 52):
                db.add(CustomAgent(user_id="u1", name=f"Helper ({i})",
                                   system_prompt="x" * 5000))
            # Another account's names never block allocation.
            await _seed_user(db, "u2")
            db.add(CustomAgent(user_id="u2", name="Helper (52)"))
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            name = await _allocate_agent_name(db, "u1", "Helper", "paren")
            assert name == "Helper (52)"
            # Was 51 full-row queries; now one name-only query.
            assert counter["n"] == 1, counter["stmts"]
            assert "system_prompt" not in counter["stmts"][0]
            # 100-char base: the suffix used to truncate away and
            # the loop never terminated.
            long_base = "A" * 100
            db.add(CustomAgent(user_id="u1", name=long_base))
            await db.commit()
            name = await _allocate_agent_name(db, "u1", long_base, "paren")
            assert name == "A" * 96 + " (2)" and len(name) == 100
            # Duplicate style keeps its exact historical shape.
            db.add(CustomAgent(user_id="u1", name="Bot copy"))
            db.add(CustomAgent(user_id="u1", name="Bot copy 2"))
            await db.commit()
            assert await _allocate_agent_name(
                db, "u1", "Bot copy", "space") == "Bot copy 3"
            assert await _allocate_agent_name(
                db, "u1", "Fresh", "paren") == "Fresh"

    asyncio.run(run())


def test_knowledge_graph_light_columns(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes.knowledge_routes import _load_knowledge_graph
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, UploadedFile

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(UploadedFile(
                id="f1", owner_id="u1", filename="notes.md",
                stored_path="/tmp/notes.md", extension="md",
                size_bytes=123, extracted_text="# Head\n" + "x" * 100_000))
            db.add(Chat(id="c1", title="Chat one", model="m",
                        owner_id="u1", summary="s" * 5000))
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            graph = await _load_knowledge_graph(
                db, SimpleNamespace(id="u1"))
            assert graph is not None
            joined = "\n".join(counter["stmts"])
            # Display fields only: no extracted_text / summary haul.
            assert "extracted_text" not in joined, counter["stmts"]
            assert "summary" not in joined, counter["stmts"]
            counter["stmts"].clear()
            graph = await _load_knowledge_graph(
                db, SimpleNamespace(id="u1"), include_structure=True)
            assert graph is not None
            assert "extracted_text" in "\n".join(counter["stmts"])

    asyncio.run(run())


# ------------------------------------------------------- event-loop CPU

def test_artifact_validation_off_loop_for_large_content(monkeypatch):
    from backend.api_routes import artifacts_routes as ar
    from fastapi import HTTPException

    calls = []
    real = ar.run_in_threadpool

    async def recording(fn, *args, **kwargs):
        calls.append(fn.__name__)
        return await real(fn, *args, **kwargs)

    monkeypatch.setattr(ar, "run_in_threadpool", recording)
    cells = {f"{chr(65 + c)}{r}": {"value": r}
             for c in range(10) for r in range(1, 1501)}
    content = json.dumps({"sangam_sheet": 1,
                          "sheets": [{"name": "S", "cells": cells}]})
    assert len(content) > 65_536
    out = asyncio.run(ar._validate_artifact_content_async(
        "sheet", content, creating=True))
    assert out == content
    assert calls == ["_validate_artifact_content"]
    # Small content stays inline (thread hop would cost more).
    calls.clear()
    small = json.dumps({"sangam_sheet": 1, "sheets": [
        {"name": "S", "cells": {"A1": {"value": 1}}}]})
    asyncio.run(ar._validate_artifact_content_async(
        "sheet", small, creating=True))
    assert calls == []
    # Invalid large content still refuses with the same 422.
    bad = json.dumps({"sangam_sheet": 1, "sheets": [
        {"name": "S", "cells": {"A99999": {"value": 1}}}]})
    bad = bad + " " * 70_000
    try:
        asyncio.run(ar._validate_artifact_content_async(
            "sheet", bad, creating=True))
        raise AssertionError("expected 422")
    except HTTPException as exc:
        assert exc.status_code == 422


def test_document_edit_decode_and_edit_in_thread():
    from backend.api_routes.skills_v2_routes import DocEditIn, edit_document_endpoint
    from backend.skills.docgen import generate_document
    from fastapi import HTTPException

    original = generate_document(
        "docx", "T", sections=[{"heading": "H", "body": "hello world"}])
    payload = DocEditIn(
        format="docx",
        document_b64=base64.b64encode(original).decode(),
        find="hello", replace="goodbye")
    response = asyncio.run(edit_document_endpoint(payload))
    assert response.status_code == 200
    assert response.headers["X-Sangam-Replacements"] == "1"
    bad = DocEditIn(format="docx", document_b64="!!!not-base64!!!",
                    find="a", replace="b")
    try:
        asyncio.run(edit_document_endpoint(bad))
        raise AssertionError("expected 422")
    except HTTPException as exc:
        assert exc.status_code == 422
        # P51B116-G: P51B107-F replaced the "not valid base64"
        # jargon with plain words; pin them exactly, with no
        # field/encoding jargon and no echo of the bad payload.
        assert exc.detail == (
            "That document could not be read. Send the file "
            "again, then try the edit once more. Nothing was "
            "changed or downloaded.")
        assert "base64" not in str(exc.detail)
        assert "!!!not-base64!!!" not in str(exc.detail)


def test_generated_media_large_decode_off_loop(monkeypatch):
    from backend.api_routes import chat_media
    from backend.response_events import ResponseEventBuilder

    threaded = []
    real_to_thread = asyncio.to_thread

    async def recording(fn, *args, **kwargs):
        threaded.append(fn.__name__)
        return await real_to_thread(fn, *args, **kwargs)

    monkeypatch.setattr(chat_media.asyncio, "to_thread", recording)
    signature = b"\x89PNG\r\n\x1a\n"
    raw = signature + b"\x00" * 300_000
    url = "data:image/png;base64," + base64.b64encode(raw).decode()
    saved = chat_media.GeneratedMediaBuffer()
    builder = ResponseEventBuilder(provider="p", model="m")
    builder.message_start()

    async def run():
        for event in (builder.media_start("image", {"filename": "x.png"}),
                      builder.media_delta(url),
                      builder.media_end()):
            emitted = await saved.observe_async(event)
            assert emitted.content is None and emitted.metadata == {}

    asyncio.run(run())
    assert threaded == ["_add"]
    assert [asset.content for asset in saved.assets] == [raw]


# ---------------------------------------------------------------- indexes

def test_speed_indexes_registered(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.database import Base, _register_models

    _register_models()
    by_table = {
        name: {index.name for index in table.indexes}
        for name, table in Base.metadata.tables.items()}
    assert "ix_agent_approvals_status_run" in by_table["agent_approvals"]
    assert "ix_uploaded_files_owner_created" in by_table["uploaded_files"]
    assert "ix_project_files_file_id" in by_table["project_files"]
    assert ("ix_project_documents_artifact_id"
            in by_table["project_documents"])
    # The Alembic revision mirrors the same four indexes.
    migration = (_ROOT / "mainfiles/backend/migrations/versions"
                 / "f16spd1a2b3c4_speed_indexes.py").read_text(encoding="utf-8")
    for name in ("ix_agent_approvals_status_run",
                 "ix_uploaded_files_owner_created",
                 "ix_project_files_file_id",
                 "ix_project_documents_artifact_id"):
        assert name in migration


# ------------------------------------------------------- bounded registries

def test_registries_bounded():
    from backend import browser_agent as ba
    from backend import motion_explainer as me
    from backend import session_affinity as sa
    from backend.auto_routing import (
        _combo_state,
        clear_combo_state,
        combo_state,
        record_combo_success,
    )

    # Session leases: capped, refusal instead of evicting a live
    # lease; pins refresh to the expiry-order tail.
    sa.reset_for_testing()
    for i in range(2000):
        sa.acquire_lease("u", f"s{i}")
    assert len(sa._LEASES) == sa._MAX_LEASES
    assert sa.acquire_lease("u", "one-more") is None
    sa.reset_for_testing()
    sa.set_pin("u", "s", "m", "model-a")
    sa.set_pin("u", "s2", "m", "model-b")
    sa.set_pin("u", "s", "m", "model-c")  # refresh: moves to tail
    assert list(sa._PINS)[-1] == ("u", "s", "m")
    assert sa.get_pin("u", "s", "m") == "model-c"
    sa.reset_for_testing()

    # Browser registries: capped; paused/secrets evict as a pair.
    for store in (ba._BROWSER_REVIEWS, ba._BROWSER_PAUSED,
                  ba._BROWSER_SECRETS, ba._BROWSER_LIVE):
        store.clear()
    ba._BROWSER_CANCEL.clear()
    ba._BROWSER_PAUSE.clear()
    for i in range(600):
        ba.store_browser_review(f"r{i}", f"brv-{i}", "hash")
        ba.request_browser_cancel(f"r{i}")
        ba.set_browser_live(f"r{i}", "mode")
    assert len(ba._BROWSER_REVIEWS) == ba._BROWSER_REGISTRY_MAX
    assert len(ba._BROWSER_CANCEL) == ba._BROWSER_REGISTRY_MAX
    assert len(ba._BROWSER_LIVE) == ba._BROWSER_REGISTRY_MAX
    assert ba.get_browser_review("r599") is not None
    assert ba.get_browser_review("r0") is None
    for i in range(600):
        ba.store_browser_paused(f"p{i}", {"remaining_actions": []})
        ba.store_browser_secrets(
            f"p{i}", [{"name": "pw", "value": "secret"}])
    assert len(ba._BROWSER_PAUSED) <= ba._BROWSER_REGISTRY_MAX
    assert len(ba._BROWSER_SECRETS) <= ba._BROWSER_REGISTRY_MAX
    # No secret survives without its paused session (or vice versa).
    assert set(ba._BROWSER_PAUSED) == set(ba._BROWSER_SECRETS)
    for store in (ba._BROWSER_REVIEWS, ba._BROWSER_PAUSED,
                  ba._BROWSER_SECRETS, ba._BROWSER_LIVE):
        store.clear()
    ba._BROWSER_CANCEL.clear()

    # Motion detect cache: capped by interpreter path.
    me._clear_detect_cache()
    original = me._detect_engines_uncached
    me._detect_engines_uncached = lambda exe: {"engine_python": exe}
    try:
        for i in range(100):
            me.detect_engines(f"/usr/bin/python{i}")
    finally:
        me._detect_engines_uncached = original
    assert len(me._DETECT_CACHE) == me._DETECT_CACHE_MAX
    me._clear_detect_cache()

    # Combo state + per-combo usage: capped.
    clear_combo_state()
    for i in range(400):
        combo_state("u", f"combo-{i}")
    assert len(_combo_state) == 256
    for i in range(400):
        record_combo_success("u", "combo-399", f"model-{i}")
    assert len(combo_state("u", "combo-399")["usage"]) == 256
    clear_combo_state()


# ---------------------------------------------------------------- first load

def test_first_load_unchanged_within_budget():
    fe = _ROOT / "mainfiles/frontend"
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [fe / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [fe / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # P51B89-A: exact pin is canonical in fix17 (seam re-pins);
    # this duplicate keeps the durable budget invariant only.
    assert source_gz <= 455_000
