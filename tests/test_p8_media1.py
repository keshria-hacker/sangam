"""P8-MEDIA-1: video/music adapters, voice depth, image edit depth.

Generation is never faked: adapters are tested against a mock
transport speaking the documented shapes, unavailable states are
plain errors, per-job keys are never persisted, and the flagged
kinds (voice cloning, FaceSwap) stay excluded.
"""
from __future__ import annotations

import base64
import io
import os
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
MP3 = b"ID3" + b"\x00" * 64

# P51B124-F: real-shaped webm (EBML header + Segment) — a heard
# recording is container-checked before the engine, so fake
# bytes no longer reach it.
_WEBM = (b"\x1aE\xdf\xa3\x8fB\x86\x81\x01B\x82\x84webm"
         b"B\x87\x81\x02\x18S\x80g" + b"\x00" * 32)


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()
    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p8media_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _poll(client, job_id, h, timeout=15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/media-jobs/{job_id}", headers=h).json()
        if body["status"] in ("succeeded", "failed", "cancelled"):
            return body
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish")


# ------------------------------------------------------------ adapters

def test_resolve_config_honest_unavailable(monkeypatch):
    from backend import media_gen
    from backend.config import settings

    monkeypatch.setattr(settings, "VIDEO_GEN_API_KEY", None)
    monkeypatch.setattr(settings, "MUSIC_GEN_BASE_URL", None)
    monkeypatch.setattr(settings, "MUSIC_GEN_API_KEY", None)
    # Video: base known, no key anywhere -> plain unavailable.
    try:
        media_gen.resolve_config("video")
        raise AssertionError("expected unavailable")
    except media_gen.MediaGenUnavailable as exc:
        assert "key" in str(exc).lower()
    # Music: no default provider invented.
    try:
        media_gen.resolve_config("music", api_key="k")
        raise AssertionError("expected unavailable")
    except media_gen.MediaGenUnavailable as exc:
        # P51B9-B: plain next step, no env-var jargon.
        assert "Multi-step media" in str(exc)
        assert "_GEN_" not in str(exc)
    # http to a public host is refused (SSRF guard); https is fine;
    # http to loopback (user's own server) needs no key.
    try:
        media_gen.resolve_config("music", base_url="http://example.com",
                                 api_key="k")
        raise AssertionError("expected unavailable")
    except media_gen.MediaGenUnavailable as exc:
        assert "https" in str(exc)
    cfg = media_gen.resolve_config("music", base_url="http://127.0.0.1:9000")
    assert cfg.api_key is None and cfg.host == "127.0.0.1"
    status = media_gen.media_gen_status()
    assert status["video"]["configured"] is False
    assert "cloning" in status["not_offered"]


def test_video_adapter_poll_and_fetch():
    import httpx
    from backend import media_gen

    seen = []

    def handler(request):
        seen.append((request.method, str(request.url)))
        assert request.headers.get("authorization") == "Bearer test-key"
        if request.method == "POST":
            return httpx.Response(200, json={
                "id": "vid_1", "status": "queued", "progress": 0})
        if str(request.url).endswith("/content"):
            return httpx.Response(200, content=MP4,
                                  headers={"content-type": "video/mp4"})
        return httpx.Response(200, json={
            "id": "vid_1", "status": "completed", "progress": 100})

    cfg = media_gen.GenConfig("video", "https://api.example.com",
                              "test-key", "model-x")
    transport = httpx.MockTransport(handler)
    data, mime, job = media_gen.run_generation(
        cfg,
        lambda: media_gen.create_video_job(
            cfg, prompt="a cat", seconds=4, transport=transport),
        transport=transport, sleep=lambda _s: None)
    assert (data, mime) == (MP4, "video/mp4")
    assert job.provider_id == "vid_1"
    assert cfg.recipient() == {"kind": "video",
                               "provider_host": "api.example.com",
                               "model": "model-x"}


def test_music_adapter_sync_and_job_shapes_and_bad_bytes():
    import httpx
    from backend import media_gen

    cfg = media_gen.GenConfig("music", "https://music.example.com",
                              "k", "")
    sync = httpx.MockTransport(lambda _req: httpx.Response(
        200, content=MP3, headers={"content-type": "audio/mpeg"}))
    data, mime, job = media_gen.run_generation(
        cfg, lambda: media_gen.create_music_job(cfg, prompt="lofi",
                                                transport=sync),
        transport=sync, sleep=lambda _s: None)
    assert (data, mime, job) == (MP3, "audio/mpeg", None)

    # Non-audio bytes are a failure, never saved as music.
    bad = httpx.MockTransport(lambda _req: httpx.Response(
        200, content=b"<html>nope</html>",
        headers={"content-type": "audio/mpeg"}))
    try:
        media_gen.run_generation(
            cfg, lambda: media_gen.create_music_job(cfg, prompt="x",
                                                    transport=bad),
            transport=bad, sleep=lambda _s: None)
        raise AssertionError("expected failure")
    except media_gen.MediaGenError as exc:
        assert "not recognisable audio" in str(exc)

    # Provider-reported failure carries its message.
    def failing(req):
        if req.method == "POST":
            return httpx.Response(200, json={"id": "m1", "status": "queued"})
        return httpx.Response(200, json={
            "id": "m1", "status": "failed",
            "error": {"message": "lyrics rejected"}})

    transport = httpx.MockTransport(failing)
    try:
        media_gen.run_generation(
            cfg, lambda: media_gen.create_music_job(cfg, prompt="x",
                                                    transport=transport),
            transport=transport, sleep=lambda _s: None)
        raise AssertionError("expected failure")
    except media_gen.MediaGenError as exc:
        assert "lyrics rejected" in str(exc)


# ------------------------------------------------------------ jobs API

def test_video_music_jobs_end_to_end_and_key_never_persisted(
        tmp_path, monkeypatch):
    from backend import media_gen
    from backend.config import settings

    monkeypatch.setattr(settings, "VIDEO_GEN_API_KEY", None)
    monkeypatch.setattr(settings, "MUSIC_GEN_BASE_URL", None)
    monkeypatch.setattr(settings, "MUSIC_GEN_API_KEY", None)
    monkeypatch.setattr(media_gen, "POLL_INTERVAL_SECONDS", 0.01)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)

    # Flagged kinds stay excluded; video/music need a prompt + key.
    for kind in ("clone", "voice_clone", "faceswap"):
        assert client.post("/api/media-jobs", json={"kind": kind},
                           headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={"kind": "video"},
                       headers=h).status_code == 422
    r = client.post("/api/media-jobs",
                    json={"kind": "video", "prompt": "a cat"},
                    headers=h)
    assert r.status_code == 422 and "key" in r.json()["detail"].lower()
    r = client.post("/api/media-jobs",
                    json={"kind": "music", "prompt": "lofi",
                          "api_key": "secret-key"},
                    headers=h)
    assert r.status_code == 422  # no music provider configured

    status = client.get("/api/media-gen/status", headers=h)
    assert status.status_code == 200
    assert status.json()["video"]["configured"] is False

    fake_att = MagicMock()
    fake_att.id = "vid123456789"
    fake_att.url = "/api/media/vid123456789"
    fake_att.mime_type = "video/mp4"
    created = {}

    def fake_create(cfg, **kwargs):
        created["cfg"] = cfg
        created["kwargs"] = kwargs
        return media_gen.ProviderJob("vid_9", "in_progress", progress=40)

    with patch.object(media_gen, "create_video_job", fake_create), \
            patch.object(media_gen, "poll_job",
                         return_value=media_gen.ProviderJob(
                             "vid_9", "completed", progress=100)), \
            patch.object(media_gen, "fetch_content",
                         return_value=(MP4, "video/mp4")), \
            patch("backend.api_routes.media_routes.save_media_file",
                  return_value=fake_att):
        r = client.post("/api/media-jobs", json={
            "kind": "video", "prompt": "a cat surfing",
            "api_key": "secret-key", "duration_seconds": 4}, headers=h)
        assert r.status_code == 202, r.text
        job = _poll(client, r.json()["id"], h)
    assert job["status"] == "succeeded", job
    assert job["result"]["media_id"] == "vid123456789"
    assert job["result"]["provider_job_id"] == "vid_9"
    assert job["result"]["recipient"]["provider_host"] == "api.openai.com"
    # The per-job key reached the adapter but is nowhere persisted.
    assert created["cfg"].api_key == "secret-key"
    assert "api_key" not in job["input"]
    assert "secret-key" not in str(job)


