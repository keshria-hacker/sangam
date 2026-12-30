"""
motion_explainer.py — Motion explainer studio (P3-41, #74 manimgx, ADAPT).

The agent writes a Manim-style Python scene from a research result or a
concept, Sangam renders it to MP4, and the storyboard frames come back
for review — the ``manimgx inspect`` loop (render -> storyboard ->
revise -> re-render), adapted to the engine that actually runs here.

ENGINE HONESTY (D-P341-2, verified before building):
- ``manimgx`` is NOT installable here: PyPI 0.1.0/0.1.1 require
  Python >= 3.13; this machine has only Python 3.12.3. No GPU path
  exists either. ``ManimgxEngine`` therefore always raises
  ``EngineUnavailable`` with the exact reason.
- Plain Manim Community Edition 0.22.1 DOES render here (proven:
  720p30 h264 MP4 from a ``Text`` scene). ``ManimCEEngine`` shells out
  to ``manim render`` in a separate, configurable interpreter
  (``SANGAM_MOTION_ENGINE_PYTHON``, default ``sys.executable``) — the
  engine is never imported into the server process and never vendored
  (manimgx native wheels are GPL-3.0 as a whole via x264).
- ``Tex``/``MathTex`` fail here (no ``latex`` binary), so the starter
  templates use ``Text`` + shapes only.
- ``FakeEngine`` builds a REAL ffmpeg ``testsrc`` MP4 through the real
  pipeline, but it is a labelled test double: constructible only
  in-process, never selectable via the API. There is no silent
  substitution — an unavailable engine fails the job, never fakes a video.

SAFETY (D-P341-5): scene code is AST-gated before any execution
(allow-listed imports only, no ``os``/``sys``/``subprocess``/``open``/
``eval``/dunders), then run as ``manim render`` in a fresh temp dir
with a scrubbed env and a quality-based timeout. Limits, stated: this
is a same-uid subprocess, not a container/seccomp jail — stronger than
``execute_code`` (AST gate + env scrub + temp cwd) but a determined
escape via a manim dependency bug is not ruled out. Scene code runs
only from a signed-in account's own job.
"""
from __future__ import annotations

import ast
import math
import asyncio
import copy
import time
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from .media_store import save_media_file_from_path
from .python_child import code_argv, module_argv, no_window_kwargs
from .vision.video import probe_video

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class SceneValidationError(ValueError):
    """Scene code failed the AST gate (syntax, blocked import/name)."""


class EngineUnavailable(RuntimeError):
    """The selected engine cannot run in this environment."""


# ---------------------------------------------------------------------------
# Validation (D-P341-5)
# ---------------------------------------------------------------------------

MAX_SCENE_CHARS = 20_000
MAX_STEPS = 12
MAX_STEP_TITLE = 120

#: Imports a scene may use, by top-level module. ``manim`` is the scene
#: API; ``math``/``random``/``numpy`` are the arithmetic helpers scenes
#: need. Everything else (``os``, ``sys``, ``subprocess``, ``socket``,
#: ``pathlib``, ``shutil``, ``requests``, ...) is rejected.
ALLOWED_IMPORTS = frozenset({"manim", "math", "random", "numpy"})

#: Names that are never allowed anywhere in scene code, even uncalled.
BLOCKED_NAMES = frozenset({
    "open", "eval", "exec", "compile", "__import__", "getattr", "setattr",
    "delattr", "globals", "locals", "vars", "input", "breakpoint",
    "memoryview", "help",
})


def _check_import_node(node: ast.Import | ast.ImportFrom) -> None:
    if isinstance(node, ast.Import):
        names = [a.name for a in node.names]
    else:
        if node.level:
            raise SceneValidationError(
                "Relative imports are not allowed in scene code.")
        names = [node.module or ""]
    for name in names:
        top = name.split(".")[0]
        if top not in ALLOWED_IMPORTS:
            raise SceneValidationError(
                f"Import of '{top}' is not allowed in scene code. "
                "Scenes may import only manim, math, random and numpy.")


