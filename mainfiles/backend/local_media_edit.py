"""backend/local_media_edit.py — Phase 16 (P16-CAPABILITY): everyday
video/audio editing that runs entirely on this computer.

No AI, no provider, no key, no network: the system ``ffmpeg`` /
``ffprobe`` binaries do the work (the same local tooling the video
frame inventory already relies on). This closes the recorded gap
where trimming/joining video and cleaning up a voice recording were
provider/device-bound — a no-money user on a weak laptop gets the
daily-driver operations a single-purpose editor offers:

- video: trim (accurate re-encode or fast keyframe copy), join
  several clips (mixed sizes/sound are normalised honestly), make a
  GIF, take the sound out as MP3/WAV, remove sound, change speed,
  shrink for sharing, save a poster picture;
- audio: trim, join with an optional gap, clean up a voice
  recording (rumble cut + steady hiss reduction + even loudness —
  plain signal processing, NOT AI enhancement, and labelled so),
  even out loudness, cut silence at the ends, change speed,
  volume + fades.

Honest degradation: when ffmpeg/ffprobe is missing every entry
point raises :class:`LocalEditError` with a plain message and
``capabilities()`` reports ``available: False`` — nothing is faked.
Options are whitelisted and bounded; no caller-supplied filter
strings ever reach ffmpeg (subprocess argument lists only).
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from .python_child import no_window_kwargs

#: id -> (plain label, input kind, min inputs, max inputs, plain note)
OPERATIONS: dict[str, dict] = {
    "video_trim": {"label": "Trim a video", "kind": "video", "min": 1, "max": 1,
                   "note": "Keep only the part between start and end."},
    "video_join": {"label": "Join videos together", "kind": "video", "min": 2, "max": 10,
                   "note": "Clips play one after another; different sizes are fitted to the largest."},
    "video_to_gif": {"label": "Make a GIF from a video", "kind": "video", "min": 1, "max": 1,
                     "note": "Short and small works best; sound is not kept in a GIF."},
    "video_extract_audio": {"label": "Take the sound out of a video", "kind": "video", "min": 1, "max": 1,
                            "note": "Save just the sound as MP3 or WAV."},
    "video_mute": {"label": "Remove a video's sound", "kind": "video", "min": 1, "max": 1,
                   "note": "The picture is copied unchanged, so this is fast."},
    "video_speed": {"label": "Speed up or slow down a video", "kind": "video", "min": 1, "max": 1,
                    "note": "Sound pitch stays natural."},
    "video_shrink": {"label": "Shrink a video for sharing", "kind": "video", "min": 1, "max": 1,
                     "note": "Smaller picture, much smaller file."},
    "video_poster": {"label": "Save a picture from a video", "kind": "video", "min": 1, "max": 1,
                     "note": "One still picture at the moment you choose."},
    "audio_trim": {"label": "Trim audio", "kind": "audio", "min": 1, "max": 1,
                   "note": "Keep only the part between start and end."},
    "audio_join": {"label": "Join audio together", "kind": "audio", "min": 2, "max": 20,
                   "note": "Recordings play one after another, with an optional quiet gap."},
    "audio_clean": {"label": "Clean up a voice recording", "kind": "audio", "min": 1, "max": 1,
                    "note": "Cuts rumble and steady hiss and evens the volume. "
                            "Plain sound processing on this computer — not AI, "
                            "so it cannot remove voices or sudden noises."},
    "audio_even_volume": {"label": "Even out the volume", "kind": "audio", "min": 1, "max": 1,
                          "note": "Quiet and loud parts are brought closer together."},
    "audio_cut_silence": {"label": "Cut silence from the ends", "kind": "audio", "min": 1, "max": 1,
                          "note": "Removes quiet at the start and end; pauses inside stay."},
    "audio_speed": {"label": "Speed up or slow down audio", "kind": "audio", "min": 1, "max": 1,
                    "note": "Pitch stays natural — good for lectures and voice notes."},
    "audio_volume_fade": {"label": "Volume and fades", "kind": "audio", "min": 1, "max": 1,
                          "note": "Make it louder or quieter, with gentle fade in/out."},
}

_MAX_SECONDS = 4 * 3600.0


class LocalEditError(ValueError):
    """Plain-language failure: tool missing, bad options, ffmpeg failed."""


def _tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise LocalEditError(
            f"{name} is not installed on this computer, so local video/audio "
            "editing is unavailable here. Install ffmpeg, or use the other "
            "media tools — nothing was sent anywhere.")
    return path


def capabilities() -> dict:
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    version = None
    if ffmpeg:
        try:
            proc = subprocess.run([ffmpeg, "-version"], capture_output=True,
                                  text=True, timeout=10, check=False, **no_window_kwargs())
            version = (proc.stdout or "").splitlines()[0].strip() if proc.stdout else None
        except (OSError, subprocess.TimeoutExpired):
            version = None
    available = bool(ffmpeg and ffprobe)
    return {
        "available": available,
        "ffmpeg_version": version,
        "runs_on": "this computer",
        "needs_ai_or_key": False,
        "operations": [{"id": op, **meta} for op, meta in OPERATIONS.items()],
        "note": ("Editing runs on this computer with ffmpeg — no AI, no key, "
                 "no cost, and your files do not leave this machine."
                 if available else
                 "ffmpeg is not installed on this computer, so local "
                 "video/audio editing is unavailable here. Install ffmpeg "
                 "to enable it; nothing was sent anywhere."),
    }


# ------------------------------------------------------------ validation

def _num(opts: dict, key: str, default, lo: float, hi: float) -> float:
    value = opts.get(key, default)
    if value is None:
        value = default
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)):
        raise LocalEditError("That edit setting must be a number. Check it, then try again. Nothing was changed.")
    value = float(value)
    if not lo <= value <= hi:
        raise LocalEditError(f"That edit setting must be between {lo:g} and {hi:g}. Check it, then try again. Nothing was changed.")
    return value


def _choice(opts: dict, key: str, default: str, allowed: tuple[str, ...]) -> str:
    value = opts.get(key, default)
    if value not in allowed:
        raise LocalEditError("That edit choice is not known here. Choose one of the choices offered, then try again. Nothing was changed.")
    return value


_ALLOWED_KEYS = {
    "start_s", "end_s", "fast", "fps", "width", "format", "speed",
    "max_height", "at_s", "gap_s", "volume_db", "fade_in_s", "fade_out_s",
}


def validate_operation(  # noqa: PLR0912 — one branch per operation's options
        operation: str, options: dict | None, input_count: int) -> dict:
    """Whitelist + bound the options; returns the normalised dict.
    Raises LocalEditError with a plain message (routes map it to 422)."""
    meta = OPERATIONS.get(operation)
    if meta is None:
        raise LocalEditError(
            "That edit is not known here. Choose one of the "
            "edits offered — trim, join, clean up, change the "
            "speed or volume, or save a picture — then try "
            "again. Nothing was changed.")
    if not meta["min"] <= input_count <= meta["max"]:
        want = (f"exactly {meta['min']}" if meta["min"] == meta["max"]
                else f"between {meta['min']} and {meta['max']}")
        raise LocalEditError(f"{meta['label']} needs {want} file(s). Choose the right number of files, then try again. Nothing was changed.")
    opts = dict(options or {})
    unknown = sorted(set(opts) - _ALLOWED_KEYS)
    if unknown:
        raise LocalEditError("One of those edit settings is not known here. Check the settings, then try again. Nothing was changed.")
    out: dict = {}
    if operation in ("video_trim", "audio_trim", "video_to_gif"):
        out["start_s"] = _num(opts, "start_s", 0.0, 0.0, _MAX_SECONDS)
        end = opts.get("end_s")
        out["end_s"] = None if end is None else _num(opts, "end_s", 0.0, 0.0, _MAX_SECONDS)
        if out["end_s"] is not None and out["end_s"] <= out["start_s"]:
            raise LocalEditError("End must be after start.")
        if operation == "video_to_gif" and out["end_s"] is not None \
                and out["end_s"] - out["start_s"] > 60:
            raise LocalEditError("A GIF can be at most 60 seconds; trim it shorter.")
    if operation == "video_trim":
        fast = opts.get("fast", False)
        if not isinstance(fast, bool):
            raise LocalEditError("Choose whether to use the fast way or not, then try again. Nothing was changed.")
        out["fast"] = fast
    if operation == "video_to_gif":
        out["fps"] = _num(opts, "fps", 12.0, 1.0, 24.0)
        out["width"] = int(_num(opts, "width", 480.0, 64.0, 960.0))
    if operation in ("video_extract_audio", "audio_trim", "audio_join",
                     "audio_clean", "audio_even_volume", "audio_cut_silence",
                     "audio_speed", "audio_volume_fade"):
        out["format"] = _choice(opts, "format", "mp3", ("mp3", "wav"))
    if operation in ("video_speed", "audio_speed"):
        out["speed"] = _num(opts, "speed", 1.0, 0.25, 4.0)
        if out["speed"] == 1.0:
            raise LocalEditError("Speed 1 changes nothing; pick another speed.")
    if operation == "video_shrink":
        out["max_height"] = int(_num(opts, "max_height", 480.0, 144.0, 1080.0))
    if operation == "video_poster":
        out["at_s"] = _num(opts, "at_s", 0.0, 0.0, _MAX_SECONDS)
    if operation == "audio_join":
        out["gap_s"] = _num(opts, "gap_s", 0.0, 0.0, 5.0)
    if operation == "audio_volume_fade":
        out["volume_db"] = _num(opts, "volume_db", 0.0, -24.0, 24.0)
        out["fade_in_s"] = _num(opts, "fade_in_s", 0.0, 0.0, 30.0)
        out["fade_out_s"] = _num(opts, "fade_out_s", 0.0, 0.0, 30.0)
        if out["volume_db"] == 0 and not out["fade_in_s"] and not out["fade_out_s"]:
            raise LocalEditError("Nothing to change: set a volume change or a fade.")
    return out


# ---------------------------------------------------------------- probe

def probe_media(path: str | Path) -> dict:
    ffprobe = _tool("ffprobe")
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-show_format", "-show_streams",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60, check=False, **no_window_kwargs())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LocalEditError("This file could not be read as audio or video. Choose the original file, then try again. Nothing was changed.") from exc
    if proc.returncode != 0:
        raise LocalEditError("This file could not be read as audio or video.")
    try:
        data = json.loads(proc.stdout)
    except ValueError as exc:
        raise LocalEditError("This file could not be read as audio or video.") from exc
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and s.get("disposition", {}).get("attached_pic") != 1), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format") or {}
    try:
        duration = float(fmt.get("duration") or 0) or None
    except (TypeError, ValueError):
        duration = None
    return {"duration_s": duration,
            "width": video.get("width") if video else None,
            "height": video.get("height") if video else None,
            "has_video": video is not None, "has_audio": audio is not None}


# ------------------------------------------------------------------ run

def _run(cmd: list[str], what: str) -> None:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=1800, check=False, **no_window_kwargs())
    except subprocess.TimeoutExpired as exc:
        raise LocalEditError(f"{what} took too long and was stopped.") from exc
    except OSError as exc:
        raise LocalEditError(f"{what} could not start: {exc}") from exc
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()
        raise LocalEditError(
            f"{what} failed on this file"
            + (f": {tail[-1][:200]}" if tail else "."))


def _atempo(speed: float) -> str:
    """atempo accepts 0.5–100 per stage; chain for slow speeds."""
    parts, remaining = [], speed
    while remaining < 0.5:
        parts.append("atempo=0.5")
        remaining /= 0.5
    parts.append(f"atempo={remaining:g}")
    return ",".join(parts)


def _audio_codec(fmt: str) -> list[str]:
    return (["-codec:a", "libmp3lame", "-q:a", "3"] if fmt == "mp3"
            else ["-codec:a", "pcm_s16le"])


def _video_codec() -> list[str]:
    # veryfast keeps a weak laptop usable; yuv420p + faststart keep the
    # result playable everywhere (phones included).
    return ["-codec:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-codec:a", "aac", "-movflags", "+faststart"]


def run_operation(  # noqa: PLR0911, PLR0912, PLR0915 — one dispatch, one branch per operation
        operation: str, inputs: list[Path], out_dir: Path,
        options: dict | None = None) -> dict:
    """Run one validated edit. Returns {path, filename, mime_type,
    output: probe facts, note}. Raises LocalEditError plainly."""
    ffmpeg = _tool("ffmpeg")
    _tool("ffprobe")
    opts = validate_operation(operation, options, len(inputs))
    for path in inputs:
        if not Path(path).is_file():
            raise LocalEditError("One of the chosen files is missing on disk.")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = OPERATIONS[operation]
    probes = [probe_media(p) for p in inputs]
    for probe in probes:
        if meta["kind"] == "video" and not probe["has_video"]:
            raise LocalEditError("That file has no video picture in it.")
        if meta["kind"] == "audio" and not probe["has_audio"]:
            raise LocalEditError("That file has no sound in it.")
    src = str(inputs[0])
    note = meta["note"]

    def finish(name: str, mime: str) -> dict:
        out = out_dir / name
        if not out.is_file() or out.stat().st_size == 0:
            raise LocalEditError(f"{meta['label']} produced no file.")
        facts = {}
        if not name.endswith((".gif", ".png")):
            facts = probe_media(out)
        return {"path": out, "filename": name, "mime_type": mime,
                "output": {**facts, "size_bytes": out.stat().st_size},
                "note": note}

    if operation in ("video_trim", "audio_trim"):
        start, end = opts["start_s"], opts["end_s"]
        dur = probes[0]["duration_s"]
        if dur is not None and start >= dur:
            raise LocalEditError(
                f"Start ({start:g}s) is past the end of this file ({dur:.1f}s).")
        span = ["-ss", f"{start:g}"] + (["-to", f"{end:g}"] if end else [])
        if operation == "video_trim":
            out = out_dir / "trimmed.mp4"
            if opts["fast"]:
                _run([ffmpeg, "-v", "error", "-i", src, "-ss", f"{start:g}"]
                     + (["-t", f"{end - start:g}"] if end else [])
                     + ["-codec", "copy", "-avoid_negative_ts", "make_zero",
                        "-y", str(out)], meta["label"])
                note = ("Fast trim: the picture was copied, so the cut may "
                        "start at the nearest keyframe instead of the exact "
                        "second. Turn fast off for an exact cut.")
            else:
                _run([ffmpeg, "-v", "error", *span, "-i", src,
                      *_video_codec(), "-y", str(out)], meta["label"])
            return finish("trimmed.mp4", "video/mp4")
        out = out_dir / f"trimmed.{opts['format']}"
        _run([ffmpeg, "-v", "error", *span, "-i", src, "-vn",
              *_audio_codec(opts["format"]), "-y", str(out)], meta["label"])
        return finish(out.name, "audio/mpeg" if opts["format"] == "mp3" else "audio/wav")

    if operation == "video_join":
        width = max((p["width"] or 0) for p in probes)
        height = max((p["height"] or 0) for p in probes)
        width += width % 2
        height += height % 2
        if not width or not height:
            raise LocalEditError("Could not read the picture size of these videos.")
        any_audio = any(p["has_audio"] for p in probes)
        cmd = [ffmpeg, "-v", "error"]
        for path in inputs:
            cmd += ["-i", str(path)]
        filters, labels = [], []
        for i, probe in enumerate(probes):
            filters.append(
                f"[{i}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,"
                f"format=yuv420p[v{i}]")
            if any_audio:
                if probe["has_audio"]:
                    filters.append(f"[{i}:a]aresample=48000[a{i}]")
                else:
                    dur = probe["duration_s"] or 0
                    filters.append(
                        f"anullsrc=channel_layout=stereo:sample_rate=48000,"
                        f"atrim=0:{dur:g}[a{i}]")
            labels.append(f"[v{i}][a{i}]" if any_audio else f"[v{i}]")
        filters.append("".join(labels)
                       + f"concat=n={len(inputs)}:v=1:a={1 if any_audio else 0}"
                       + ("[v][a]" if any_audio else "[v]"))
        out = out_dir / "joined.mp4"
        cmd += ["-filter_complex", ";".join(filters), "-map", "[v]"]
        if any_audio:
            cmd += ["-map", "[a]"]
        cmd += [*_video_codec(), "-y", str(out)]
        if not any_audio:
            cmd = [c for c in cmd if c not in ("-codec:a", "aac")]
        _run(cmd, meta["label"])
        if not all(p["has_audio"] for p in probes) and any_audio:
            note = ("Joined. Clips without sound got silence so the rest "
                    "keeps its sound; smaller pictures were centred with "
                    "plain borders, never stretched.")
        return finish("joined.mp4", "video/mp4")

    if operation == "audio_join":
        cmd = [ffmpeg, "-v", "error"]
        for path in inputs:
            cmd += ["-i", str(path)]
        filters, labels = [], []
        for i in range(len(inputs)):
            filters.append(f"[{i}:a]aresample=48000[a{i}]")
            labels.append(f"[a{i}]")
            if opts["gap_s"] and i < len(inputs) - 1:
                filters.append(
                    f"anullsrc=channel_layout=stereo:sample_rate=48000,"
                    f"atrim=0:{opts['gap_s']:g}[g{i}]")
                labels.append(f"[g{i}]")
        filters.append("".join(labels)
                       + f"concat=n={len(labels)}:v=0:a=1[a]")
        out = out_dir / f"joined.{opts['format']}"
        cmd += ["-filter_complex", ";".join(filters), "-map", "[a]",
                *_audio_codec(opts["format"]), "-y", str(out)]
        _run(cmd, meta["label"])
        return finish(out.name, "audio/mpeg" if opts["format"] == "mp3" else "audio/wav")

    if operation == "video_to_gif":
        start, end = opts["start_s"], opts["end_s"]
        span = ["-ss", f"{start:g}"] + (["-to", f"{end:g}"] if end else [])
        vf = (f"fps={opts['fps']:g},scale={opts['width']}:-1:flags=lanczos,"
              "split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse")
        out = out_dir / "clip.gif"
        _run([ffmpeg, "-v", "error", *span, "-i", src, "-vf", vf,
              "-loop", "0", "-y", str(out)], meta["label"])
        return finish("clip.gif", "image/gif")

    if operation == "video_extract_audio":
        if not probes[0]["has_audio"]:
            raise LocalEditError("This video has no sound track to take out.")
        out = out_dir / f"sound.{opts['format']}"
        _run([ffmpeg, "-v", "error", "-i", src, "-vn",
              *_audio_codec(opts["format"]), "-y", str(out)], meta["label"])
        return finish(out.name, "audio/mpeg" if opts["format"] == "mp3" else "audio/wav")

    if operation == "video_mute":
        out = out_dir / "no-sound.mp4"
        _run([ffmpeg, "-v", "error", "-i", src, "-codec:v", "copy", "-an",
              "-movflags", "+faststart", "-y", str(out)], meta["label"])
        return finish("no-sound.mp4", "video/mp4")

    if operation in ("video_speed", "audio_speed"):
        speed = opts["speed"]
        if operation == "video_speed":
            out = out_dir / "speed.mp4"
            cmd = [ffmpeg, "-v", "error", "-i", src,
                   "-filter:v", f"setpts={1 / speed:g}*PTS"]
            if probes[0]["has_audio"]:
                cmd += ["-filter:a", _atempo(speed)]
            else:
                cmd += ["-an"]
            cmd += [*_video_codec(), "-y", str(out)]
            if not probes[0]["has_audio"]:
                cmd = [c for c in cmd if c not in ("-codec:a", "aac")]
            _run(cmd, meta["label"])
            return finish("speed.mp4", "video/mp4")
        out = out_dir / f"speed.{opts['format']}"
        _run([ffmpeg, "-v", "error", "-i", src, "-vn",
              "-filter:a", _atempo(speed),
              *_audio_codec(opts["format"]), "-y", str(out)], meta["label"])
        return finish(out.name, "audio/mpeg" if opts["format"] == "mp3" else "audio/wav")

    if operation == "video_shrink":
        out = out_dir / "smaller.mp4"
        cmd = [ffmpeg, "-v", "error", "-i", src, "-vf",
               f"scale=-2:'min({opts['max_height']},ih)'",
               "-codec:v", "libx264", "-preset", "veryfast", "-crf", "28",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        cmd += (["-codec:a", "aac", "-b:a", "96k"] if probes[0]["has_audio"]
                else ["-an"])
        cmd += ["-y", str(out)]
        _run(cmd, meta["label"])
        return finish("smaller.mp4", "video/mp4")

    if operation == "video_poster":
        dur = probes[0]["duration_s"]
        if dur is not None and opts["at_s"] >= dur:
            raise LocalEditError(
                f"That moment ({opts['at_s']:g}s) is past the end of this "
                f"video ({dur:.1f}s).")
        out = out_dir / "poster.png"
        _run([ffmpeg, "-v", "error", "-ss", f"{opts['at_s']:g}", "-i", src,
              "-frames:v", "1", "-y", str(out)], meta["label"])
        return finish("poster.png", "image/png")

    # Remaining audio clean-up family: one filter chain each.
    chains = {
        # Rumble cut, steady-hiss reduction, then even loudness.
        "audio_clean": "highpass=f=80,afftdn=nf=-25,loudnorm=I=-16:TP=-1.5:LRA=11",
        "audio_even_volume": "loudnorm=I=-16:TP=-1.5:LRA=11",
        "audio_cut_silence": (
            "silenceremove=start_periods=1:start_threshold=-45dB:"
            "start_silence=0.1,areverse,"
            "silenceremove=start_periods=1:start_threshold=-45dB:"
            "start_silence=0.1,areverse"),
    }
    if operation in chains:
        out = out_dir / f"cleaned.{opts['format']}"
        _run([ffmpeg, "-v", "error", "-i", src, "-vn",
              "-filter:a", chains[operation],
              *_audio_codec(opts["format"]), "-y", str(out)], meta["label"])
        return finish(out.name, "audio/mpeg" if opts["format"] == "mp3" else "audio/wav")

    if operation == "audio_volume_fade":
        parts = []
        if opts["volume_db"]:
            parts.append(f"volume={opts['volume_db']:g}dB")
        if opts["fade_in_s"]:
            parts.append(f"afade=t=in:st=0:d={opts['fade_in_s']:g}")
        if opts["fade_out_s"]:
            dur = probes[0]["duration_s"]
            if dur is None:
                raise LocalEditError(
                    "Fade out needs a file whose length can be read.")
            start = max(0.0, dur - opts["fade_out_s"])
            parts.append(f"afade=t=out:st={start:g}:d={opts['fade_out_s']:g}")
        # A limiter keeps a volume boost from clipping harshly.
        parts.append("alimiter=limit=0.95")
        out = out_dir / f"adjusted.{opts['format']}"
        _run([ffmpeg, "-v", "error", "-i", src, "-vn",
              "-filter:a", ",".join(parts),
              *_audio_codec(opts["format"]), "-y", str(out)], meta["label"])
        return finish(out.name, "audio/mpeg" if opts["format"] == "mp3" else "audio/wav")

    raise LocalEditError(f"Unknown edit: {operation}.")  # unreachable
