"""FIX15 hunt — speed / performance / memory (fix round 15).

Measured before (base ae152e80, SQL-counter + timing probes on the
throttled VM, scratch /dev/shm/s15d): hunt brain/finding upserts
were one SELECT + one COMMIT per row (100 rows = 200 SQL, ~217 /
~356 ms); embedding/indexing (knowledge ingest/extract/crawl,
connector import, notebook URL source), diagram PNG raster, image
grid PNG (9 MP ~0.5-1.1 s), RSA-2048 cert keygen (57-591 ms),
iCal parse (2,000 events ~107 ms), hunt scan/PoC review at the
200k cap (~306 / ~200 ms) and chat PDF export (200 pairs ~164 ms)
all ran on the event loop; eval/agent list reads hauled full
reply/row text to show excerpts/stats; media import decoded an
unbounded base64 string before checking its 8 MiB cap; the
inaccessible-model set and Ollama per-model maps grew per distinct
name forever; login loaded every old session and paid two commits.
First load unchanged: 450,246 B gz (budget 455,000).
"""
from __future__ import annotations

import asyncio
import gzip
import os
import re
import sys
import threading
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
        f"sqlite+aiosqlite:///{tmp_path / 'fix15.db'}")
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


# ---------------------------------------------------------------- N+1

def test_hunt_brain_and_findings_batch_upsert(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes.hunt_campaign_routes import (
        _upsert_brain_many, _upsert_findings_many)
    from backend.database import AsyncSessionLocal
    from backend.hunt_models import HuntCampaign
    from sqlalchemy import func, select
    from backend.hunt_campaign import HuntBrainEndpoint, HuntCampaignFinding

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            camp = HuntCampaign(
                id="hc1", user_id="u1", name="c", scope_json="{}",
                status="active", current_stage="sync")
            db.add(camp)
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            camp = await db.get(HuntCampaign, "hc1")
            items = [("host", f"h{i}.example.com", "d")
                     for i in range(100)]
            items.append(("host", "h0.example.com", "dup-detail"))
            added = await _upsert_brain_many(db, camp, items)
            assert added == 100
            # Was 200 SQL for 100 endpoints; preload + insert + commit.
            assert counter["n"] <= 6, counter["stmts"]
            counter["n"] = 0
            datas = [{"title": f"f{i}", "rule": "r", "file": "a.py",
                      "line": i, "severity": "high", "evidence": "e",
                      "recommendation": "x"} for i in range(100)]
            datas.append(dict(datas[0]))  # in-batch duplicate
            datas.append({"title": "norule", "rule": "", "file": "b.py",
                          "line": 1})
            datas.append({"title": "norule2", "rule": "", "file": "b.py",
                          "line": 1})  # empty rule always creates
            out = await _upsert_findings_many(db, camp, datas)
            assert [c for _r, c in out].count(True) == 102
            assert out[100][1] is False and out[100][0] is out[0][0]
            assert counter["n"] <= 6, counter["stmts"]
            # Re-run: everything dedupes, nothing created.
            assert await _upsert_brain_many(db, camp, items) == 0
            out2 = await _upsert_findings_many(db, camp, datas[:100])
            assert not any(c for _r, c in out2)
            brain = await db.scalar(select(func.count()).select_from(
                HuntBrainEndpoint))
            findings = await db.scalar(select(func.count()).select_from(
                HuntCampaignFinding))
            assert (brain, findings) == (100, 102)

    asyncio.run(run())


def test_login_bulk_session_delete_one_commit(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from datetime import UTC, datetime, timedelta

    from backend.auth import _create_session
    from backend.database import AsyncSessionLocal
    from backend.models import AuthSession, User
    from sqlalchemy import func, select

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            for i in range(50):
                db.add(AuthSession(
                    user_id="u1", token_hash=f"old{i}",
                    expires_at=datetime.now(UTC) + timedelta(days=1)))
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            user = await db.get(User, "u1")
            counter["n"] = 0
            counter["stmts"] = []
            await _create_session(user, db)
            stmts = [s.lstrip().upper() for s in counter["stmts"]]
            # No SELECT of old sessions; one DELETE + one INSERT.
            assert not any(s.startswith("SELECT") and "AUTH_SESSIONS" in s
                           for s in stmts), stmts
            assert sum(s.startswith("DELETE") for s in stmts) == 1
            assert sum(s.startswith("INSERT") for s in stmts) == 1
            count = await db.scalar(select(func.count()).select_from(
                AuthSession))
            assert count == 1

    asyncio.run(run())


# ---------------------------------------------------------------- payload

def test_eval_and_agent_lists_read_light_columns(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes.agents_routes import agent_stats
    from backend.api_routes.eval_routes import eval_results_summary
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun, CustomAgent, EvalResult, EvalTask

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(EvalTask(id="t1", user_id="u1", name="task",
                            prompt="p", expected_contains="e"))
            db.add(CustomAgent(id="a1", user_id="u1", name="agent"))
            await db.flush()
            for i in range(5):
                db.add(EvalResult(
                    id=f"er{i}", task_id="t1", user_id="u1", model="m",
                    score=1.0, passed=True, reply="x" * 50_000,
                    checks_json="[]"))
                db.add(AgentRun(
                    id=f"ar{i}", user_id="u1", kind="agent", agent_id="a1",
                    title="t", model="m", status="done", tokens=3,
                    cost_usd=0.1, steps_json='[{"kind": "tool_call"}]',
                    error="y" * 10_000))
            await db.commit()
        counter = _sql_counter()
        user = SimpleNamespace(id="u1")
        async with AsyncSessionLocal() as db:
            out = await eval_results_summary(db=db, user=user)
            assert out["total_runs"] == 5
            assert all(len(r["reply_excerpt"]) == 1000
                       for r in out["results"])
            selects = [s for s in counter["stmts"]
                       if s.lstrip().upper().startswith("SELECT")]
            assert any("substr" in s.lower() for s in selects), selects
            counter["stmts"] = []
            stats = await agent_stats("a1", db=db, current_user=user)
            assert stats["runs"] == 5 and stats["tool_calls"] == 5
            selects = [s for s in counter["stmts"]
                       if s.lstrip().upper().startswith("SELECT")]
            run_selects = [s for s in selects if "agent_runs" in s]
            assert run_selects
            assert all("error" not in s and "title" not in s
                       for s in run_selects), run_selects

    asyncio.run(run())


def test_media_import_rejects_oversized_b64_before_decode(monkeypatch):
    import backend.api_routes.media_routes as mr
    from fastapi import HTTPException

    payload = mr.MediaImportIn(
        format="sangam.media", version=1, attachment={},
        data_b64="!" * (4 * ((mr._MEDIA_EXPORT_MAX_BYTES + 2) // 3) + 4))

    async def run():
        try:
            await mr.import_media(
                payload, current_user=SimpleNamespace(id="u1"))
        except HTTPException as exc:
            # Too-large, not invalid-base64: length refused first,
            # no unbounded decode happened.
            assert exc.status_code == 422
            assert "too large" in exc.detail
        else:  # pragma: no cover
            raise AssertionError("oversized import accepted")

    asyncio.run(run())


# ---------------------------------------------------------------- event loop

def test_render_parse_keygen_off_event_loop(monkeypatch):
    import backend.api_routes.calendar_routes as cal
    import backend.api_routes.devices_routes as dev
    import backend.api_routes.diagrams_routes as diag
    import backend.api_routes.hunt_campaign_routes as hunt
    import backend.api_routes.image_overlays_routes as ov

    seen = {}
    main_thread = threading.get_ident()

    def recorder(name, result):
        def _fn(*a, **k):
            seen[name] = threading.get_ident()
            return result
        return _fn

    monkeypatch.setattr(diag, "render_png_2x", recorder("diagram", b"png"))
    monkeypatch.setattr(
        diag, "_validated_export_diagram", lambda _payload: {})
    monkeypatch.setattr(dev, "generate_cert", recorder("cert", {}))
    monkeypatch.setattr(cal, "parse_ics", recorder(
        "ics", {"events": [], "skipped": 0, "unsupported": []}))
    monkeypatch.setattr(ov, "_media_or_404",
                        lambda _mid, _uid: (None, Path("x.png")))
    monkeypatch.setattr(ov, "_read_source", lambda _stored: b"img")
    monkeypatch.setattr(ov, "_grid_for", lambda _mid, _src: ({"w": 1}, "tok"))
    monkeypatch.setattr(ov, "render_grid_png", recorder("grid", b"png"))

    async def run():
        user = SimpleNamespace(id="u1")
        await diag.export_diagram_png_endpoint(
            diag.DiagramExportIrIn(diagram={}), user=user)
        await ov.image_grid_png("m1", user=user)
        # Hunt scanner / PoC review: source pin (advance needs a
        # full stage machine; the thread hop is the contract).
        src = Path(hunt.__file__).read_text(encoding="utf-8")
        assert "await asyncio.to_thread(\n            scan_code" in src
        assert "await asyncio.to_thread(\n            run_poc_review" in src
        # Indexing sites: embedding must never run on the loop.
        for mod in ("knowledge_routes", "connectors_routes",
                    "notebooks_routes"):
            text = (_ROOT / "mainfiles/backend/api_routes"
                    / f"{mod}.py").read_text(encoding="utf-8")
            assert "asyncio.to_thread(\n" in text and \
                "index_document" in text, mod
            # Every call site rides a thread hop: removing the
            # hop lines leaves no bare index_document( call.
            stripped = "\n".join(
                line for line in text.splitlines()
                if "to_thread" not in line
                and "index_document," not in line
                and "import index_document" not in line)
            assert "index_document(" not in stripped, mod

    asyncio.run(run())
    assert seen["diagram"] != main_thread
    assert seen["grid"] != main_thread


def test_cert_and_ics_thread_hop_source_pin():
    # Direct calls need DB/request plumbing; pin the hop in source
    # (thread identity for the same pattern is proven above).
    for rel, needle in (
            ("devices_routes.py", "await asyncio.to_thread(generate_cert)"),
            ("calendar_routes.py", "await asyncio.to_thread(parse_ics, text)"),
            ("chats_routes.py", "await asyncio.to_thread(\n                render_chat_pdf")):
        text = (_ROOT / "mainfiles/backend/api_routes" / rel).read_text(
            encoding="utf-8")
        assert needle in text, rel


# ---------------------------------------------------------------- registries

def test_unbounded_registries_are_capped():
    from backend.providers import inaccessible as inacc
    from backend.providers import ollama

    inacc.clear_inaccessible()
    for i in range(2000):
        inacc.track_inaccessible(f"model-{i}")
    assert len(inacc._inaccessible_models) == inacc._MAX_INACCESSIBLE
    assert inacc.is_inaccessible("model-1999")
    assert not inacc.is_inaccessible("model-0")
    # Set-shaped compat for llm.inaccessible_models.add(...)
    inacc._inaccessible_models.add("model-x")
    assert inacc.is_inaccessible("model-x")
    inacc.clear_inaccessible()

    ollama._ctx_tier_by_model.clear()
    ollama._preload_last.clear()
    for i in range(1000):
        ollama._bounded_put(ollama._ctx_tier_by_model, f"m{i}", 4096)
        ollama._bounded_put(ollama._preload_last, f"m{i}", 1.0)
    assert len(ollama._ctx_tier_by_model) == ollama._MODEL_MAP_MAX
    assert len(ollama._preload_last) == ollama._MODEL_MAP_MAX
    ollama._ctx_tier_by_model.clear()
    ollama._preload_last.clear()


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
    # Seam: chatbox+UI CSS growth this round, measured merged.
    # P51B89-A: exact pin is canonical in fix17 (seam re-pins);
    # this duplicate keeps the durable budget invariant only.
    assert source_gz <= 455_000
