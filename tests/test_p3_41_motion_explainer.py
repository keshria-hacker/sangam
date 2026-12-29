"""P3-41 tests: Motion explainer studio (manimgx ADAPT).

Non-vacuity is the point here: a scene that renders must produce a
REAL video file (ffprobe: h264, duration > 0) plus storyboard frames
whose count == declared steps and whose timestamps match the declared
``t``; a scene with a syntax error must fail with the error surfaced,
never a fake success; a blocked import must be rejected before any
execution. The real manim render tests are gated on
``SANGAM_MOTION_ENGINE_PYTHON`` pointing at a python with manim
installed (in this environment: the scratch venv
``~/workspace/.manim-engine-check/venv``) — without it they skip with
a clear reason instead of pretending to render.
"""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.motion_explainer import (  # noqa: E402
    MOTION_TEMPLATES,
    EngineUnavailable,
    FakeEngine,
    SceneValidationError,
    _png_dimensions,
    detect_engines,
    render_motion_scene,
    select_engine,
    validate_scene_code,
    validate_steps,
)

FOURIER = MOTION_TEMPLATES[0]
PROJECTILE = MOTION_TEMPLATES[1]

ENGINE_PYTHON = os.environ.get("SANGAM_MOTION_ENGINE_PYTHON")
HAS_REAL_ENGINE = bool(ENGINE_PYTHON) and Path(ENGINE_PYTHON).exists()
real_engine = pytest.mark.skipif(
    not HAS_REAL_ENGINE,
    reason="no SANGAM_MOTION_ENGINE_PYTHON with manim (real-render tests skip)")

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _is_png(path: Path) -> bool:
    return path.exists() and path.read_bytes()[:8] == PNG_MAGIC


# ---------------------------------------------------------------------------
# Scene validation (D-P341-5)
# ---------------------------------------------------------------------------


def test_validate_accepts_templates():
    assert validate_scene_code(FOURIER["scene_code"]) == "FourierSquareWave"
    assert validate_scene_code(PROJECTILE["scene_code"]) == "ProjectileMotion"


def test_validate_rejects_syntax_error_with_line():
    bad = "from manim import *\n\n\nclass Broken(Scene):\n    def construct(self)\n        pass\n"
    with pytest.raises(SceneValidationError) as exc:
        validate_scene_code(bad)
    assert "syntax error" in str(exc.value)
    assert "line 5" in str(exc.value)


@pytest.mark.parametrize("snippet", [
    "import os\nfrom manim import *\nclass S(Scene):\n    def construct(self): pass\n",
    "import subprocess\nfrom manim import *\nclass S(Scene):\n    def construct(self): pass\n",
    "import socket\nfrom manim import *\nclass S(Scene):\n    def construct(self): pass\n",
    "from manim import *\nclass S(Scene):\n    def construct(self):\n        open('x').read()\n",
    "from manim import *\nclass S(Scene):\n    def construct(self):\n        eval('1+1')\n",
    "from manim import *\nclass S(Scene):\n    def construct(self):\n        x = (1).__class__\n",
    "from manim import *\nclass S(Scene):\n    def construct(self):\n        self.say('hello')\n",
    "from manim import *\nimport pathlib\nclass S(Scene):\n    def construct(self): pass\n",
])
def test_validate_rejects_blocked_code(snippet):
    with pytest.raises(SceneValidationError):
        validate_scene_code(snippet)


def test_validate_rejects_no_scene_and_two_scenes():
    with pytest.raises(SceneValidationError, match="exactly one"):
        validate_scene_code("from manim import *\nx = 1\n")
    with pytest.raises(SceneValidationError, match="more than one"):
        validate_scene_code(
            "from manim import *\nclass A(Scene):\n    def construct(self): pass\n"
            "class B(Scene):\n    def construct(self): pass\n")


def test_validate_steps_defaults_and_bad_shapes():
    assert validate_steps(None) == [{"title": "Opening frame", "t": 0.0}]
    assert validate_steps([]) == [{"title": "Opening frame", "t": 0.0}]
    assert validate_steps([{"title": "A", "t": 1}]) == [{"title": "A", "t": 1.0}]
    with pytest.raises(SceneValidationError):
        validate_steps([{"title": "", "t": 0}])
    with pytest.raises(SceneValidationError):
        validate_steps([{"title": "A", "t": -1}])
    with pytest.raises(SceneValidationError):
        validate_steps([{"title": "A", "t": "soon"}])
    with pytest.raises(SceneValidationError):
        validate_steps([{"title": f"S{i}", "t": i} for i in range(13)])


