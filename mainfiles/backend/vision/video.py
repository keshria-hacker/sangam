"""backend/vision/video.py — deterministic local video probe + frame
inventory (D-VIS-6, D-VIS-7).

ffprobe / ffmpeg only (both verified present in this environment,
8.1.2); stdlib subprocess, no provider, no network. A missing binary
raises ``VideoToolError`` with a plain message — never fabricated
frames or invented timestamps.

- ``probe_video(path)`` — ffprobe JSON: duration, dimensions, fps,
  codec, stream list, whether an audio stream exists.
- ``extract_frames(path, interval_s, max_frames, out_dir)`` — ffmpeg
  seeks to each timestamp (``-ss``) → timestamped PNG frames + the
  same structural facts ``analysis.analyze_image`` reports for still
  images. (The ``fps`` filter was verified to drop the t=0 frame for
  clips shorter than the interval, so it is not used.)
- ``extract_audio_wav(path, out_path)`` — ffmpeg → 16 kHz mono WAV
  for the staged STT path (``voice.transcribe``).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from ..python_child import no_window_kwargs


class VideoToolError(RuntimeError):
    """ffmpeg/ffprobe missing or a video operation failed."""


def _tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise VideoToolError(
            f"{name} is not installed, so local video analysis is "
            "unavailable on this machine.")
    return path


def probe_video(path: str | Path) -> dict:
    """Probe a video file with ffprobe. Raises VideoToolError when the
    binary is missing or the file is not a readable video."""
    ffprobe = _tool("ffprobe")
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-show_format", "-show_streams",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60, check=False, **no_window_kwargs())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VideoToolError(f"ffprobe failed to probe {path}: {exc}") from exc
    if proc.returncode != 0:
        raise VideoToolError(
            f"ffprobe could not read this video: "
            f"{(proc.stderr or '').strip()[:300] or 'unknown error'}")
    try:
        data = json.loads(proc.stdout)
    except ValueError as exc:
        raise VideoToolError(f"ffprobe returned unparseable output: {exc}") from exc
    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video_stream is None:
        raise VideoToolError("No video stream found in this file.")
    duration = None
    try:
        duration = float(fmt.get("duration") or video_stream.get("duration") or 0) or None
    except (TypeError, ValueError):
        duration = None
    fps = None
    rate = video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate")
    if isinstance(rate, str) and "/" in rate:
        try:
            num, den = rate.split("/", 1)
            fps = float(num) / float(den) if float(den) else None
        except (TypeError, ValueError, ZeroDivisionError):
            fps = None
    return {
        "duration_s": duration,
        "width": video_stream.get("width"),
        "height": video_stream.get("height"),
        "fps": round(fps, 3) if fps else None,
        "codec": video_stream.get("codec_name"),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "format_name": fmt.get("format_name"),
        "streams": [
            {"codec_type": s.get("codec_type"), "codec_name": s.get("codec_name")}
            for s in streams
        ],
    }


def extract_frames(path: str | Path, *, interval_s: float = 5.0,
                   max_frames: int = 12, out_dir: str | Path) -> list[dict]:
    """Extract one PNG frame every ``interval_s`` seconds (at most
    ``max_frames``), each with its timestamp and structural analysis.

    Frames are taken by seeking to each timestamp in turn (``ffmpeg
    -ss <t>``): the ``fps`` filter was verified to drop the t=0 frame
    for clips shorter than the interval, so it is not used. Returns
    ``[{index, timestamp_s, file, analysis}]`` in timestamp order.
    The frame PNGs are written under ``out_dir`` (created if needed);
    the caller owns cleanup.
    """
    from .analysis import analyze_image

    ffmpeg = _tool("ffmpeg")
    if interval_s <= 0:
        raise VideoToolError("interval_s must be > 0.")
    if max_frames < 1:
        raise VideoToolError("max_frames must be >= 1.")
    probe = probe_video(path)
    duration = probe.get("duration_s")
    timestamps: list[float] = []
    if duration is None:
        timestamps = [0.0]
    else:
        t = 0.0
        while t < duration and len(timestamps) < max_frames:
            timestamps.append(round(t, 3))
            t += interval_s
        if not timestamps:
            timestamps = [0.0]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    frames: list[dict] = []
    for index, ts in enumerate(timestamps):
        target = out / f"frame-{index:04d}.png"
        try:
            proc = subprocess.run(
                [ffmpeg, "-v", "error", "-ss", str(ts), "-i", str(path),
                 "-frames:v", "1", "-y", str(target)],
                capture_output=True, text=True, timeout=120, check=False, **no_window_kwargs())
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise VideoToolError(f"ffmpeg failed to extract frames: {exc}") from exc
        if proc.returncode != 0 or not target.exists():
            # A single timestamp past the end of a short clip yields no
            # frame; skip it rather than failing the whole inventory.
            continue
        frames.append({
            "index": len(frames),
            "timestamp_s": ts,
            "file": str(target),
            "analysis": analyze_image(target.read_bytes()),
        })
    if not frames:
        raise VideoToolError("ffmpeg extracted no frames from this video.")
    return frames


def extract_audio_wav(path: str | Path, out_path: str | Path) -> Path:
    """Extract the audio track as 16 kHz mono WAV (for staged STT).

    Raises VideoToolError when the file has no audio stream or ffmpeg
    fails; the caller checks ``probe_video``'s ``has_audio`` first and
    reports a missing audio track before calling this.
    """
    ffmpeg = _tool("ffmpeg")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(path),
             "-vn", "-ac", "1", "-ar", "16000", "-y", str(out)],
            capture_output=True, text=True, timeout=300, check=False, **no_window_kwargs())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VideoToolError(f"ffmpeg failed to extract audio: {exc}") from exc
    if proc.returncode != 0 or not out.exists() or out.stat().st_size == 0:
        raise VideoToolError(
            "ffmpeg could not extract an audio track from this video: "
            f"{(proc.stderr or '').strip()[:300] or 'no audio data produced'}")
    return out
