"""FIX17 hunt — speed / performance / memory (fix round 17).

Measured before (base 4538e10e, seeded 20,000-row probes on the
throttled VM, median of 30): project chat list ~90 ms (SCAN in
updated_at order), chat owner count ~17 ms (SCAN), notifications
inbox ~8.3 ms (single-column index + temp B-tree sort over every
row the owner ever received), media-jobs list ~85 ms (same shape
over input/result JSON pages), project members by user ~1.2 ms
(SCAN), engineering stages by pipeline ~18 ms (SCAN + sort, no
index at all); the background-turn 3 s poll, durable-task claim,
agent/automation/workflow run lists and spec-chain pipeline reads
had the same shape. Cancel/pause flag registries (media, crawl,
workflow), compression totals, the voice-engine cache, settings
write locks and staged memory touches were unbounded. Mask
re-encode and describe-image re-encode ran on the event loop
(8 MiB base64 encode ~52 ms) while their decodes already hopped
threads. backend.document (58 KB) compiled at startup only for
truncate_preview (via the eager file_preview helper) and two
backend.api re-exports. First load merged fix17: 454,676 B gz (UI/content/e2e text+CSS; speed batch itself unchanged)
(budget 455,000). Owner speed is fast — protected, no frontend
change this round.
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import os
import re
import subprocess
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
        f"sqlite+aiosqlite:///{tmp_path / 'fix17.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


# ---------------------------------------------------------------- indexes

_EXPECTED_INDEXES = {
    "chats": {"ix_chats_project_updated", "ix_chats_owner_created"},
    "notifications": {"ix_notifications_user_created",
                      "ix_notifications_user_read_created"},
    "background_turns": {"ix_background_turns_chat_user_created",
                         "ix_background_turns_user_status"},
    "project_members": {"ix_project_members_user_project"},
    "media_jobs": {"ix_media_jobs_user_created"},
    "agent_runs": {"ix_agent_runs_user_created"},
    "automation_runs": {"ix_automation_runs_automation_created"},
    "workflow_runs": {"ix_workflow_runs_workflow_started",
                      "ix_workflow_runs_user_started"},
    "engineering_stages": {"ix_engineering_stages_pipeline_position"},
    "spec_chain_artifacts": {
        "ix_spec_chain_artifacts_pipeline_stage_position"},
    "pipeline_task_runs": {"ix_pipeline_task_runs_pipeline_created"},
    "pipeline_review_packages": {
        "ix_pipeline_review_packages_pipeline_created"},
    "pipeline_chain_reviews": {
        "ix_pipeline_chain_reviews_pipeline_created"},
    "durable_tasks": {"ix_durable_tasks_user_status_created",
                      "ix_durable_tasks_user_created"},
}


def test_speed_indexes_registered_and_mirrored(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.database import Base, _register_models

    _register_models()
    by_table = {
        name: {index.name for index in table.indexes}
        for name, table in Base.metadata.tables.items()}
    migration = (_ROOT / "mainfiles/backend/migrations/versions"
                 / "f17spd1a2b3c4_speed_indexes.py").read_text(encoding="utf-8")
    assert 'down_revision: str | Sequence[str] | None = "f16spd1a2b3c4"' \
        in migration
    for table, names in _EXPECTED_INDEXES.items():
        assert names <= by_table[table], (table, by_table[table])
        for name in names:
            assert name in migration, name


def test_hot_queries_use_the_new_indexes(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.database import get_engine
    from sqlalchemy import text

    async def run():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat, MediaJob, Notification, Project, User

        async with AsyncSessionLocal() as db:
            db.add(User(id="u1", username="u1",
                        password_salt="s", password_hash="h"))
            await db.flush()
            db.add(Project(id="p1", user_id="u1", name="P"))
            await db.flush()
            for i in range(300):
                db.add(Chat(id=f"c{i}", title="t", model="m",
                            project_id="p1", owner_id="u1"))
                db.add(Notification(
                    id=f"n{i}", user_id="u1", dedup_key=f"k{i}",
                    kind="k", title="t", body="b", source_type="s",
                    source_id="x", read=False))
                db.add(MediaJob(id=f"m{i}", user_id="u1",
                                kind="image", status="done"))
            await db.commit()
        engine = get_engine()
        plans = {}
        async with engine.connect() as conn:
            for label, sql in (
                ("project_chats",
                 "SELECT id FROM chats WHERE project_id='p1'"
                 " AND archived_at IS NULL"
                 " ORDER BY updated_at DESC, id LIMIT 101"),
                ("inbox",
                 "SELECT id FROM notifications WHERE user_id='u1'"
                 " ORDER BY created_at DESC LIMIT 50"),
                ("unread",
                 "SELECT id FROM notifications WHERE user_id='u1'"
                 " AND read=0 ORDER BY created_at DESC LIMIT 50"),
                ("media_jobs",
                 "SELECT id FROM media_jobs WHERE user_id='u1'"
                 " ORDER BY created_at DESC LIMIT 100"),
            ):
                rows = (await conn.execute(
                    text(f"EXPLAIN QUERY PLAN {sql}"))).fetchall()
                plans[label] = " ".join(str(r[-1]) for r in rows)
        assert "ix_chats_project_updated" in plans["project_chats"], plans
        assert "ix_notifications_user_created" in plans["inbox"], plans
        assert ("ix_notifications_user_read_created" in plans["unread"]
                or "ix_notifications_user_created" in plans["unread"]), plans
        assert "ix_media_jobs_user_created" in plans["media_jobs"], plans
        for label, plan in plans.items():
            assert "TEMP B-TREE" not in plan, (label, plan)

    asyncio.run(run())


# ------------------------------------------------------- bounded registries

def test_cancel_pause_registries_bounded():
    from backend import crawl_job, workflows
    from backend.api_routes import media_jobs_routes as mj

    mj._CANCELLED_MEDIA_JOBS.clear()
    for i in range(mj._CANCELLED_MEDIA_JOBS_MAX + 100):
        mj.request_media_job_cancel(f"j{i}")
    assert len(mj._CANCELLED_MEDIA_JOBS) == mj._CANCELLED_MEDIA_JOBS_MAX
    assert mj.is_media_job_cancelled(
        f"j{mj._CANCELLED_MEDIA_JOBS_MAX + 99}")
    assert not mj.is_media_job_cancelled("j0")  # oldest stale evicted
    mj._clear_media_job_cancel(f"j{mj._CANCELLED_MEDIA_JOBS_MAX + 99}")
    assert not mj.is_media_job_cancelled(
        f"j{mj._CANCELLED_MEDIA_JOBS_MAX + 99}")
    mj._CANCELLED_MEDIA_JOBS.clear()

    crawl_job._CANCELLED_CRAWL_JOBS.clear()
    for i in range(crawl_job._CANCELLED_CRAWL_JOBS_MAX + 10):
        crawl_job.request_crawl_cancel(f"c{i}")
    assert (len(crawl_job._CANCELLED_CRAWL_JOBS)
            == crawl_job._CANCELLED_CRAWL_JOBS_MAX)
    assert crawl_job.is_crawl_cancelled(
        f"c{crawl_job._CANCELLED_CRAWL_JOBS_MAX + 9}")
    crawl_job.clear_crawl_cancel(
        f"c{crawl_job._CANCELLED_CRAWL_JOBS_MAX + 9}")
    crawl_job._CANCELLED_CRAWL_JOBS.clear()

    workflows._PAUSED_WORKFLOW_RUNS.clear()
    workflows._CANCELLED_WORKFLOW_RUNS.clear()
    for i in range(workflows._WORKFLOW_RUN_CONTROLS_MAX + 10):
        workflows.request_workflow_run_pause(f"r{i}")
        workflows.request_workflow_run_cancel(f"r{i}")
    assert (len(workflows._PAUSED_WORKFLOW_RUNS)
            == workflows._WORKFLOW_RUN_CONTROLS_MAX)
    assert (len(workflows._CANCELLED_WORKFLOW_RUNS)
            == workflows._WORKFLOW_RUN_CONTROLS_MAX)
    probe = workflows.workflow_run_stop_probe(
        f"r{workflows._WORKFLOW_RUN_CONTROLS_MAX + 9}")
    assert probe() == "cancel"  # cancel still wins over pause
    workflows.clear_workflow_run_controls(
        f"r{workflows._WORKFLOW_RUN_CONTROLS_MAX + 9}")
    assert probe() is None
    workflows._PAUSED_WORKFLOW_RUNS.clear()
    workflows._CANCELLED_WORKFLOW_RUNS.clear()


def test_totals_engine_locks_and_touches_bounded(monkeypatch):
    from backend import context_efficiency as ce
    from backend import settings_blob, voice_engine
    from backend.memory import store as memory_store

    ce._compression_totals.clear()
    report = {"saved_chars": 3, "saved_est_tokens": 1}
    for i in range(600):
        ce._record_compression(f"owner-{i}", report)
    assert len(ce._compression_totals) == ce._COMPRESSION_TOTALS_MAX
    ce._record_compression("owner-599", report)
    assert ce._compression_totals["owner-599"]["requests"] == 2
    ce._compression_totals.clear()

    voice_engine.reset_local_engine_for_testing()
    for i in range(100):
        voice_engine.resolve_local_engine(f"http://127.0.0.1:{9000 + i}")
    assert len(voice_engine._engine_cache) == voice_engine._ENGINE_CACHE_MAX
    again = voice_engine.resolve_local_engine("http://127.0.0.1:9099")
    assert again is voice_engine._engine_cache["http://127.0.0.1:9099"]
    voice_engine.reset_local_engine_for_testing()

    async def locks():
        settings_blob._locks.clear()
        for i in range(600):
            async with settings_blob.settings_write_lock(f"u{i}"):
                pass
        assert len(settings_blob._locks) <= settings_blob._LOCKS_MAX
        # Same user still serialises on one lock object.
        async with settings_blob.settings_write_lock("u599"):
            held = settings_blob._locks["u599"]
            assert held.locked()
        settings_blob._locks.clear()

    asyncio.run(locks())

    memory_store._pending_touches.clear()
    monkeypatch.setattr(memory_store, "_touch_due", lambda _record: True)
    monkeypatch.setattr(
        memory_store, "_ensure_flush_scheduled", lambda: None)
    for i in range(memory_store._PENDING_TOUCHES_MAX + 50):
        memory_store.queue_touch(SimpleNamespace(
            id=f"m{i}", access_count=0, last_accessed=None,
            to_metadata=lambda: {"x": 1}))
    assert (len(memory_store._pending_touches)
            == memory_store._PENDING_TOUCHES_MAX)
    assert f"m{memory_store._PENDING_TOUCHES_MAX + 49}" \
        in memory_store._pending_touches
    assert "m0" not in memory_store._pending_touches
    memory_store._pending_touches.clear()


# ------------------------------------------------------- event-loop encodes

def test_mask_and_describe_encode_off_loop(monkeypatch):
    import backend.api_routes.image_routes as ir
    import backend.image_ops as ops

    seen = {}
    real_encode = base64.b64encode

    def recording_encode(data, *a, **k):
        seen.setdefault("encode_threads", []).append(
            threading.get_ident())
        return real_encode(data, *a, **k)

    monkeypatch.setattr(ir.base64, "b64encode", recording_encode)
    monkeypatch.setattr(ir, "_require_image_gen", lambda: None)
    # Feather returns a large PNG-shaped payload; only the encode
    # placement is under test, not Pillow.
    monkeypatch.setattr(
        ops, "feather_mask", lambda raw, **_kw: b"\x89PNG" + raw)
    main_thread = threading.get_ident()
    raw = b"\x00" * 400_000
    payload_b64 = real_encode(raw).decode()

    async def run_mask():
        out = await ir.build_mask_endpoint(
            ir.MaskIn(mask_b64=payload_b64, feather_radius=2.0))
        assert base64.b64decode(out["mask_b64"]) == b"\x89PNG" + raw

    asyncio.run(run_mask())
    assert seen["encode_threads"], seen
    assert all(t != main_thread for t in seen["encode_threads"]), seen

    # Describe: decode already hopped threads; the provider
    # re-encode of a large image now does too.
    seen.clear()

    async def fake_default_model_id(db, user_id=None):
        return "model-x"

    async def fake_stream(model_id, messages, db, user_id=None):
        assert messages[0]["content"][1]["image_url"]["url"].startswith(
            "data:image/png;base64,")
        yield "a description"

    monkeypatch.setattr(ir.llm, "default_model_id", fake_default_model_id)
    monkeypatch.setattr(ir.llm, "stream_completion", fake_stream)

    async def run_describe():
        out = await ir.describe_image_endpoint(
            ir.ImageOpIn(image_b64=payload_b64, prompt="describe"),
            db=None, current_user=SimpleNamespace(id="u1"))
        assert out["description"] == "a description"

    asyncio.run(run_describe())
    assert seen["encode_threads"], seen
    assert all(t != main_thread for t in seen["encode_threads"]), seen


# ---------------------------------------------------------------- startup

def test_startup_defers_document_module():
    code = (
        "import sys, backend.main\n"
        "print('backend.document' in sys.modules)\n"
        "import backend.api as api\n"
        "from backend.text_preview import truncate_preview\n"
        "assert api.truncate_preview is truncate_preview\n"
        "assert callable(api.extract_text)\n"
        "from backend.document import truncate_preview as doc_tp\n"
        "assert doc_tp is truncate_preview\n"
        "assert truncate_preview('  hi  ') == 'hi'\n"
        "print('lazy-ok')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT / "mainfiles",
        capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = proc.stdout.splitlines()
    assert lines[0] == "False", proc.stdout
    assert lines[-1] == "lazy-ok"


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
<<<<<<< HEAD
    assert source_gz == 421_455, source_gz  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert source_gz == 420_096, source_gz  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert source_gz <= 455_000