# ---------------------------------------------------------------------------
# Engine detection (D-P341-2)
# ---------------------------------------------------------------------------


def _check_manimgx_reason(status):
    version = tuple(map(int, status["python_version"].split(".")[:2]))
    expected = "manimgx requires Python >= 3.13" if version < (3, 13) else "manimgx is not installed"
    assert expected in status["manimgx"]["reason"]


def test_detect_engines_reports_manimgx_unavailable_with_reason():
    status = detect_engines()
    assert "manim_ce" in status and "manimgx" in status and "ffmpeg" in status
    assert status["manimgx"]["available"] is False
    _check_manimgx_reason(status)
    assert status["ffmpeg"]["available"] is True


def test_select_engine_auto_fails_honestly_without_manim(monkeypatch):
    monkeypatch.setenv("SANGAM_MOTION_ENGINE_PYTHON", sys.executable)
    with pytest.raises(EngineUnavailable, match="manim"):
        select_engine("auto")
    with pytest.raises(ValueError, match="test double"):
        select_engine("fake")
    with pytest.raises(ValueError, match="Unknown engine"):
        select_engine("nope")


def test_manimgx_engine_always_unavailable():
    import asyncio as _asyncio

    from backend.motion_explainer import ManimgxEngine

    with pytest.raises(EngineUnavailable, match="manimgx"):
        _asyncio.run(ManimgxEngine().render("x", "S", "low", Path("/tmp"), 10))


# ---------------------------------------------------------------------------
# The seam: fake engine (real video, labelled double) + failure honesty
# ---------------------------------------------------------------------------


def test_fake_engine_end_to_end_real_video_and_storyboard(tmp_path):
    steps = [{"title": "Start", "t": 0}, {"title": "Middle", "t": 1.5},
             {"title": "End", "t": 2.5}]
    rendered = asyncio.run(render_motion_scene(
        FOURIER["scene_code"], steps, quality="low", engine_obj=FakeEngine()))
    try:
        video = Path(rendered["video_path"])
        assert video.exists() and video.stat().st_size > 1000
        assert video.read_bytes()[4:8] == b"ftyp"  # real MP4 container
        assert rendered["codec"] == "h264"
        assert rendered["duration_s"] > 0
        assert rendered["engine"].startswith("fake")
        assert len(rendered["storyboard"]) == len(steps)
        for frame, step in zip(rendered["storyboard"], steps, strict=True):
            assert frame["title"] == step["title"]
            assert abs(frame["timestamp_s"] - step["t"]) < 0.06
            png = Path(frame["file"])
            assert _is_png(png), f"frame {frame['step']} is not a real PNG"
            width, height = _png_dimensions(png)
            assert (width, height) == (1280, 720)
    finally:
        import shutil

        shutil.rmtree(rendered["_tmpdir"], ignore_errors=True)


def test_syntax_error_fails_before_any_engine_runs():
    with pytest.raises(SceneValidationError, match="syntax error"):
        asyncio.run(render_motion_scene(
            "class Broken(Scene):\n    def construct(self)\n        pass\n",
            [{"title": "A", "t": 0}], engine_obj=FakeEngine()))


def test_blocked_import_fails_before_any_engine_runs():
    with pytest.raises(SceneValidationError, match="not allowed"):
        asyncio.run(render_motion_scene(
            "import os\nfrom manim import *\nclass S(Scene):\n    def construct(self): pass\n",
            None, engine_obj=FakeEngine()))


def test_fake_engine_not_selectable_by_name():
    with pytest.raises(ValueError, match="test double"):
        asyncio.run(render_motion_scene(
            FOURIER["scene_code"], None, engine="fake"))


# ---------------------------------------------------------------------------
# The real engine (gated on a manim install — never faked)
# ---------------------------------------------------------------------------