def _check_name_node(node: ast.Name) -> None:
    if node.id in BLOCKED_NAMES or node.id.startswith("__"):
        raise SceneValidationError(
            f"Name '{node.id}' is not allowed in scene code.")


def _check_attribute_node(node: ast.Attribute) -> None:
    if node.attr.startswith("_"):
        raise SceneValidationError(
            f"Private/dunder attribute '.{node.attr}' is not "
            "allowed in scene code.")
    if node.attr == "say":
        raise SceneValidationError(
            "self.say() is a manimgx API — the Manim CE engine "
            "here does not have it. Use silent animation only.")


def _check_class_node(node: ast.ClassDef, scene_classes: list[str]) -> None:
    bases = []
    for base in node.bases:
        if isinstance(base, ast.Name):
            bases.append(base.id)
        elif isinstance(base, ast.Attribute):
            bases.append(base.attr)
    if "Scene" in bases:
        scene_classes.append(node.name)


def _check_ast_node(node: ast.AST, scene_classes: list[str]) -> None:
    """One node's worth of the AST gate (keeps validate_scene_code small)."""
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        _check_import_node(node)
    elif isinstance(node, ast.Name):
        _check_name_node(node)
    elif isinstance(node, ast.Attribute):
        _check_attribute_node(node)
    elif isinstance(node, ast.ClassDef):
        _check_class_node(node, scene_classes)


def validate_scene_code(code: str) -> str:
    """AST-gate scene code; return the single ``Scene`` subclass name.

    Raises ``SceneValidationError`` with a plain message on any failure:
    empty/oversize code, syntax error, blocked import or name, dunder
    attribute access, ``self.say()`` (a manimgx API the Manim CE engine
    does not have), or a missing/ambiguous ``Scene`` subclass.
    """
    if not isinstance(code, str) or not code.strip():
        raise SceneValidationError("Scene code is empty.")
    if len(code) > MAX_SCENE_CHARS:
        raise SceneValidationError(
            f"Scene code is {len(code)} characters (max {MAX_SCENE_CHARS}).")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise SceneValidationError(
            f"Scene code has a syntax error on line {exc.lineno}: "
            f"{exc.msg}") from exc
    scene_classes: list[str] = []
    for node in ast.walk(tree):
        _check_ast_node(node, scene_classes)
    if not scene_classes:
        raise SceneValidationError(
            "Scene code must define exactly one class inheriting from "
            "manim Scene (e.g. `class MyScene(Scene): ...`).")
    if len(scene_classes) > 1:
        raise SceneValidationError(
            "Scene code defines more than one Scene subclass "
            f"({', '.join(scene_classes)}); define exactly one.")
    return scene_classes[0]


def validate_steps(steps) -> list[dict]:
    """Normalise declared storyboard steps.

    ``steps`` is ``[{title, t}]`` (D-P341-6); ``None``/``[]`` means one
    opening frame at t=0. Raises ``SceneValidationError`` on bad shapes
    (too many steps, empty/oversize title, negative or non-numeric time).
    """
    if steps is None or steps == []:
        return [{"title": "Opening frame", "t": 0.0}]
    if not isinstance(steps, list):
        raise SceneValidationError("Steps must be a list of {title, t}.")
    if len(steps) > MAX_STEPS:
        raise SceneValidationError(
            f"At most {MAX_STEPS} storyboard steps (got {len(steps)}).")
    out: list[dict] = []
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            raise SceneValidationError(f"Step {i + 1} must be an object.")
        title = step.get("title")
        if not isinstance(title, str) or not title.strip():
            raise SceneValidationError(f"Step {i + 1} needs a title.")
        if len(title.strip()) > MAX_STEP_TITLE:
            raise SceneValidationError(
                f"Step {i + 1} title is over {MAX_STEP_TITLE} characters.")
        raw_t = step.get("t", 0)
        try:
            # RAE-I: NaN slipped past the range check below (every
            # comparison is false) and True read as 1 s; neither is
            # a time the user typed.
            if isinstance(raw_t, bool):
                raise ValueError("boolean time")
            t = float(raw_t)
            if not math.isfinite(t):
                raise ValueError("non-finite time")
        except (TypeError, ValueError):
            raise SceneValidationError(
                f"Step {i + 1} ('{title.strip()}') needs a numeric time.") from None
        if t < 0 or t > 3600:
            raise SceneValidationError(
                f"Step {i + 1} ('{title.strip()}') time must be 0–3600 s.")
        out.append({"title": title.strip(), "t": t})
    return out


