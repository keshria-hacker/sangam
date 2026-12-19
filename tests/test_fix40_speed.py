"""FIX40-D hunt — speed/performance/memory/security.

6 defect groups fixed:

1. PAT multi-model/engine spend doors still open: chat
   multi-ask (2-4 models), prompt-ide runs (compare seam,
   128k/leg), two-axis review (2 parallel passes), media
   graph run (uncapped image/tts nodes). Session-only.
2. Eval-task list shipped prompt (8,000) + expected whole
   (200 = 1.73 MB) for name/approved/count screen. Omitted;
   create/approve whole.
3. Quality-measurement list hauled/parsed/shipped both score
   blobs incl. per_entry (50x200 = 23.8 MB) for mean_score
   screen. SQL aggregates; per_entry omitted, record whole,
   corrupt blob degrades to zeros.
4. Secret scrub leaked dev/platform *_key (clerk/discord/
   github/hf/fly/...) in both mirrored lists.
5. Local-edit/fetch/storyboard persist read whole video into
   RAM beside stored copy. Streamed from-path copy.
6. Activity feed hauled note bodies/chat/calendar/egress rows
   whole for a title list (100x20 KB = 6.2 MB peak). Light
   columns: 0.47 MB peak.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tracemalloc
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_fix36_perf import _db, _user  # noqa: E402


def test_pat_multi_model_engine_doors_session_only():
    from backend.account_security import pat_allows

    for path in ("/api/chats/c1/multi-ask", "/api/prompt-ide/runs",
                 "/api/agents/code-review/two-axis",
                 "/api/media/graph/run"):
        for scopes in (["admin-lite"], ["chat"], ["read"], ["notify"]):
            assert not pat_allows(scopes, "POST", path), (scopes, path)
    # Neighbours unchanged: side-ask (single), annotations,
    # graph validate (no engine), reads, ordinary writes.
    assert pat_allows(["admin-lite"], "POST", "/api/chats/c1/side-ask")
    assert pat_allows(["admin-lite"], "POST", "/api/prompt-ide/annotations")
    assert pat_allows(["admin-lite"], "POST", "/api/media/graph/validate")
    assert pat_allows(["read"], "GET", "/api/prompt-ide/runs")
    assert pat_allows(["admin-lite"], "POST", "/api/quick-notes")


def test_light_lists_eval_measurements_activity():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.models import EvalTask
            from backend.quality_loop_models import QualityMeasurement
            from backend.quick_notes import QuickNote

            for i in range(200):
                db.add(EvalTask(id=f"et{i}", user_id="u1", name=f"t{i}",
                                prompt="p" * 8000,
                                expected_contains="e" * 500,
                                approved=True))
            per = [{"score": 0.5, "checks": [{"detail": "d" * 200}] * 5}
                   for _ in range(200)]
            blob = json.dumps({"scored": 200, "mean_score": 0.5,
                               "passed": 200, "pass_rate": 1.0,
                               "per_entry": per})
            for i in range(50):
                db.add(QualityMeasurement(
                    id=f"qm{i}", user_id="u1", dataset_name="d",
                    dataset_version=1, label=f"m{i}", before_json=blob,
                    after_json=blob, delta=0.1))
            db.add(QualityMeasurement(
                id="qmbad", user_id="u1", dataset_name="d",
                dataset_version=1, label="bad", before_json="{corrupt",
                after_json=blob, delta=0.0))
            for i in range(100):
                db.add(QuickNote(id=f"qn{i}", user_id="u1",
                                 title=f"n{i}", body="b" * 20000,
                                 pinned=False))
            await db.commit()

            from backend.api_routes.eval_routes import list_eval_tasks
            out = await list_eval_tasks(db=db, user=u)
            assert len(json.dumps(out).encode()) < 100_000
            assert all("prompt" not in t
                       and "expected_contains" not in t
                       for t in out["tasks"])
            assert out["tasks"][0]["name"].startswith("t")

            from backend.api_routes.quality_loop_routes import (
                list_measurements)
            out = await list_measurements(db=db, user=u)
            assert len(json.dumps(out).encode()) < 100_000
            good = [m for m in out["measurements"]
                    if m["label"] != "bad"][0]
            assert good["before"] == {"scored": 200, "mean_score": 0.5,
                                      "passed": 200, "pass_rate": 1.0}
            bad = [m for m in out["measurements"]
                   if m["label"] == "bad"][0]
            assert bad["before"]["mean_score"] == 0.0
            assert bad["after"]["mean_score"] == 0.5

            from backend.quick_notes import activity_feed
            await activity_feed(db, "u1", 100)  # warm lazy imports
            tracemalloc.start()
            items = await activity_feed(db, "u1", 100)
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            assert len(items) == 100
            assert items[0]["kind"] == "note" and items[0]["title"]
            assert peak < 2 * 1024 * 1024, peak

    asyncio.run(run())


def test_secret_scrub_platform_keys():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    for label in ("clerk_key", "discord_key", "telegram_key",
                  "slack_key", "github_key", "gitlab_key",
                  "docker_key", "npm_key", "pypi_key", "vercel_key",
                  "netlify_key", "sentry_key", "datadog_key",
                  "mongodb_key", "redis_key", "csrf_key", "otp_key",
                  "totp_key", "wallet_key", "hf_key", "ollama_key",
                  "lmstudio_key", "sagemaker_key", "ec2_key",
                  "rds_key", "dynamo_key", "snowflake_key",
                  "databricks_key", "kafka_key", "rabbitmq_key",
                  "elastic_key", "solr_key", "algolia_key",
                  "typesense_key", "meilisearch_key", "chroma_key",
                  "faiss_key", "milvus_key", "lancedb_key",
                  "turso_key", "planetscale_key", "neon_key",
                  "railway_key", "fly_key", "deno_key", "bun_key"):
        text = f"{label}=abc123def456"
        assert "abc123def456" not in redact_secrets(text), label
        assert "abc123def456" not in redact_error_message(text), label
    for keep in ("sort_key=abc123", "cache_key=user:42",
                 "primary_key=42", "public_key=ssh-rsaAAA",
                 "monkey=banana123", "hockey=game1234"):
        assert redact_secrets(keep) == keep, keep
        assert redact_error_message(keep) == keep, keep


def test_media_job_persist_streamed(tmp_path, monkeypatch):
    from backend import storyboard_video
    from backend.api_routes.media_jobs_routes import _run_storyboard
    from backend.config import settings
    from backend.media_store import load_media_attachment

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "up")

    def fake_render(scenes, tmp, title=""):
        out = Path(tmp) / "sb.mp4"
        with out.open("wb") as fh:
            fh.seek(8 * 1024 * 1024 - 1)
            fh.write(b"x")
        return {"path": str(out), "filename": "sb.mp4",
                "mime_type": "video/mp4", "scene_count": 1,
                "seconds": 1.0}

    monkeypatch.setattr(storyboard_video, "render_storyboard",
                        fake_render)
    tracemalloc.start()
    out = _run_storyboard({"scenes": [{}]}, "u1")
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 2 * 1024 * 1024, peak
    att = load_media_attachment(out["media_id"], user_id="u1")
    assert att is not None and att.size_bytes == 8 * 1024 * 1024
    assert att.kind == "video"