@real_engine
def test_real_manim_renders_fourier_template(monkeypatch):
    monkeypatch.setenv("SANGAM_MOTION_ENGINE_PYTHON", ENGINE_PYTHON)
    rendered = asyncio.run(render_motion_scene(
        FOURIER["scene_code"], FOURIER["steps"], quality="low"))
    try:
        video = Path(rendered["video_path"])
        assert video.exists() and video.read_bytes()[4:8] == b"ftyp"
        assert rendered["engine"] == "manim-ce"
        assert rendered["codec"] == "h264"
        assert rendered["duration_s"] > 2
        assert len(rendered["storyboard"]) == len(FOURIER["steps"])
        for frame, step in zip(rendered["storyboard"], FOURIER["steps"], strict=True):
            assert frame["title"] == step["title"]
            assert abs(frame["timestamp_s"] - step["t"]) < 0.06
            assert _is_png(Path(frame["file"]))
    finally:
        import shutil

        shutil.rmtree(rendered["_tmpdir"], ignore_errors=True)


@real_engine
def test_real_manim_renders_projectile_template(monkeypatch):
    monkeypatch.setenv("SANGAM_MOTION_ENGINE_PYTHON", ENGINE_PYTHON)
    rendered = asyncio.run(render_motion_scene(
        PROJECTILE["scene_code"], PROJECTILE["steps"], quality="low"))
    try:
        assert Path(rendered["video_path"]).read_bytes()[4:8] == b"ftyp"
        assert rendered["duration_s"] > 2
        assert len(rendered["storyboard"]) == len(PROJECTILE["steps"])
        assert all(_is_png(Path(f["file"])) for f in rendered["storyboard"])
    finally:
        import shutil

        shutil.rmtree(rendered["_tmpdir"], ignore_errors=True)


@real_engine
def test_real_manim_tex_scene_fails_honestly(monkeypatch):
    monkeypatch.setenv("SANGAM_MOTION_ENGINE_PYTHON", ENGINE_PYTHON)
    tex_scene = ("from manim import *\n\n\nclass TexScene(Scene):\n"
                 "    def construct(self):\n"
                 "        self.play(Write(Tex(r'$x^2$')))\n")
    with pytest.raises(RuntimeError, match="latex|Manim render failed"):
        asyncio.run(render_motion_scene(
            tex_scene, None, quality="low"))