# ---------------------------------------------------------------------------
# Engine detection (D-P341-2)
# ---------------------------------------------------------------------------

#: quality -> (manim flag, render timeout seconds)
QUALITIES = {
    "low": ("-ql", 120),
    "medium": ("-qm", 300),
    "high": ("-qh", 600),
}

ENGINE_CHOICES = ("auto", "manim-ce", "manimgx")


def engine_python() -> str:
    """The interpreter the render worker runs in.

    ``SANGAM_MOTION_ENGINE_PYTHON`` points at an interpreter with
    ``manim`` installed (a dedicated venv in production); the default
    is the server's own interpreter, which usually has no manim — and
    then the engine honestly reports unavailable.
    """
    return os.environ.get("SANGAM_MOTION_ENGINE_PYTHON") or sys.executable


def _run_probe(argv: list[str], timeout: int = 30) -> tuple[bool, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True,
                              timeout=timeout, check=False, **no_window_kwargs())
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"could not run {' '.join(argv[:2])}: {exc}"
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip().splitlines()
        return False, (err[-1][:200] if err else f"exit {proc.returncode}")
    return True, (proc.stdout or "").strip().splitlines()[0][:200] if (proc.stdout or "").strip() else "ok"


# FIX12-PERF: detection spawns up to three interpreter probes
# (30 s timeout each). The studio GET and every render selection
# re-ran them; a 60 s cache keyed by interpreter keeps the answer
# honest (installing manim shows within a minute) without paying
# subprocess spawns per poll/render. Callers get a copy.
_DETECT_CACHE: dict[str, tuple[float, dict]] = {}
_DETECT_TTL_S = 60.0
_DETECT_CACHE_MAX = 32  # FIX16-SPEED: keyed by interpreter path


def _clear_detect_cache() -> None:
    _DETECT_CACHE.clear()


def detect_engines(python_exe: str | None = None) -> dict:
    """Report what can actually render on this machine.

    Never raises: every engine reports ``available`` + a plain ``reason``.
    """
    exe = python_exe or engine_python()
    cached = _DETECT_CACHE.get(exe)
    if cached is not None and time.monotonic() - cached[0] < _DETECT_TTL_S:
        return copy.deepcopy(cached[1])
    result = _detect_engines_uncached(exe)
    now = time.monotonic()
    for stale in [k for k, (at, _v) in _DETECT_CACHE.items()
                  if now - at >= _DETECT_TTL_S]:
        _DETECT_CACHE.pop(stale, None)
    _DETECT_CACHE.pop(exe, None)
    while len(_DETECT_CACHE) >= _DETECT_CACHE_MAX:
        _DETECT_CACHE.pop(next(iter(_DETECT_CACHE)))
    _DETECT_CACHE[exe] = (now, copy.deepcopy(result))
    return result