def test_music_job_provider_failure_is_honest(tmp_path, monkeypatch):
    from backend import media_gen

    monkeypatch.setattr(media_gen, "POLL_INTERVAL_SECONDS", 0.01)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    with patch.object(media_gen, "create_music_job",
                      return_value=media_gen.ProviderJob("m1", "queued")), \
            patch.object(media_gen, "poll_job",
                         return_value=media_gen.ProviderJob(
                             "m1", "failed", error="That media job could not finish")):
        r = client.post("/api/media-jobs", json={
            "kind": "music", "prompt": "lofi", "api_key": "k",
            "provider_base_url": "https://music.example.com"}, headers=h)
        assert r.status_code == 202, r.text
        job = _poll(client, r.json()["id"], h)
    assert job["status"] == "failed"
    assert "That media job could not finish" in job["error"]
    assert job["result"]["provider_job_id"] == "m1"


# ------------------------------------------------------------ voice depth

def test_voice_speed_and_language_reach_capable_engines(monkeypatch):
    from backend.voice import service

    calls = {}

    class FakeTTS:
        name = "fake-tts"

        def synthesize(self, text, voice_id=None, speed=None):  # noqa: ARG002 — fake must keep the real TTS signature
            calls["speed"] = speed
            return b"RIFFfake", "audio/wav"

    class FakeSTT:
        name = "fake-stt"

        def transcribe(self, audio, filename="audio.webm", language=None):  # noqa: ARG002 — fake must keep the real STT signature
            calls["language"] = language
            return "hello"

    monkeypatch.setattr(service, "_tts", FakeTTS)
    monkeypatch.setattr(service, "_stt", FakeSTT)
    assert service.tts_speed_supported() is True
    service.synthesize("hi there", speed=1.5)
    assert calls["speed"] == 1.5
    assert service.transcribe(b"x", "a.webm", language="hi") == "hello"
    assert calls["language"] == "hi"

    class PlainTTS:
        name = "plain"

        def synthesize(self, text, voice_id=None):  # noqa: ARG002 — fake must keep the real TTS signature
            return b"RIFFfake", "audio/wav"

    monkeypatch.setattr(service, "_tts", PlainTTS)
    assert service.tts_speed_supported() is False
    # Speed is dropped for engines without it, never an error/fake.
    assert service.synthesize("hi there", speed=1.5)[1] == "audio/wav"


