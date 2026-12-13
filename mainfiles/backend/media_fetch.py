"""backend/media_fetch.py — Phase 16 P16-REF2: save a video/audio
from a link the user pastes, using a downloader already installed
on this computer.

Decision on merits (recorded in docs/planning/phase16/P16-REF2.md):
the downloader is an EXTERNAL binary, never vendored, never bundled,
never linked. Its core is public-domain (Unlicense) but the ready-made
executables its project publishes contain GPLv3+ code, and extractors
for a thousand sites change weekly — vendoring would freeze a stale,
licence-mixed copy inside Sangam. Invoking a program the user installed
themselves (the ffmpeg precedent, P16-CAPABILITY) keeps Sangam clean
and current, and degrades honestly when it is absent.

Safety bounds, all enforced here:
- only http/https links whose host resolves to public addresses
  (the ingest_url resolver; private/local/reserved refused). The
  external program re-resolves and follows its own redirects, so
  address pinning is impossible — that residual is stated, not hidden;
- one item only (--no-playlist), size cap, time cap, no browser
  cookies, no credentials, no caller-supplied flags ever;
- only media Sangam already accepts (mp4/m4a/mp3/webm/ogg/wav);
  anything else is refused and deleted, never saved.
Only save media you have the right to save; the note says so in UI.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

_BINARY = "yt-dlp"
_MAX_BYTES = 500 * 1024 * 1024
_TIMEOUT_S = 900
_MODES = ("video", "audio")
_HEIGHTS = (360, 480, 720, 1080)
_EXT_MIME = {"mp4": "video/mp4", "webm": "video/webm", "m4a": "audio/mp4",
             "mp3": "audio/mpeg", "ogg": "audio/ogg", "wav": "audio/wav"}


class FetchError(ValueError):
    """Plain-language failure: tool missing, bad link, fetch failed."""


def capabilities() -> dict:
    path = shutil.which(_BINARY)
    return {
        "available": bool(path),
        "bundled": False,
        "runs_on": "this computer",
        "needs_ai_or_key": False,
        "modes": list(_MODES),
        "max_heights": list(_HEIGHTS),
        "note": (
            "Saving from a link runs on this computer with the "
            "downloader you installed. Only save media you have the "
            "right to save."
            if path else
            "The link downloader is not installed on this computer, so "
            "saving from a link is unavailable here. Install yt-dlp "
            "to enable it; Sangam does not bundle it and nothing was "
            "sent anywhere."),
    }


def _resolve_public(url: str) -> str:
    from .ingest_url import IngestUrlError, resolve_url  # noqa: PLC0415 — lazy: ingest pulls httpx stack

    try:
        resolve_url(url)
    except IngestUrlError as exc:
        raise FetchError(str(exc)) from exc
    return url.strip()


def validate_fetch_url(url: str) -> str:
    url = (url or "").strip()
    if not url or len(url) > 2000 or any(c.isspace() for c in url):
        raise FetchError("Paste one complete link, with no spaces.")
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise FetchError("The link must start with http:// or https://")
    return _resolve_public(url)


def validate_fetch(mode: str | None, max_height: int | None) -> tuple[str, int]:
    mode = (mode or "video").strip().lower()
    if mode not in _MODES:
        raise FetchError("mode must be 'video' or 'audio'")
    height = int(max_height or 720)
    if height not in _HEIGHTS:
        raise FetchError(
            "max_height must be one of " + ", ".join(map(str, _HEIGHTS)))
    return mode, height


def fetch_url(url: str, out_dir: Path, *, mode: str = "video",
              max_height: int = 720) -> dict:
    """Fetch one item into out_dir. Returns {path, filename, mime_type}."""
    mode, height = validate_fetch(mode, max_height)
    binary = shutil.which(_BINARY)
    if not binary:
        raise FetchError(capabilities()["note"])
    url = validate_fetch_url(url)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    template = str(out_dir / "fetched.%(ext)s")
    if mode == "audio":
        fmt = "bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio"
    else:
        fmt = (f"best[height<={height}][ext=mp4]/best[height<={height}]"
               f"/best[ext=mp4]/best")
    cmd = [binary, "--no-playlist", "--no-warnings", "--no-progress",
           "--max-filesize", str(_MAX_BYTES), "-f", fmt,
           "-o", template, "--", url]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        raise FetchError(
            "Saving from that link took too long and was stopped.") from None
    except OSError as exc:
        raise FetchError(f"Could not run the downloader: {exc}") from exc
    files = [p for p in sorted(out_dir.glob("fetched.*")) if p.is_file()]
    if proc.returncode != 0 or not files:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = tail[-1][:300] if tail else "no file was produced"
        raise FetchError(f"Could not save from that link: {detail}")
    path = max(files, key=lambda p: p.stat().st_size)
    ext = path.suffix.lstrip(".").lower()
    if ext not in _EXT_MIME or path.stat().st_size == 0 \
            or path.stat().st_size > _MAX_BYTES:
        path.unlink(missing_ok=True)
        raise FetchError(
            f"That link produced a .{ext or '?'} file, which Sangam "
            "does not keep. Try the audio-only choice instead.")
    return {"path": str(path), "filename": f"saved-from-link.{ext}",
            "mime_type": _EXT_MIME[ext], "mode": mode,
            "bytes": path.stat().st_size}
