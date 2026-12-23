"""FIX14 hunt — speed / performance / memory (fix round 14).

Measured before (base 0fc7bf11, SQL-counter + timing probe on the
throttled VM): undo goal-restore relinking 200 tasks = 402 queries
(~354 ms); background-turn reconcile (runs on every 3 s poll) loaded
full turn rows — 20 queued turns with 50k content + 80k steer JSON
each is ~2.6 MB hauled per poll to read id/status/chat_id; image
mask feather of a 9 MP PNG ~1,019 ms, two-photo compare ~802 ms and
pixel-RAG tile slicing of a 1600x8000 page ~1,653 ms all ran on the
event loop; media graph execution (TTS/image nodes) and voice-ask
TTS synthesis ran synchronously in async endpoints; the prompt-cache
affinity registry grew one entry per distinct system-prompt prefix
forever (2,000 prefixes -> 2,000 entries, never evicted).
"""
from __future__ import annotations

import asyncio
import json
import os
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
        f"sqlite+aiosqlite:///{tmp_path / 'fix14.db'}")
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


# ---------------------------------------------------------------- N+1 / row weight

def test_undo_goal_relink_is_one_update_not_n_gets(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.database import AsyncSessionLocal
    from backend.goal_models import Task
    from backend.undo_journal import _restore_goal
    from sqlalchemy import select

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            await _seed_user(db, "u2")
            for i in range(200):
                db.add(Task(id=f"task{i}", user_id="u1", title=f"T{i}"))
            # Must NOT relink: another owner's, already-linked, missing,
            # and a duplicate id (counted once, as before).
            db.add(Task(id="other", user_id="u2", title="x"))
            db.add(Task(id="linked", user_id="u1", title="x",
                        goal_id=None))
            await db.commit()
            from backend.goal_models import Goal
            db.add(Goal(id="g-other", user_id="u1", title="other"))
            await db.flush()
            linked = await db.get(Task, "linked")
            linked.goal_id = "g-other"
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            msg = await _restore_goal(db, "u1", {
                "goal": {"id": "g1", "title": "G"},
                "relink_task_ids": [f"task{i}" for i in range(200)]
                + ["other", "linked", "missing", "task0"]})
            await db.commit()
        assert "200 task(s) linked back" in msg
        # Was 402 queries for 200 tasks.
        assert counter["n"] <= 8, counter["stmts"]
        async with AsyncSessionLocal() as db:
            rows = dict((await db.execute(
                select(Task.id, Task.goal_id))).all())
        assert rows["task199"] == "g1"
        assert rows["other"] is None
        assert rows["linked"] == "g-other"

    asyncio.run(run())


def test_reconcile_background_turns_reads_columns_only(
        tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    import backend.chat_depth as cd
    from backend.database import AsyncSessionLocal
    from backend.models import BackgroundTurn, Chat

    monkeypatch.setattr(cd, "schedule_pump", lambda cid: None)

    async def run():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(Chat(id="c1", owner_id="u1", title="t"))
            await db.flush()
            for i in range(5):
                db.add(BackgroundTurn(
                    id=f"t{i}", chat_id="c1", user_id="u1", model="m",
                    content="x" * 50_000, status="queued",
                    steer_json=json.dumps(["y" * 4000] * 20)))
            db.add(BackgroundTurn(
                id="dead", chat_id="c1", user_id="u1", model="m",
                content="x" * 50_000, status="running"))
            await db.commit()
        counter = _sql_counter()
        async with AsyncSessionLocal() as db:
            out = await cd.reconcile_background_turns(db, "u1")
        assert out == {"interrupted": 1, "resumed_chats": 1}
        selects = [s for s in counter["stmts"]
                   if s.lstrip().upper().startswith("SELECT")]
        assert selects
        # The 3 s poll must not haul content/steer_json per turn.
        assert all("content" not in s and "steer_json" not in s
                   for s in selects), selects

    asyncio.run(run())


# ---------------------------------------------------------------- event-loop blocking

def _png_b64(real_pil, size=(64, 64)):
    import base64
    import io

    buf = io.BytesIO()
    real_pil.new("RGBA", size, (255, 0, 0, 128)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def test_image_mask_compare_analyze_off_event_loop(monkeypatch, real_pil):
    """Feather/compare/analyze are Pillow CPU (9 MP feather measured
    ~1 s); they must not stall chat streaming on the loop."""
    import backend.api_routes.image_routes as ir
    import backend.image_ops as ops
    import backend.vision.analysis as va

    monkeypatch.setattr(ir, "_require_image_gen", lambda: None)
    seen = {}
    real_feather, real_compare, real_analyze = (
        ops.feather_mask, ops.compare_images, va.analyze_image)

    def feather(*a, **k):
        seen["feather"] = threading.get_ident()
        return real_feather(*a, **k)

    def compare(*a, **k):
        seen["compare"] = threading.get_ident()
        return real_compare(*a, **k)

    def analyze(*a, **k):
        seen["analyze"] = threading.get_ident()
        return real_analyze(*a, **k)

    monkeypatch.setattr(ops, "feather_mask", feather)
    monkeypatch.setattr(ir, "compare_images", compare)
    monkeypatch.setattr(va, "analyze_image", analyze)
    main_thread = threading.get_ident()
    b64 = _png_b64(real_pil)

    async def run():
        out = await ir.build_mask_endpoint(
            ir.MaskIn(mask_b64=b64, feather_radius=2.0))
        assert out["mask_b64"]
        out = await ir.compare_image_endpoint(
            ir.ImageOpIn(image_b64=b64, other_b64=b64),
            current_user=SimpleNamespace(id="u1"))
        assert out["identical_pixels"] is True
        out = await ir.analyze_image_endpoint(
            ir.ImageAnalyzeIn(image_b64=b64),
            current_user=SimpleNamespace(id="u1"))
        assert out["analysis"]

    asyncio.run(run())
    assert set(seen) == {"feather", "compare", "analyze"}, seen
    assert all(t != main_thread for t in seen.values()), seen


def test_pixel_slice_and_profile_cleanup_off_event_loop(
        tmp_path, monkeypatch, real_pil):
    """Tile slicing a full-page screenshot measured ~1.65 s sync;
    read+slice+profile rmtree must run in a thread."""
    import backend.pixel_rag as pr

    seen = {}
    real_slice = pr.slice_tiles

    def slice_spy(png_bytes, **k):
        seen["slice"] = threading.get_ident()
        return real_slice(png_bytes, **k)

    monkeypatch.setattr(pr, "slice_tiles", slice_spy)

    def fake_driver(*args, **kwargs):
        # run_browser_actions(mode, actions, profile, driver_runner=..)
        profile = Path(args[2])
        shots = profile / "screenshots"
        shots.mkdir(parents=True, exist_ok=True)
        shot = shots / "page.png"
        real_pil.new("RGB", (800, 2000), (10, 20, 30)).save(shot)
        return SimpleNamespace(
            out_of_scope=False, barrier=None,
            results=[{"action": "navigate", "status": 200}],
            screenshot_paths=[str(shot)])

    import backend.browser_agent as ba
    import backend.ingest_url as iu
    monkeypatch.setattr(ba, "run_browser_actions",
                        lambda *a, **k: fake_driver(*a, **k))
    def fake_resolve(url, *, allow_private=False):
        # Pixel render is public-only: never opt into LAN targets.
        assert allow_private is False
        return SimpleNamespace(host="example.com",
                               addresses=["93.184.216.34"])
    monkeypatch.setattr(iu, "resolve_url", fake_resolve)
    main_thread = threading.get_ident()
    out = asyncio.run(pr.render_page_tiles("https://example.com/"))
    assert out["tiles"] and out["page_height"] == 2000
    assert seen["slice"] != main_thread


def test_graph_voice_and_heal_sync_work_off_event_loop_source_pin():
    """Media-graph execution runs TTS/image-generation nodes and
    voice-ask synthesises speech — both synchronous engine work that
    was called inline in async endpoints; the browser heal merge
    copied screenshots + rmtree'd a Chromium profile inline."""
    backend = _ROOT / "mainfiles" / "backend"
    graph = (backend / "api_routes" / "media_pipeline_routes.py").read_text(encoding="utf-8")
    assert "asyncio.to_thread(\n                execute_graph" in graph
    assert "out = execute_graph(" not in graph
    voice = (backend / "api_routes" / "voice_routes.py").read_text(encoding="utf-8")
    assert "audio, mime = synthesize(answer)" not in voice
    assert "run_in_threadpool(\n                    synthesize, answer)" in voice
    security = (backend / "api_routes" / "security_routes.py").read_text(encoding="utf-8")
    assert "await asyncio.to_thread(\n                            _merge_heal_screenshots" in security \
        or "_merge_heal_screenshots," in security


# ---------------------------------------------------------------- unbounded registries

def test_affinity_registry_is_bounded_lru():
    """One entry per distinct system-prompt prefix, forever: 2,000
    prefixes held 2,000 entries. Cap with LRU eviction; the warm
    prefix a live conversation uses must survive."""
    from backend import context_efficiency as ce

    ce.reset_all_for_testing()
    try:
        def msgs(i):
            return [{"role": "system",
                     "content": f"system variant {i} " + "z" * 500}]

        for i in range(2000):
            ce.record_affinity("u1", msgs(i), f"m{i}", "openai")
        assert len(ce._affinity) <= ce._MAX_AFFINITY_ENTRIES
        # Newest survives, oldest evicted.
        assert ce.affinity_model("u1", msgs(1999)) == "m1999"
        assert ce.affinity_model("u1", msgs(0)) is None
        # Re-recording refreshes recency.
        ce.record_affinity("u1", msgs(1500), "m1500b", "openai")
        for i in range(2000, 2400):
            ce.record_affinity("u1", msgs(i), f"m{i}", "openai")
        assert ce.affinity_model("u1", msgs(1500)) == "m1500b"
        assert len(ce._affinity) <= ce._MAX_AFFINITY_ENTRIES
    finally:
        ce.reset_all_for_testing()


def test_lesson_player_registry_is_bounded(monkeypatch):
    """Non-transient lesson players never expired and the registry
    had no cap: every create held its scenes for the process life."""
    import backend.api_routes.deep_routes as dr

    dr._LESSON_PLAYERS.clear()
    scene = {"index": 0, "title": "s", "actions": [
        {"type": "speech", "text": "hello"}]}
    try:
        async def run():
            first = None
            for _ in range(dr._MAX_LESSON_PLAYERS + 25):
                out = await dr.lesson_player_create(
                    dr.LessonPlayerCreateIn(scenes=[scene]),
                    user=SimpleNamespace(id="u1"))
                first = first or out["player_id"]
            return first

        first = asyncio.run(run())
        assert len(dr._LESSON_PLAYERS) <= dr._MAX_LESSON_PLAYERS
        assert first not in dr._LESSON_PLAYERS  # oldest evicted
    finally:
        dr._LESSON_PLAYERS.clear()


def test_large_base64_decode_off_event_loop(monkeypatch):
    """32 MB base64 decode measured ~114 ms CPU inline in async
    image endpoints; large payloads decode in the threadpool,
    small ones stay inline."""
    import base64 as b64mod

    import backend.api_routes.image_routes as ir

    seen = {}
    real = ir._decode_b64

    def spy(value, field):
        seen.setdefault("threads", []).append(threading.get_ident())
        return real(value, field)

    monkeypatch.setattr(ir, "_decode_b64", spy)
    large = b64mod.b64encode(b"x" * 400_000).decode()
    out = asyncio.run(ir._decode_b64_async(large, "image_b64"))
    assert out == b"x" * 400_000
    assert seen["threads"][0] != threading.get_ident()
    small = b64mod.b64encode(b"tiny").decode()
    assert asyncio.run(ir._decode_b64_async(small, "image_b64")) == b"tiny"
    assert seen["threads"][1] == threading.get_ident()