def _detect_engines_uncached(exe: str) -> dict:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    _ok_py, py_version = _run_probe(code_argv(
        "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')",
        executable=exe))
    try:
        major, minor = (int(p) for p in py_version.split(".")[:2])
    except (ValueError, AttributeError):
        major, minor = 0, 0
    manim_ok, manim_info = _run_probe(
        module_argv("manim", ["--version"], executable=exe))
    if manim_ok:
        manim_reason = f"manim {manim_info} available"
    elif (major, minor) and (major, minor) < (3, 12):
        manim_reason = (f"manim needs Python >= 3.12; engine python is "
                        f"{py_version or 'unknown'}")
    else:
        manim_reason = (f"manim is not installed on the engine python "
                        f"({exe}): {manim_info}")
    if (major, minor) and (major, minor) < (3, 13):
        manimgx_reason = (f"manimgx requires Python >= 3.13; engine "
                          f"python is {py_version or 'unknown'}")
        manimgx_ok = False
    else:
        manimgx_ok, manimgx_info = _run_probe(
            module_argv("manimgx", ["--version"], executable=exe))
        manimgx_reason = (f"manimgx {manimgx_info} available" if manimgx_ok
                          else f"manimgx is not installed: {manimgx_info}")
    return {
        "engine_python": exe,
        "python_version": py_version or None,
        "ffmpeg": {"available": bool(ffmpeg),
                   "reason": "ffmpeg available" if ffmpeg else "ffmpeg binary not found"},
        "ffprobe": {"available": bool(ffprobe),
                    "reason": "ffprobe available" if ffprobe else "ffprobe binary not found"},
        "manim_ce": {"available": manim_ok, "reason": manim_reason},
        "manimgx": {"available": manimgx_ok, "reason": manimgx_reason},
        "default_engine": "manim-ce" if manim_ok else None,
    }


# ---------------------------------------------------------------------------
# Engines (D-P341-4)
# ---------------------------------------------------------------------------


def _scrubbed_env() -> dict:
    """Minimal env for the render worker: no PYTHONPATH, no host secrets.

    The worker needs a PATH (for ffmpeg) and a HOME (manim writes a
    config/cache dir); everything else from the server env is dropped.
    """
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "MANIM_DISABLE_CONFIG_FILE": "1",
    }
    return env


def _tail(text: str, lines: int = 25) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def _png_dimensions(path: Path) -> tuple[int | None, int | None]:
    """Width/height from a PNG IHDR header (pure python, no PIL)."""
    try:
        with path.open("rb") as fh:
            header = fh.read(33)
    except OSError:
        return None, None
    if len(header) < 29 or header[:8] != b"\x89PNG\r\n\x1a\n":
        return None, None
    width, height = struct.unpack(">II", header[16:24])
    return width, height


async def _run_subprocess(argv: list[str], *, cwd: Path, timeout: int) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *argv, cwd=str(cwd), env=_scrubbed_env(),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, **no_window_kwargs())
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise TimeoutError(
            f"Render timed out after {timeout}s") from None
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


class ManimCEEngine:
    """The runnable engine: Manim Community Edition via ``manim render``."""

    name = "manim-ce"

    def __init__(self, python_exe: str | None = None):
        self.python_exe = python_exe or engine_python()

    async def render(self, _scene_code: str, scene_class: str, quality: str,
                     workdir: Path, timeout: int) -> dict:
        flag = QUALITIES[quality][0]
        media_dir = workdir / "media"
        rc, out, err = await _run_subprocess(
            module_argv("manim", ["render", flag, "--format=mp4",
                                  "--media_dir", str(media_dir),
                                  "scene.py", scene_class],
                        executable=self.python_exe),
            cwd=workdir, timeout=timeout)
        log = _tail(out + "\n" + err)
        if rc != 0:
            raise RuntimeError(
                "Manim render failed:\n" + (log or f"exit {rc}"))
        found = await asyncio.to_thread(
            lambda: sorted((media_dir / "videos").rglob(f"{scene_class}.mp4")))
        if not found:
            raise RuntimeError(
                "Manim finished but no MP4 was produced:\n" + log)
        return {"video_path": found[0], "engine": self.name, "log": log}


