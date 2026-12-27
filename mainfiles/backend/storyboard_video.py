"""backend/storyboard_video.py — Phase 16 P16-REF2: a plain-language
storyboard becomes a real MP4, rendered on this computer.

Mechanisms adapted idea-level (see THIRD_PARTY_NOTICES.md): a staged
video pipeline with human checkpoints already exists in Sangam
(media_pipeline stages + awaiting_approval); what was missing is the
deterministic final render a person can drive without a provider —
scenes in, one MP4 out, same scenes always give the same film.
No AI, no key, no network: Pillow draws each scene card in Sangam's
paper style (DESIGN.md: calm paper, one accent, no shadows) and the
system ffmpeg joins them. Missing ffmpeg degrades plainly.
"""
from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path
from .python_child import no_window_kwargs

_MAX_SCENES = 30
_MIN_SECONDS, _MAX_SECONDS = 1, 30
_WIDTH, _HEIGHT, _FPS = 1280, 720, 24
_PAPER = (250, 247, 240)
_INK = (43, 38, 32)
_MUTED = (110, 102, 92)
_ACCENT = (176, 96, 42)  # diya-flame accent family, one per film


class StoryboardError(ValueError):
    """Plain-language failure: bad scenes, tool missing, render failed."""


def capabilities() -> dict:
    available = bool(shutil.which("ffmpeg"))
    return {
        "available": available,
        "runs_on": "this computer",
        "needs_ai_or_key": False,
        "max_scenes": _MAX_SCENES,
        "note": (
            "Storyboard films render on this computer — no AI, no "
            "key, no cost, and your words do not leave this machine."
            if available else
            "ffmpeg is not installed on this computer, so storyboard "
            "films are unavailable here. Install ffmpeg to enable "
            "them; nothing was sent anywhere."),
    }


def validate_scenes(scenes) -> list[dict]:
    if not isinstance(scenes, list) or not scenes:
        raise StoryboardError("Add at least one scene.")
    if len(scenes) > _MAX_SCENES:
        raise StoryboardError(f"At most {_MAX_SCENES} scenes in one film.")
    out = []
    for i, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise StoryboardError(f"Scene {i} must be an object.")
        # RX-B: over-long words were silently cut to 120/600
        # and the film simply showed less. Refuse plainly,
        # naming the scene and the limit, like every other
        # bound here.
        title = str(scene.get("title") or "").strip()
        body = str(scene.get("body") or "").strip()
        if len(title) > 120:
            raise StoryboardError(
                f"Scene {i} title is too long — at most 120 "
                f"characters, so nothing is cut from the film. "
                f"Shorten it and try again.")
        if len(body) > 600:
            raise StoryboardError(
                f"Scene {i} words are too long — at most 600 "
                f"characters, so nothing is cut from the film. "
                f"Shorten them and try again.")
        if not title and not body:
            raise StoryboardError(f"Scene {i} needs a title or some words.")
        try:
            seconds = float(scene.get("seconds", 3))
        except (TypeError, ValueError):
            raise StoryboardError(f"Scene {i} seconds must be a number.") from None
        if not _MIN_SECONDS <= seconds <= _MAX_SECONDS:
            raise StoryboardError(
                f"Scene {i} must last {_MIN_SECONDS}–{_MAX_SECONDS} seconds.")
        out.append({"title": title, "body": body, "seconds": seconds})
    return out