def test_persist_saves_video_and_frames_as_media(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.motion_explainer import persist_motion_result

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    rendered = asyncio.run(render_motion_scene(
        FOURIER["scene_code"], [{"title": "A", "t": 0}, {"title": "B", "t": 1}],
        quality="low", engine_obj=FakeEngine()))
    result = persist_motion_result(rendered, "owner-1", job_id="mj-test",
                                   title="Fourier")
    assert result["video"]["media_id"]
    assert result["video"]["url"].endswith(result["video"]["media_id"])
    assert result["frame_count"] == 2
    assert all(f["media_id"] for f in result["storyboard"])
    assert result["recipient"]["engine"].startswith("fake")
    saved_video = tmp_path / "uploads" / "media" / f"{result['video']['media_id']}.mp4"
    assert saved_video.exists()
    assert saved_video.read_bytes()[4:8] == b"ftyp"


# ---------------------------------------------------------------------------
# API: routes, validation, job lifecycle
# ---------------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        "sqlite+aiosqlite:///" + str(tmp_path / "p341.db"))
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p341_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _poll(client, job_id, h, timeout=150.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/media-jobs/{job_id}", headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        if body["status"] in ("succeeded", "failed", "cancelled"):
            return body
        time.sleep(0.5)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s")


def test_motion_status_and_template_routes(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.get("/api/motion/engines", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["manimgx"]["available"] is False
    _check_manimgx_reason(r.json())
    r = client.get("/api/motion/templates", headers=h)
    assert r.status_code == 200, r.text
    templates = r.json()["templates"]
    assert [t["id"] for t in templates] == ["fourier", "projectile", "sorting-bars", "tex-equation"]
    assert all(t["scene_code"] and t["steps"] for t in templates)


def test_motion_job_rejects_bad_input_422(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    base = {"kind": "motion", "scene_code": FOURIER["scene_code"]}
    assert client.post("/api/media-jobs", json={"kind": "motion"}, headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={**base, "scene_code": "class Broken(Scene):\n    def construct(self)\n        pass\n"}, headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={**base, "scene_code": "import os\n" + FOURIER["scene_code"]}, headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={**base, "quality": "ultra"}, headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={**base, "engine": "fake"}, headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={**base, "engine": "nope"}, headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={**base, "steps": [{"title": "x", "t": i} for i in range(13)]}, headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={**base, "steps": [{"title": "", "t": 0}]}, headers=h).status_code == 422


def test_motion_job_engine_unavailable_fails_honestly(tmp_path, monkeypatch):
    # The server's own interpreter has no manim: the job must FAIL with
    # the unavailable message — never a fake success, never a video.
    monkeypatch.setenv("SANGAM_MOTION_ENGINE_PYTHON", sys.executable)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/media-jobs", json={
        "kind": "motion", "scene_code": FOURIER["scene_code"],
        "steps": FOURIER["steps"], "quality": "low", "title": "Fourier",
    }, headers=h)
    assert r.status_code == 202, r.text
    job = _poll(client, r.json()["id"], h, timeout=60.0)
    assert job["status"] == "failed"
    assert "that media job could not finish" in (job["error"] or "").lower()
    assert not (job["result"] or {}).get("video")


@real_engine
def test_motion_job_renders_real_video_via_api(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_MOTION_ENGINE_PYTHON", ENGINE_PYTHON)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/media-jobs", json={
        "kind": "motion", "scene_code": FOURIER["scene_code"],
        "steps": FOURIER["steps"], "quality": "low", "title": "Fourier",
    }, headers=h)
    assert r.status_code == 202, r.text
    job = _poll(client, r.json()["id"], h)
    assert job["status"] == "succeeded", job
    result = job["result"]
    video = result["video"]
    assert video["media_id"] and video["duration_s"] > 2
    assert result["engine"] == "manim-ce"
    assert result["frame_count"] == len(FOURIER["steps"])
    for frame, step in zip(result["storyboard"], FOURIER["steps"], strict=True):
        assert frame["title"] == step["title"]
        assert abs(frame["timestamp_s"] - step["t"]) < 0.06
    # The stored video bytes are a real MP4; the frames are real PNGs.
    media = client.get(f"/api/media/{video['media_id']}", headers=h)
    assert media.status_code == 200, media.text
    assert media.content[4:8] == b"ftyp"
    frame0 = client.get(f"/api/media/{result['storyboard'][0]['media_id']}", headers=h)
    assert frame0.status_code == 200
    assert frame0.content[:8] == PNG_MAGIC


def test_render_motion_scene_tool(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from backend.tools.builtin import render_motion_scene_handler
    from sqlalchemy import select

    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def _user_id():
        async with AsyncSessionLocal() as session:
            row = await session.scalar(
                select(User).where(User.username == "p341_user"))
            return row.id

    owner_id = asyncio.run(_user_id())
    # The server's own interpreter has no manim, so the background
    # render the tool schedules fails fast and honestly. Everything
    # below runs in ONE event loop: the fire-and-forget task must be
    # awaited to its terminal state inside that loop, or asyncio.run
    # cancels it at shutdown (and aiosqlite then warns "loop is
    # closed").
    monkeypatch.setenv("SANGAM_MOTION_ENGINE_PYTHON", sys.executable)

    async def _run():
        from backend.models import MediaJob

        # No signed-in owner -> honest error, no job.
        assert "signed-in" in (await render_motion_scene_handler(
            FOURIER["scene_code"]))["error"]
        # Bad scene -> rejected before any job is created.
        tool_owner_id.set(owner_id)
        try:
            bad = await render_motion_scene_handler("import os\n" + FOURIER["scene_code"])
            assert "rejected" in bad["error"]
            good = await render_motion_scene_handler(
                FOURIER["scene_code"], title="Fourier",
                steps=FOURIER["steps"], quality="low")
            assert good["status"] == "rendering"
            assert good["job_id"].startswith("mj-")
            job_id = good["job_id"]
        finally:
            tool_owner_id.set(None)
        # Poll the tool-created job to its terminal state: it must
        # actually execute (and fail honestly without manim), not sit
        # in "running" forever.
        deadline = time.time() + 30
        while time.time() < deadline:
            async with AsyncSessionLocal() as session:
                job = await session.get(MediaJob, job_id)
                assert job is not None and job.kind == "motion"
                if job.status in ("failed", "succeeded", "cancelled"):
                    assert job.status == "failed"
                    assert "that media job could not finish" in (job.error or "").lower()
                    return
            await asyncio.sleep(0.5)
        raise AssertionError("tool-created motion job never finished")

    asyncio.run(_run())