class ManimgxEngine:
    """The named-but-unavailable engine (D-P341-2).

    manimgx needs Python >= 3.13 and its native wheels are GPL-3.0 as
    a whole — it stays an external dependency and is never vendored.
    This engine exists so the selection + error path are real and the
    unavailability reason is exact, not a silent fallback.
    """

    name = "manimgx"

    def __init__(self, python_exe: str | None = None):
        self.python_exe = python_exe or engine_python()

    async def render(self, _scene_code: str, _scene_class: str, _quality: str,
                     _workdir: Path, _timeout: int) -> dict:
        status = await asyncio.to_thread(detect_engines, self.python_exe)
        raise EngineUnavailable(
            "manimgx engine is unavailable: "
            + status["manimgx"]["reason"]
            + ". Use the manim-ce engine instead.")


class FakeEngine:
    """Labelled test double (D-P341-4): a REAL ffmpeg ``testsrc`` MP4.

    Produces a genuine video file through the real pipeline (probe +
    storyboard) so the seam is verifiable without manim — but it is
    never a scene render, and it is never selectable via the API.
    """

    name = "fake (test double)"

    async def render(self, _scene_code: str, _scene_class: str, _quality: str,
                     workdir: Path, _timeout: int) -> dict:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise EngineUnavailable("Fake engine needs ffmpeg, which is missing.")
        out_path = workdir / "fake.mp4"
        _rc, _out, err = await _run_subprocess(
            [ffmpeg, "-v", "error", "-f", "lavfi",
             "-i", "testsrc=duration=3:size=1280x720:rate=30",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(out_path)],
            cwd=workdir, timeout=60)
        if not out_path.exists():
            raise RuntimeError("Fake engine produced no video: " + _tail(err))
        return {"video_path": out_path, "engine": self.name, "log": "fake testsrc render"}


def select_engine(name: str, *, python_exe: str | None = None,
                  allow_fake: bool = False):
    """Resolve an engine choice (D-P341-4) — never silently substitutes.

    ``auto`` prefers manim-ce and raises ``EngineUnavailable`` (with the
    detection reasons) when nothing can render. ``fake`` is refused
    unless ``allow_fake`` (in-process tests only).
    """
    if name not in ENGINE_CHOICES and name != "fake":
        raise ValueError(
            f"Unknown engine '{name}' (choose auto, manim-ce or manimgx).")
    if name == "fake":
        if not allow_fake:
            raise ValueError(
                "The fake engine is a test double and cannot be selected via the API.")
        return FakeEngine()
    if name == "manimgx":
        return ManimgxEngine(python_exe)
    status = detect_engines(python_exe)
    if not status["manim_ce"]["available"]:
        raise EngineUnavailable(
            "No render engine is available: "
            + status["manim_ce"]["reason"] + "; "
            + status["manimgx"]["reason"] + ".")
    return ManimCEEngine(python_exe)


# ---------------------------------------------------------------------------
# Orchestration: validate -> render -> probe -> storyboard (D-P341-6)
# ---------------------------------------------------------------------------