def _font(size: int, bold: bool = False):
    from PIL import ImageFont  # noqa: PLC0415 — lazy: Pillow only when rendering

    names = (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold
             else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    for name in names:
        for base in ("/usr/share/fonts", "/usr/local/share/fonts"):
            for hit in Path(base).rglob(name):
                return ImageFont.truetype(str(hit), size)
    return ImageFont.load_default(size=size)


def _scene_text_lines(scene: dict) -> dict:
    """RX-B: every validated word reaches the card. The old
    card showed the first 3 title lines and 6 body lines and
    silently dropped the rest, even inside the limits. Shrink
    the type until all lines fit the card instead."""
    title, body = scene.get("title") or "", scene.get("body") or ""
    # Title and body shrink together, keeping their balance.
    for step in range(14):
        title_size = 56 - 2 * step
        body_size = 34 - step
        title_lines = textwrap.wrap(
            title, width=max(8, int(1088 / (0.58 * title_size)))) if title else []
        body_lines = textwrap.wrap(
            body, width=max(8, int(1088 / (0.52 * body_size)))) if body else []
        height = (len(title_lines) * title_size * 1.22
                  + (24 if title_lines else 0)
                  + len(body_lines) * body_size * 1.35)
        if height <= 440:
            return {"title_lines": title_lines,
                    "body_lines": body_lines,
                    "title_size": title_size, "body_size": body_size}
    # Smallest sizes still hold the capped words (120/600).
    return {"title_lines": textwrap.wrap(title, width=62) if title else [],
            "body_lines": textwrap.wrap(body, width=104) if body else [],
            "title_size": 30, "body_size": 20}


def _scene_card(scene: dict, index: int, total: int, path: Path) -> None:
    from PIL import Image, ImageDraw  # noqa: PLC0415 — lazy: Pillow only when rendering

    img = Image.new("RGB", (_WIDTH, _HEIGHT), _PAPER)
    draw = ImageDraw.Draw(img)
    # One accent hairline + scene count; no shadows, no decoration.
    draw.line([(96, 120), (176, 120)], fill=_ACCENT, width=4)
    draw.text((96, 140), f"{index} / {total}", fill=_MUTED, font=_font(26))
    layout = _scene_text_lines(scene)
    y = 220
    for line in layout["title_lines"]:
        draw.text((96, y), line, fill=_INK,
                  font=_font(layout["title_size"], bold=True))
        y += int(layout["title_size"] * 1.22)
    if layout["title_lines"]:
        y += 24
    for line in layout["body_lines"]:
        draw.text((96, y), line, fill=_MUTED,
                  font=_font(layout["body_size"]))
        y += int(layout["body_size"] * 1.35)
    img.save(path, format="PNG")


def render_storyboard(scenes, out_dir: Path, *, title: str = "") -> dict:
    """Render scenes to one MP4 in out_dir. Deterministic per input."""
    scenes = validate_scenes(scenes)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise StoryboardError(capabilities()["note"])
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    listing = []
    for i, scene in enumerate(scenes, start=1):
        card = out_dir / f"scene-{i:02d}.png"
        _scene_card(scene, i, len(scenes), card)
        listing.append(f"file '{card.name}'\nduration {scene['seconds']}")
    # concat demuxer needs the last file repeated to honour its duration
    listing.append(f"file 'scene-{len(scenes):02d}.png'")
    (out_dir / "scenes.txt").write_text("\n".join(listing), encoding="utf-8")
    out_path = out_dir / "storyboard.mp4"
    cmd = [ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0",
           "-i", str(out_dir / "scenes.txt"), "-r", str(_FPS),
           "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(out_path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=600, check=False, cwd=out_dir, **no_window_kwargs())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StoryboardError(f"Could not render the film: {exc}") from exc
    if proc.returncode != 0 or not out_path.is_file() \
            or out_path.stat().st_size == 0:
        tail = (proc.stderr or "").strip().splitlines()
        raise StoryboardError(
            "Could not render the film: "
            + (tail[-1][:300] if tail else "ffmpeg produced no file"))
    safe = "".join(c if c.isalnum() or c in " -_" else "-"
                   for c in (title or "storyboard")).strip() or "storyboard"
    return {"path": str(out_path), "filename": f"{safe}.mp4",
            "mime_type": "video/mp4", "scene_count": len(scenes),
            "seconds": sum(s["seconds"] for s in scenes)}