def test_voice_note_keeps_audio_transcript_honest(tmp_path, monkeypatch):
    from backend.voice import VoiceError

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    with patch("backend.api_routes.voice_routes.transcribe",
               side_effect=VoiceError("No STT engine available")):
        r = client.post("/api/voice/notes", headers=h, files={
            "file": ("note.webm", b"\x1aE\xdf\xa3\x8fB\x86\x81\x01B\x82\x84webmB\x87\x81\x02\x18S\x80gfake", "audio/webm")})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["transcript"] is None
    assert "without a transcript" in body["note"]
    assert body["media"]["kind"] == "audio"
    # The kept audio is really retrievable by its owner.
    got = client.get(f"/api/media/{body['media']['id']}", headers=h)
    assert got.status_code == 200 and got.content.endswith(b"fake")

    with patch("backend.api_routes.voice_routes.transcribe",
               return_value="remember the milk"):
        r = client.post("/api/voice/notes", headers=h, files={
            "file": ("note.webm", b"\x1aE\xdf\xa3\x8fB\x86\x81\x01B\x82\x84webmB\x87\x81\x02\x18S\x80gfake", "audio/webm")})
    assert r.json()["transcript"] == "remember the milk"


def test_tts_speed_header_and_stt_language_validation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    with patch("backend.api_routes.voice_routes.synthesize",
               return_value=(b"RIFFfake", "audio/wav")) as synth, \
            patch("backend.api_routes.voice_routes.tts_speed_supported",
                  return_value=True):
        r = client.post("/api/voice/tts", headers=h,
                        json={"text": "hello", "speed": 1.5})
    assert r.status_code == 200
    assert r.headers["x-voice-speed-applied"] == "true"
    assert synth.call_args.kwargs["speed"] == 1.5

    r = client.post("/api/voice/stt", headers=h,
                    data={"language": "not-a-code!"},
                    files={"file": ("a.webm", _WEBM, "audio/webm")})
    assert r.status_code == 422


# ------------------------------------------------------------ image depth

def _png(real_pil, size, color, box=None, box_color=None):
    img = real_pil.new("RGB", size, color)
    if box:
        for x in range(box[0], box[2]):
            for y in range(box[1], box[3]):
                img.putpixel((x, y), box_color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_remove_background_local_solid_and_compare(real_pil):
    from backend.image_ops import compare_images, remove_background

    # White backdrop, red square in the middle (same colour also
    # appears inside the square's hole-free interior only).
    src = _png(real_pil, (40, 40), (255, 255, 255),
               box=(10, 10, 30, 30), box_color=(200, 30, 30))
    with patch("backend.image_ops.get_engine", return_value=None):
        results, method = remove_background(src)
    assert "not AI segmentation" in method
    out = real_pil.open(io.BytesIO(results[0].data)).convert("RGBA")
    assert out.getpixel((0, 0))[3] == 0       # backdrop cleared
    assert out.getpixel((20, 20))[3] == 255   # subject kept

    same = compare_images(src, src)
    assert same["identical_pixels"] is True
    assert same["changed_pixel_share"] == 0
    other = _png(real_pil, (20, 20), (0, 0, 0))
    diff = compare_images(src, other)
    assert diff["second_resized_for_compare"] is True
    assert diff["changed_pixel_share"] > 0.5


def test_image_routes_remove_bg_compare_multi_ref(tmp_path, monkeypatch,
                                                  real_pil):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    src = base64.b64encode(
        _png(real_pil, (30, 30), (255, 255, 255),
             box=(8, 8, 22, 22), box_color=(20, 20, 200))).decode()
    with patch("backend.image_ops.get_engine", return_value=None):
        r = client.post("/api/image/remove-background", headers=h,
                        json={"image_b64": src})
    assert r.status_code == 200, r.text
    assert "solid-background" in r.json()["method"]

    r = client.post("/api/image/compare", headers=h,
                    json={"image_b64": src, "other_b64": src})
    assert r.status_code == 200 and r.json()["identical_pixels"] is True

    # Multi-reference without a capable engine: plain 422, refs are
    # never silently dropped.
    plain_engine = MagicMock(spec=["name", "edits"])
    plain_engine.name = "plain"
    with patch("backend.image_ops.get_engine", return_value=plain_engine):
        r = client.post("/api/image/image-prompt", headers=h, json={
            "image_b64": src, "prompt": "combine these",
            "references_b64": [src]})
    assert r.status_code == 422
    assert "Multi-reference" in r.json()["detail"]