def _extract_frame_at(video: Path, timestamp_s: float, out_png: Path) -> None:
    """One real PNG frame of ``video`` at ``timestamp_s`` (ffmpeg -ss)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise EngineUnavailable("ffmpeg is required for storyboard frames.")
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-ss", str(timestamp_s), "-i", str(video),
         "-frames:v", "1", "-y", str(out_png)],
        capture_output=True, text=True, timeout=120, check=False, **no_window_kwargs())
    if proc.returncode != 0 or not out_png.exists():
        raise RuntimeError(
            f"ffmpeg could not extract a frame at {timestamp_s}s: "
            f"{(proc.stderr or '').strip()[:200] or 'unknown error'}")


def _build_storyboard(video_path: Path, steps: list[dict],
                      duration: float, frames_dir: Path) -> list[dict]:
    """Extract one PNG per step (sync ffmpeg; run in a thread)."""
    frames_dir.mkdir(exist_ok=True)
    storyboard: list[dict] = []
    for i, step in enumerate(steps):
        t = min(step["t"], max(0.0, duration - 0.05))
        png = frames_dir / f"step-{i + 1:02d}.png"
        try:
            _extract_frame_at(video_path, t, png)
        except RuntimeError:
            # A clamped timestamp at the very tail can fail on some
            # clips; t=0 always exists in a probed video.
            _extract_frame_at(video_path, 0.0, png)
            t = 0.0
        width, height = _png_dimensions(png)
        storyboard.append({
            "step": i + 1, "title": step["title"], "timestamp_s": round(t, 3),
            "file": str(png), "width": width, "height": height,
        })
    return storyboard


async def render_motion_scene(scene_code: str, steps, *, quality: str = "medium",
                              engine: str = "auto",
                              engine_obj=None) -> dict:
    """Render a scene and build its storyboard (the inspect loop).

    Returns ``{video_path, duration_s, width, height, codec, engine,
    quality, log, storyboard: [{step, title, timestamp_s, file, width,
    height}]}`` with REAL files under a temp dir the caller owns (the
    caller copies/persists them before the temp dir is cleaned — see
    :func:`persist_motion_result`). ``engine_obj`` overrides selection
    (tests only); ``engine="fake"`` is refused here — tests pass a
    ``FakeEngine`` instance directly.
    Raises ``SceneValidationError`` / ``EngineUnavailable`` /
    ``RuntimeError`` — a failure is always an error, never a fake video.
    The engine interpreter comes from ``SANGAM_MOTION_ENGINE_PYTHON``
    (see :func:`engine_python`).
    """
    if quality not in QUALITIES:
        raise ValueError(
            f"Unknown quality '{quality}' (choose low, medium or high).")
    if engine == "fake":
        raise ValueError(
            "The fake engine is a test double and cannot be selected via the API.")
    scene_class = validate_scene_code(scene_code)
    steps = validate_steps(steps)
    # FIX12-PERF: engine selection probes interpreters, ffprobe and
    # per-step ffmpeg frame extraction are synchronous subprocess
    # work (up to 12 steps x 120 s). They ran on the event loop,
    # freezing chat/polls for the storyboard's whole duration even
    # though the render itself was async. All of it is in worker
    # threads now; semantics (clamp, t=0 fallback) unchanged.
    chosen = engine_obj or await asyncio.to_thread(select_engine, engine)
    timeout = QUALITIES[quality][1]
    tmp = Path(tempfile.mkdtemp(prefix="sangam-motion-"))
    try:
        await asyncio.to_thread(
            (tmp / "scene.py").write_text, scene_code, encoding="utf-8")
        rendered = await chosen.render(scene_code, scene_class, quality, tmp, timeout)
        video_path: Path = rendered["video_path"]
        probe = await asyncio.to_thread(_probe_rendered, video_path)
        duration = probe.get("duration_s") or 0
        storyboard = await asyncio.to_thread(
            _build_storyboard, video_path, steps, duration, tmp / "frames")
        return {
            "video_path": str(video_path),
            "duration_s": round(duration, 3),
            "width": probe.get("width"), "height": probe.get("height"),
            "codec": probe.get("codec"),
            "engine": rendered["engine"],
            "engine_python": getattr(chosen, "python_exe", None),
            "quality": quality,
            "log": rendered.get("log", ""),
            "storyboard": storyboard,
            "_tmpdir": str(tmp),
        }
    except Exception:
        await asyncio.to_thread(shutil.rmtree, tmp, ignore_errors=True)
        raise


def _probe_rendered(video_path: Path) -> dict:
    """ffprobe a rendered video; a duration-less file is a failed render."""
    probe = probe_video(video_path)
    duration = probe.get("duration_s") or 0
    if not duration or duration <= 0:
        raise RuntimeError("Rendered video has no measurable duration.")
    return probe


def persist_motion_result(rendered: dict, owner_id: str, *,
                          job_id: str | None = None,
                          title: str | None = None) -> dict:
    """Save a rendered result as media attachments; return the API shape.

    The video becomes a ``video`` media attachment and each storyboard
    frame an ``image`` attachment owned by the job owner, so both stay
    retrievable through the normal media routes. The temp dir is
    removed afterwards. ``recipient`` records the engine the scene
    code actually went to (SG-0139 intent, local engine).
    """
    try:
        # FIX39-D: streamed copy — the whole video/frames no
        # longer sit in RAM beside the stored copy.
        video_att = save_media_file_from_path(
            rendered["video_path"],
            f"motion-{job_id or 'scene'}.mp4", "video/mp4",
            owner_id=owner_id)
        frames = []
        for frame in rendered["storyboard"]:
            att = save_media_file_from_path(
                frame["file"],
                f"motion-frame-{frame['step']:02d}.png",
                "image/png", owner_id=owner_id)
            frames.append({
                "step": frame["step"], "title": frame["title"],
                "timestamp_s": frame["timestamp_s"],
                "media_id": att.id, "url": att.url,
                "width": frame["width"], "height": frame["height"],
            })
        return {
            "title": title,
            "video": {"media_id": video_att.id, "url": video_att.url,
                      "mime_type": video_att.mime_type,
                      "duration_s": rendered["duration_s"],
                      "width": rendered["width"], "height": rendered["height"],
                      "codec": rendered["codec"]},
            "storyboard": frames,
            "frame_count": len(frames),
            "engine": rendered["engine"],
            "engine_python": rendered.get("engine_python"),
            "quality": rendered["quality"],
            "log": rendered["log"],
            "recipient": {"provider": "local", "engine": rendered["engine"],
                          "endpoint": rendered.get("engine_python") or "local subprocess"},
        }
    finally:
        shutil.rmtree(rendered.get("_tmpdir", ""), ignore_errors=True)


# ---------------------------------------------------------------------------
# Starter templates (D-P341-7) — Text-only, no Tex (no latex binary here).
# Both are really rendered by the real engine in the test suite.
# ---------------------------------------------------------------------------

FOURIER_TEMPLATE = '''from manim import *
import numpy as np


class FourierSquareWave(Scene):
    def construct(self):
        title = Text("Fourier series builds a square wave").scale(0.6)
        title.to_edge(UP)
        self.play(Write(title))
        axes = Axes(
            x_range=[0, 2 * PI, PI / 2], y_range=[-1.5, 1.5, 1],
            x_length=10, y_length=4)
        axes.to_edge(DOWN, buff=0.4)
        n_terms = ValueTracker(1)

        def wave():
            n = int(n_terms.get_value())
            return axes.plot(
                lambda x: sum((4 / PI) * (1 / k) * np.sin(k * x)
                              for k in range(1, 2 * n, 2)),
                x_range=[0, 2 * PI], color=YELLOW)

        curve = always_redraw(wave)
        self.play(Create(axes), run_time=1)
        self.play(Create(curve), run_time=1)
        self.play(n_terms.animate.set_value(5), run_time=3)
        self.wait(0.5)
'''

PROJECTILE_TEMPLATE = '''from manim import *


class ProjectileMotion(Scene):
    def construct(self):
        title = Text("Projectile motion: a parabola in the air").scale(0.6)
        title.to_edge(UP)
        self.play(Write(title))
        axes = Axes(
            x_range=[0, 10, 2], y_range=[0, 6, 2],
            x_length=10, y_length=4.5)
        axes.to_edge(DOWN, buff=0.4)
        flight = ValueTracker(0)

        def point():
            t = flight.get_value()
            return axes.c2p(9 * t, 4.5 * 4 * t * (1 - t))

        dot = always_redraw(lambda: Dot(point(), color=RED))
        path = TracedPath(dot.get_center, stroke_color=RED)
        self.play(Create(axes), run_time=1)
        self.add(dot, path)
        self.play(flight.animate.set_value(1), run_time=4)
        self.wait(0.5)
'''

SORTING_BARS_TEMPLATE = '''from manim import *


class SortingBars(Scene):
    def construct(self):
        title = Text("Bubble sort: bars swap into order").scale(0.6)
        title.to_edge(UP)
        self.play(Write(title))
        values = [5, 2, 8, 1, 7, 3]
        bars = VGroup()
        for i, value in enumerate(values):
            bar = Rectangle(width=0.7, height=value * 0.45,
                            fill_opacity=0.85, color=BLUE)
            bar.move_to(RIGHT * (i - 2.5) * 1.1 + DOWN * 1.5, aligned_edge=DOWN)
            bars.add(bar)
        self.play(Create(bars), run_time=1)
        order = list(range(len(values)))
        for end in range(len(values) - 1, 0, -1):
            for i in range(end):
                if values[order[i]] > values[order[i + 1]]:
                    order[i], order[i + 1] = order[i + 1], order[i]
                    left = bars[order[i]]
                    right = bars[order[i + 1]]
                    self.play(
                        left.animate.move_to(right.get_center(), aligned_edge=DOWN),
                        right.animate.move_to(left.get_center(), aligned_edge=DOWN),
                        run_time=0.6)
        self.wait(0.5)
'''

TEX_EQUATION_TEMPLATE = '''from manim import *


class TexEquation(Scene):
    def construct(self):
        title = Text("Completing the square").scale(0.6)
        title.to_edge(UP)
        self.play(Write(title))
        step1 = MathTex(r"x^2 + 6x + 5 = 0")
        step2 = MathTex(r"(x + 3)^2 - 4 = 0")
        step3 = MathTex(r"x = -1 \\text{ or } x = -5")
        self.play(Write(step1))
        self.wait(0.5)
        self.play(Transform(step1, step2))
        self.wait(0.5)
        self.play(Transform(step1, step3))
        self.wait(0.5)
'''

MOTION_TEMPLATES = [
    {
        "id": "fourier",
        "title": "Fourier series builds a square wave",
        "concept": "Show how adding odd sine harmonics builds a square wave.",
        "scene_code": FOURIER_TEMPLATE,
        "scene_class": "FourierSquareWave",
        "steps": [
            {"title": "Title: what we are building", "t": 0.5},
            {"title": "Axes appear", "t": 1.5},
            {"title": "First harmonic (one sine)", "t": 2.5},
            {"title": "Five harmonics: nearly square", "t": 5.0},
        ],
    },
    {
        "id": "projectile",
        "title": "Projectile motion",
        "concept": "Show a ball tracing a parabola through the air.",
        "scene_code": PROJECTILE_TEMPLATE,
        "scene_class": "ProjectileMotion",
        "steps": [
            {"title": "Title: what we are showing", "t": 0.5},
            {"title": "Axes appear", "t": 1.5},
            {"title": "Launch: the ball leaves the ground", "t": 2.5},
            {"title": "Apex: highest point", "t": 4.0},
            {"title": "Landing: the parabola closes", "t": 5.5},
        ],
    },
    {
        "id": "sorting-bars",
        "title": "Bubble sort with bars",
        "concept": "Show adjacent bars swapping until the heights are in order.",
        "scene_code": SORTING_BARS_TEMPLATE,
        "scene_class": "SortingBars",
        "steps": [
            {"title": "Bars appear unsorted", "t": 0.5},
            {"title": "Adjacent swaps bubble the largest right", "t": 2.0},
            {"title": "Bars stand in order", "t": 5.0},
        ],
    },
    {
        "id": "tex-equation",
        "title": "Completing the square (Tex)",
        "concept": "Typeset equation steps transforming into the solution. "
                   "Needs a LaTeX installation on the rendering machine; "
                   "without one the render fails honestly.",
        "scene_code": TEX_EQUATION_TEMPLATE,
        "scene_class": "TexEquation",
        "requires": "latex",
        "steps": [
            {"title": "The quadratic", "t": 0.5},
            {"title": "Complete the square", "t": 2.0},
            {"title": "The two roots", "t": 4.0},
        ],
    },
]
