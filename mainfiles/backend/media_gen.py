"""
backend/media_gen.py — video/music generation provider adapters (P8-MEDIA-1).

Sangam bundles no video or music model and never fakes generation.
This module is the honest adapter layer: it speaks a documented
provider shape with the user's own key, polls the provider job, and
returns the real bytes — or a plain unavailable/failure message.

Shapes:
  video — OpenAI-compatible Videos API:
      POST {base}/v1/videos            {model, prompt, seconds, size}
          (multipart with input_reference=<image> for image-to-video)
      GET  {base}/v1/videos/{id}       -> {id, status, progress, error}
      GET  {base}/v1/videos/{id}/content -> MP4 bytes
      status: queued | in_progress | completed | failed
  music — Sangam adapter contract (no default provider is invented;
  point MUSIC_GEN_BASE_URL at a provider/local server speaking it):
      POST {base}/v1/music/generations {model, prompt, lyrics,
                                        duration_seconds}
          -> audio bytes directly, OR {id, status} for a job
      GET  {base}/v1/music/generations/{id}
          -> {id, status, progress, error, download_url?}
      GET  {base}/v1/music/generations/{id}/content -> audio bytes
      status: queued | in_progress | completed | failed
          (pending/running/succeeded are accepted synonyms)

Keys: per-request key (never persisted by callers) or the operator
env key (VIDEO_GEN_API_KEY / MUSIC_GEN_API_KEY). Base URLs must be
https, or http only to loopback/private hosts (SSRF guard — the same
rule as the local speech engine). Downloaded bytes are magic-checked
before they are treated as media; anything else is a failure, never
saved as a placeholder.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

from .voice_engine import is_local_url, normalize_base_url

#: Provider-job poll cadence / ceiling. Tests shrink these.
POLL_INTERVAL_SECONDS = 5.0
POLL_TIMEOUT_SECONDS = 900.0
_MAX_MEDIA_BYTES = 256 * 1024 * 1024

DONE_STATUSES = {"completed", "succeeded", "success", "done"}
FAILED_STATUSES = {"failed", "error", "cancelled", "canceled"}
_DONE, _FAILED = DONE_STATUSES, FAILED_STATUSES


class MediaGenUnavailable(RuntimeError):
    """No provider configured (maps to a plain 422 at job creation)."""


class MediaGenError(RuntimeError):
    """The provider was reached but generation failed."""


@dataclass
class GenConfig:
    kind: str  # "video" | "music"
    base_url: str
    api_key: str | None
    model: str

    @property
    def host(self) -> str:
        return urlparse(self.base_url).hostname or self.base_url

    def recipient(self) -> dict:
        """Recipient record for the job result — host + model, never key."""
        return {"kind": self.kind, "provider_host": self.host,
                "model": self.model or None}


def _validate_base_url(raw: str | None, kind: str) -> str:
    base = normalize_base_url(raw)
    if base is None:
        raise MediaGenUnavailable(
            f"No {kind} provider is configured. Set "
            f"{'VIDEO' if kind == 'video' else 'MUSIC'}_GEN_BASE_URL "
            f"(and its API key), or enter a provider base URL and your "
            f"own key in the Studio panel.")
    if urlparse(base).scheme == "http" and not is_local_url(base):
        raise MediaGenUnavailable(
            f"The {kind} provider base URL must use https "
            "(http is only allowed for a server on this machine or "
            "your private network).")
    return base


def resolve_config(kind: str, *, base_url: str | None = None,
                   api_key: str | None = None,
                   model: str | None = None) -> GenConfig:
    """Resolve adapter config: per-request values win, env fills gaps.

    Raises MediaGenUnavailable with a plain message when no usable
    provider/key exists — callers surface it synchronously instead of
    creating a job that can only fail.
    """
    from .config import settings  # noqa: PLC0415 — lazy: config imports are heavy at module load

    if kind == "video":
        env_base, env_key, env_model = (settings.VIDEO_GEN_BASE_URL,
                                        settings.VIDEO_GEN_API_KEY,
                                        settings.VIDEO_GEN_MODEL)
    elif kind == "music":
        env_base, env_key, env_model = (settings.MUSIC_GEN_BASE_URL,
                                        settings.MUSIC_GEN_API_KEY,
                                        settings.MUSIC_GEN_MODEL)
    else:
        raise MediaGenUnavailable(f"Unknown generation kind: {kind}")
    base = _validate_base_url(base_url or env_base, kind)
    key = (api_key or env_key or "").strip() or None
    if key is None and not is_local_url(base):
        raise MediaGenUnavailable(
            f"No {kind} provider key. Enter your own provider API key "
            f"in the Studio panel (it is used for this job only and "
            f"never stored), or set "
            f"{'VIDEO' if kind == 'video' else 'MUSIC'}_GEN_API_KEY.")
    return GenConfig(kind=kind, base_url=base, api_key=key,
                     model=(model or env_model or "").strip())


def media_gen_status() -> dict:
    """Honest availability for the Studio UI (no key material, ever)."""
    out: dict = {}
    for kind in ("video", "music"):
        try:
            cfg = resolve_config(kind)
            out[kind] = {"configured": True, "provider_host": cfg.host,
                         "model": cfg.model or None,
                         "key_source": "server"}
        except MediaGenUnavailable as exc:
            out[kind] = {"configured": False, "detail": str(exc),
                         "key_source": "enter your own key in the panel"}
    out["not_offered"] = (
        "Voice cloning and face-swap are not offered. Real-time voice "
        "conversation needs a live voice engine and is not available.")
    return out


@dataclass
class ProviderJob:
    provider_id: str
    status: str
    progress: float | None = None
    error: str | None = None
    download_url: str | None = None
    raw: dict = field(default_factory=dict)


def _headers(cfg: GenConfig) -> dict:
    return {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}


def _client(transport=None):
    import httpx  # noqa: PLC0415 — lazy: same pattern as voice/image engines

    return httpx.Client(timeout=120, follow_redirects=False,
                        transport=transport)


def _provider_error(resp, kind: str) -> MediaGenError:
    detail = ""
    try:
        payload = resp.json()
        err = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(err, dict):
            detail = str(err.get("message") or "")
        elif isinstance(err, str):
            detail = err
    except Exception:  # noqa: BLE001 — non-JSON error body
        detail = ""
    if resp.status_code in (401, 403):
        return MediaGenError(
            f"The {kind} provider rejected this API key or its permissions.")
    if resp.status_code == 429:
        return MediaGenError(
            f"The {kind} provider is rate limiting requests. Try again later.")
    return MediaGenError(
        f"The {kind} provider request failed (HTTP {resp.status_code})"
        + (f": {detail[:300]}" if detail else "."))


def _job_from_payload(payload: dict, kind: str) -> ProviderJob:
    if not isinstance(payload, dict) or not payload.get("id"):
        raise MediaGenError(
            f"The {kind} provider did not return a job id; nothing was generated.")
    status = str(payload.get("status") or "queued").lower()
    progress = payload.get("progress")
    err = payload.get("error")
    if isinstance(err, dict):
        err = err.get("message")
    return ProviderJob(
        provider_id=str(payload["id"]), status=status,
        progress=float(progress) if isinstance(progress, (int, float)) else None,
        error=str(err) if err else None,
        download_url=payload.get("download_url") or payload.get("url"),
        raw=payload)


def create_video_job(cfg: GenConfig, *, prompt: str, seconds: int | None = None,  # noqa: PLR0913 — adapter shape fields
                     size: str | None = None,
                     reference_image: bytes | None = None,
                     transport=None) -> ProviderJob:
    """POST /v1/videos (JSON, or multipart with an input_reference)."""
    body: dict = {"prompt": prompt}
    if cfg.model:
        body["model"] = cfg.model
    if seconds:
        body["seconds"] = str(seconds)
    if size:
        body["size"] = size
    with _client(transport) as client:
        if reference_image:
            resp = client.post(
                f"{cfg.base_url}/v1/videos", data=body,
                files={"input_reference": ("reference.png",
                                           reference_image, "image/png")},
                headers=_headers(cfg))
        else:
            resp = client.post(f"{cfg.base_url}/v1/videos", json=body,
                               headers=_headers(cfg))
    if resp.status_code >= 400:
        raise _provider_error(resp, "video")
    return _job_from_payload(resp.json(), "video")


def create_music_job(cfg: GenConfig, *, prompt: str, lyrics: str | None = None,
                     duration_seconds: int | None = None,
                     transport=None) -> ProviderJob | tuple[bytes, str]:
    """POST /v1/music/generations -> job, or (audio_bytes, mime) directly."""
    body: dict = {"prompt": prompt}
    if cfg.model:
        body["model"] = cfg.model
    if lyrics:
        body["lyrics"] = lyrics
    if duration_seconds:
        body["duration_seconds"] = duration_seconds
    with _client(transport) as client:
        resp = client.post(f"{cfg.base_url}/v1/music/generations",
                           json=body, headers=_headers(cfg))
    if resp.status_code >= 400:
        raise _provider_error(resp, "music")
    ctype = resp.headers.get("content-type", "").split(";")[0].strip()
    if ctype.startswith("audio/"):
        return resp.content, ctype
    return _job_from_payload(resp.json(), "music")


def _poll_path(cfg: GenConfig, provider_id: str) -> str:
    if cfg.kind == "video":
        return f"{cfg.base_url}/v1/videos/{provider_id}"
    return f"{cfg.base_url}/v1/music/generations/{provider_id}"


def poll_job(cfg: GenConfig, provider_id: str, transport=None) -> ProviderJob:
    with _client(transport) as client:
        resp = client.get(_poll_path(cfg, provider_id), headers=_headers(cfg))
    if resp.status_code >= 400:
        raise _provider_error(resp, cfg.kind)
    return _job_from_payload(resp.json(), cfg.kind)


def fetch_content(cfg: GenConfig, job: ProviderJob,
                  transport=None) -> tuple[bytes, str]:
    """Download the finished media; magic-check before trusting it."""
    url = job.download_url or f"{_poll_path(cfg, job.provider_id)}/content"
    # A provider-supplied download_url must stay https (or local http):
    # never let a job payload bounce Sangam at an arbitrary http host.
    parsed = urlparse(url)
    if parsed.scheme == "http" and not is_local_url(url):
        raise MediaGenError(
            f"The {cfg.kind} provider returned a non-https download URL; "
            "refusing to fetch it.")
    headers = _headers(cfg) if url.startswith(cfg.base_url) else {}
    with _client(transport) as client:
        resp = client.get(url, headers=headers)
    if resp.status_code >= 400:
        raise _provider_error(resp, cfg.kind)
    data = resp.content
    if not data or len(data) > _MAX_MEDIA_BYTES:
        raise MediaGenError(
            f"The {cfg.kind} provider returned "
            f"{'no media' if not data else 'media over the size limit'}; "
            "nothing was saved.")
    mime = resp.headers.get("content-type", "").split(";")[0].strip()
    if cfg.kind == "video":
        if len(data) < 12 or data[4:8] != b"ftyp":
            raise MediaGenError(
                "The video provider's download is not an MP4 file; "
                "nothing was saved.")
        return data, "video/mp4"
    sniffed = _sniff_audio(data)
    if sniffed is None:
        raise MediaGenError(
            "The music provider's download is not recognisable audio; "
            "nothing was saved.")
    return data, sniffed if not mime.startswith("audio/") else mime


def _sniff_audio(data: bytes) -> str | None:
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if data[:4] == b"OggS":
        return "audio/ogg"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "audio/mp4"
    return None


def run_generation(cfg: GenConfig, create, *, on_progress=None,  # noqa: PLR0913 — poll-loop hooks
                   is_cancelled=None, transport=None,
                   sleep=time.sleep) -> tuple[bytes, str, ProviderJob | None]:
    """Create -> poll -> fetch, honouring cancel between polls.

    ``create`` is a zero-arg callable returning a ProviderJob or, for
    music providers that answer synchronously, (bytes, mime).
    Raises MediaGenError on provider failure/timeout; returns
    (data, mime, final_job|None). Cancellation raises
    MediaGenError("cancelled") — callers map it to the job's
    cancelled state, keeping the provider id in the result.
    """
    created = create()
    if isinstance(created, tuple):
        data, mime = created
        sniffed = _sniff_audio(data)
        if sniffed is None:
            raise MediaGenError(
                "The music provider returned bytes that are not "
                "recognisable audio; nothing was saved.")
        return data, mime if mime.startswith("audio/") else sniffed, None
    job = created
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
    while True:
        if on_progress:
            on_progress(job)
        if job.status in _DONE:
            data, mime = fetch_content(cfg, job, transport=transport)
            return data, mime, job
        if job.status in _FAILED:
            raise MediaGenError(
                job.error or f"The {cfg.kind} provider reported the job failed.")
        if is_cancelled and is_cancelled():
            raise MediaGenError("cancelled")
        if time.monotonic() >= deadline:
            raise MediaGenError(
                f"The {cfg.kind} provider job did not finish within "
                f"{int(POLL_TIMEOUT_SECONDS // 60)} minutes "
                f"(provider job {job.provider_id}, last status "
                f"{job.status}). It may still finish at the provider.")
        sleep(POLL_INTERVAL_SECONDS)
        job = poll_job(cfg, job.provider_id, transport=transport)
