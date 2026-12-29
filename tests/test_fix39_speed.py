"""FIX39-D hunt — speed/performance/memory/security.

6 defect groups fixed:

1. PAT multi-model spend doors still open: council deliberate
   (3 calls/lens + chairman), compare + compare/stream (2-4
   models x up to 128k tokens), learn roundtable (3 x rounds +
   summary), group-chat turn (up to 6 speakers). Session-only.
2. Task lists (hub / goal / project) shipped every description
   whole (200 x 10,000 = 2.07 MB) for screens showing
   title/status/priority. Omitted; detail whole, search intact.
3. Notebook description unbounded on write, rode the list whole
   (100 x 20 KB = 2.01 MB). Capped 2,000 on write, substr in
   SQL on the list; detail whole.
4. Project list shipped instructions + memory whole plus a
   revision hashed over them (100 = 428 KB) for id/name +
   first-line screens. Memory/revision omitted, instructions =
   the exact first line the screen derives; detail whole.
5. Secret scrub leaked stability/heygen/tavily/exa/serper/
   brave/jina/voyage/pinecone/weaviate/qdrant/aws *_key and
   scratch_codes, in both mirrored pattern lists.
6. Motion persist read the whole rendered video + frames into
   RAM beside the stored copy (32 MB video: 33.6 MB peak).
   Streamed 64 KB copy: 0.14 MB peak, same attachment answer.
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

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_fix36_perf import _db, _user  # noqa: E402

# ---------------------------------------------------------------- G1 PAT

def test_pat_multi_model_spend_doors_session_only():
    from backend.account_security import pat_allows

    blocked = [
        "/api/teams/council/deliberate",
        "/api/compare",
        "/api/compare/stream",
        "/api/learn/roundtable",
        "/api/group-chats/g1/turn",
    ]
    for path in blocked:
        for scopes in (["admin-lite"], ["chat"], ["read"], ["notify"]):
            assert not pat_allows(scopes, "POST", path), (scopes, path)
    # Dry-route/analyze (no model call), synthesize/review/redo
    # (single call), arena vote, reads, ordinary writes stay.
    assert pat_allows(["admin-lite"], "POST",
                      "/api/teams/council/dry-route")
    assert pat_allows(["admin-lite"], "POST", "/api/compare/analyze")
    assert pat_allows(["admin-lite"], "POST",
                      "/api/compare/synthesize")
    assert pat_allows(["admin-lite"], "POST", "/api/arena/vote")
    assert pat_allows(["admin-lite"], "POST",
                      "/api/group-chats/g1/messages/m1/redo")
    assert pat_allows(["read"], "GET", "/api/teams/council/lenses")
    assert pat_allows(["admin-lite"], "POST", "/api/chats/c1/messages")


# ------------------------------------------------------- G2/G3/G4 lists

def test_light_lists():
    from backend.api_routes.goals_routes import (
        get_task,
        list_goal_tasks,
        list_tasks,
    )
    from backend.api_routes.notebooks_routes import (
        NotebookIn,
        NotebookUpdateIn,
        get_notebook,
        list_notebooks,
    )
    from backend.api_routes.projects_routes import (
        get_project,
        list_project_tasks,
        list_projects,
    )
    from backend.goal_models import Goal, Task
    from backend.models import Notebook, Project
    from pydantic import ValidationError

    # Notebook description write cap (create + update).
    with pytest.raises(ValidationError):
        NotebookIn(name="N", description="x" * 2001)
    with pytest.raises(ValidationError):
        NotebookUpdateIn(description="x" * 2001)
    assert NotebookIn(name="N", description="x" * 2000).description

    maker = _db()

    async def run():
        async with maker() as db:
            _user(db)
            db.add(Goal(id="goal1", user_id="u1", title="G"))
            db.add(Project(id="proj00000001", user_id="u1", name="P",
                           instructions="  First line here  \n"
                                        + "i" * 1990,
                           memory="m" * 2000))
            db.add(Project(id="proj00000002", user_id="u1", name="Q",
                           instructions="\nsecond line only",
                           memory="secret memory"))
            db.add(Task(id="t1", user_id="u1", goal_id="goal1",
                        project_id="proj00000001", title="T1",
                        description="d" * 10000, status="backlog"))
            db.add(Notebook(id="nb1", user_id="u1", name="N1",
                            description="n" * 20000))
            await db.commit()
            u = SimpleNamespace(id="u1")

            tasks = await list_tasks(empty_request(), q="dddd", limit=200, db=db, user=u)
            assert tasks["total"] == 1  # search still matches body
            row = tasks["tasks"][0]
            assert "description" not in row
            assert row["title"] == "T1" and row["status"] == "backlog"
            goal_tasks = await list_goal_tasks(
                empty_request(), "goal1", db=db, user=u)
            assert "description" not in goal_tasks["tasks"][0]
            proj_tasks = await list_project_tasks(
                "proj00000001", db=db, user=u)
            assert "description" not in proj_tasks["tasks"][0]
            detail = await get_task(empty_request(), "t1", db=db, user=u)
            assert detail["description"] == "d" * 10000

            notebooks = await list_notebooks(db=db, user=u)
            assert notebooks["notebooks"][0]["description"] == "n" * 2000
            nb_detail = await get_notebook("nb1", db=db, user=u)
            assert nb_detail["description"] == "n" * 20000

            projects = json.loads(
                (await list_projects(empty_request(), q="", db=db, user=u)).body)
            by_name = {p["name"]: p for p in projects["projects"]}
            assert by_name["P"]["instructions"] == "First line here"
            # First line empty -> screen's "No instructions yet".
            assert by_name["Q"]["instructions"] is None
            for p in projects["projects"]:
                assert "memory" not in p
                assert "settings_revision" not in p
            # Search still matches full instructions in SQL.
            found = json.loads(
                (await list_projects(empty_request(), q="iiii", db=db, user=u)).body)
            assert [p["name"] for p in found["projects"]] == ["P"]
            proj_detail = json.loads(
                (await get_project("proj00000001", db=db, user=u)).body)
            assert proj_detail["memory"] == "m" * 2000
            assert proj_detail["instructions"].endswith("i" * 1990)
            assert proj_detail["settings_revision"]

    asyncio.run(run())


# ------------------------------------------------------------- G5 scrub

def test_secret_scrub_provider_keys_and_scratch_codes():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    leaked = [
        "stability_key", "heygen_key", "tavily_key", "exa_key",
        "serper_key", "brave_key", "jina_key", "voyage_key",
        "pinecone_key", "weaviate_key", "qdrant_key", "aws_key",
        "scratch_codes",
    ]
    for label in leaked:
        text = f"{label}=abc123def456"
        assert "abc123def456" not in redact_secrets(text), label
        assert "abc123def456" not in redact_error_message(text), label
    for keep in ("sort_key=abc123", "cache_key=user:42",
                 "primary_key=42", "public_key=ssh-rsaAAA",
                 "status_code=200", "token_count=1234",
                 "promo_code=SAVE10", "client_id=abc123"):
        assert redact_secrets(keep) == keep, keep
        assert redact_error_message(keep) == keep, keep


# --------------------------------------------------- G6 streamed motion

def test_motion_persist_streamed(tmp_path, monkeypatch):
    from backend import motion_explainer as me
    from backend.config import settings
    from backend.media_store import (
        load_media_attachment,
        save_media_file,
        save_media_file_from_path,
    )

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "up")
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x" * (8 * 1024 * 1024))
    frame = tmp_path / "f.png"
    frame.write_bytes(b"y" * 4096)
    rendered = {
        "video_path": str(video), "duration_s": 1.5, "width": 4,
        "height": 3, "codec": "h264", "engine": "e",
        "engine_python": None, "quality": "medium", "log": "",
        "storyboard": [{"file": str(frame), "step": 1, "title": "s",
                        "timestamp_s": 0.5, "width": 4, "height": 3}],
        "_tmpdir": str(tmp_path / "tmp"),
    }
    (tmp_path / "tmp").mkdir()
    tracemalloc.start()
    out = me.persist_motion_result(rendered, "u1", job_id="j1")
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 2 * 1024 * 1024, peak
    att = load_media_attachment(out["video"]["media_id"], user_id="u1")
    assert att is not None and att.size_bytes == 8 * 1024 * 1024
    assert att.kind == "video"
    assert out["frame_count"] == 1

    # Same answers as the bytes path: empty refused, bytes exact.
    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    with pytest.raises(ValueError):
        save_media_file_from_path(empty, "e.mp4", "video/mp4",
                                  owner_id="u1")
    small = tmp_path / "s.png"
    small.write_bytes(b"png-bytes")
    from_path = save_media_file_from_path(
        small, "s.png", "image/png", owner_id="u1")
    from_bytes = save_media_file(
        b"png-bytes", "s.png", "image/png", owner_id="u1")
    assert from_path.size_bytes == from_bytes.size_bytes == 9
    assert from_path.kind == from_bytes.kind == "image"
