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

import math
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

from .http_client import sync_client  # P9-PERF: shared SSL context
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
        # P51B9-B: env-var names ("set MUSIC_GEN_BASE_URL") told
        # a customer nothing — batch 8 cleaned voice/image
        # status, this endpoint was missed. Plain next step;
        # the Studio panel is where they can actually act.
        raise MediaGenUnavailable(
            f"No {kind} provider is connected yet. Enter a "
            f"provider address and your own key in Create, "
            f"then Multi-step media, to make {kind} here.")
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
            f"No {kind} provider key yet. Enter your own "
            f"provider key in Create, then Multi-step media — "
            f"it is used for "
            f"this job only and never stored.")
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
    return sync_client(timeout=120, follow_redirects=False,
                        transport=transport)


def _send(kind: str, fn):
    """Run one provider HTTP call; network/timeout failures become
    honest MediaGenError, never raw httpx exceptions (P9-STRESS —
    offline provider must fail fast and plainly)."""
    import httpx  # noqa: PLC0415

    try:
        return fn()
    except httpx.TimeoutException:
        raise MediaGenError(
            f"The {kind} provider did not answer in time. Check the "
            "provider address and your network, then try again.") from None
    except httpx.HTTPError as exc:
        raise MediaGenError(
            f"Could not reach the {kind} provider "
            f"({type(exc).__name__}). Check the provider address and "
            "your network, then try again.") from None


def _json_payload(resp, kind: str) -> dict:
    try:
        payload = resp.json()
    except Exception:  # noqa: BLE001 — non-JSON success body
        raise MediaGenError(
            f"The {kind} provider returned an unreadable reply; "
            "nothing was generated.") from None
    if not isinstance(payload, dict):
        raise MediaGenError(
            f"The {kind} provider returned an unreadable reply; "
            "nothing was generated.")
    return payload


def _read_capped(resp, kind: str) -> bytes:
    """Stream a media download with a hard cap enforced while
    reading, not after the whole body is in memory (P9-STRESS)."""
    chunks: list[bytes] = []
    total = 0
    for chunk in resp.iter_bytes():
        total += len(chunk)
        if total > _MAX_MEDIA_BYTES:
            raise MediaGenError(
                f"The {kind} provider returned media over the size "
                "limit; nothing was saved.")
        chunks.append(chunk)
    return b"".join(chunks)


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
    if isinstance(progress, bool) or not isinstance(progress, (int, float)) \
            or not math.isfinite(progress):
        progress = None
    download = payload.get("download_url") or payload.get("url")
    return ProviderJob(
        provider_id=str(payload["id"]), status=status,
        progress=float(progress) if progress is not None else None,
        error=str(err) if err else None,
        download_url=download if isinstance(download, str) and download
        else None,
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
    def _call():
        with _client(transport) as client:
            if reference_image:
                return client.post(
                    f"{cfg.base_url}/v1/videos", data=body,
                    files={"input_reference": ("reference.png",
                                               reference_image,
                                               "image/png")},
                    headers=_headers(cfg))
            return client.post(f"{cfg.base_url}/v1/videos", json=body,
                               headers=_headers(cfg))

    resp = _send("video", _call)
    if resp.status_code >= 400:
        raise _provider_error(resp, "video")
    return _job_from_payload(_json_payload(resp, "video"), "video")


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
    def _call():
        with _client(transport) as client:
            with client.stream(
                    "POST", f"{cfg.base_url}/v1/music/generations",
                    json=body, headers=_headers(cfg)) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    raise _provider_error(resp, "music")
                ctype = resp.headers.get(
                    "content-type", "").split(";")[0].strip()
                if ctype.startswith("audio/"):
                    return _read_capped(resp, "music"), ctype
                resp.read()
                return _job_from_payload(
                    _json_payload(resp, "music"), "music")

    return _send("music", _call)


def _poll_path(cfg: GenConfig, provider_id: str) -> str:
    if cfg.kind == "video":
        return f"{cfg.base_url}/v1/videos/{provider_id}"
    return f"{cfg.base_url}/v1/music/generations/{provider_id}"


def poll_job(cfg: GenConfig, provider_id: str, transport=None) -> ProviderJob:
    def _call():
        with _client(transport) as client:
            return client.get(_poll_path(cfg, provider_id),
                              headers=_headers(cfg))

    resp = _send(cfg.kind, _call)
    if resp.status_code >= 400:
        raise _provider_error(resp, cfg.kind)
    return _job_from_payload(_json_payload(resp, cfg.kind), cfg.kind)


def fetch_content(cfg: GenConfig, job: ProviderJob,
                  transport=None) -> tuple[bytes, str]:
    """Download the finished media; magic-check before trusting it."""
    url = job.download_url or f"{_poll_path(cfg, job.provider_id)}/content"
    # P9-STRESS: a provider-supplied download_url is untrusted.
    # Credentials go ONLY to the configured provider origin (exact
    # scheme/host/port — a startswith check leaked the key to
    # lookalike hosts like api.example.test.evil.test). Off-origin
    # downloads must be https and never point at loopback/private
    # hosts (SSRF via job payload).
    parsed, base = urlparse(url), urlparse(cfg.base_url)
    same_origin = (parsed.scheme, parsed.hostname, parsed.port) == \
        (base.scheme, base.hostname, base.port)
    if parsed.username or parsed.password:
        raise MediaGenError(
            f"The {cfg.kind} provider returned a download URL with "
            "embedded credentials; refusing to fetch it.")
    if not same_origin:
        if parsed.scheme != "https":
            raise MediaGenError(
                f"The {cfg.kind} provider returned a non-https "
                "download URL; refusing to fetch it.")
        if is_local_url(url):
            raise MediaGenError(
                f"The {cfg.kind} provider returned a download URL "
                "pointing at a local/private host; refusing to fetch it.")
    headers = _headers(cfg) if same_origin else {}

    if not same_origin and transport is None:
        # P15-STRESS: pin the off-origin download to validated public
        # addresses — the is_local_url name check above cannot see a
        # public name resolving (or rebinding) to a private address.
        from .ingest_url import BodyTooLarge, IngestUrlError, pinned_get_sync  # noqa: PLC0415

        try:
            status, resp_headers, data = pinned_get_sync(
                url, timeout=120, max_bytes=_MAX_MEDIA_BYTES)
        except IngestUrlError:
            raise MediaGenError(
                f"The {cfg.kind} provider returned a download URL "
                "pointing at a local/private host; refusing to fetch "
                "it.") from None
        except BodyTooLarge:
            raise MediaGenError(
                f"The {cfg.kind} provider returned media over the size "
                "limit; nothing was saved.") from None
        except Exception as exc:  # noqa: BLE001 — transport failure
            raise MediaGenError(
                f"Could not reach the {cfg.kind} provider "
                f"({type(exc).__name__}). Check the provider address "
                "and your network, then try again.") from None
        if status >= 400:
            raise MediaGenError(
                f"The {cfg.kind} provider request failed "
                f"(HTTP {status}).")
        mime = (resp_headers.get("content-type") or "").split(";")[0].strip()
        return _finish_content(cfg, data, mime)

    def _call():
        with _client(transport) as client:
            with client.stream("GET", url, headers=headers) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    raise _provider_error(resp, cfg.kind)
                mime = resp.headers.get(
                    "content-type", "").split(";")[0].strip()
                return _read_capped(resp, cfg.kind), mime

    data, mime = _send(cfg.kind, _call)
    return _finish_content(cfg, data, mime)


def _finish_content(cfg: GenConfig, data: bytes, mime: str) -> tuple[bytes, str]:
    if not data:
        raise MediaGenError(
            f"The {cfg.kind} provider returned no media; "
            "nothing was saved.")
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
