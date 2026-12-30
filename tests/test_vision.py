"""Vision + multimodal cluster batch tests (SG-0688/SG-0689/SG-0692/
SG-0694/SG-0695/SG-0696/SG-0697/SG-0699, D-VIS-1–D-VIS-8):
deterministic local image analysis, DOM/UI inventory, engine-free
instruction-driven edits, diagram/chart interpretation via the existing
deterministic paths, multimodal capability validation, video upload +
frame inventory, timestamp-aware video summarization, capability-aware
routing to vision models.

Open-ended visual interpretation, OCR, semantic frame content, general
instruction-driven editing and live-model narrative summaries are
BLOCKED on a live vision/generation provider and have no test here by
design — nothing about them is locally closable.
"""
from __future__ import annotations

import base64
import io
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.image_ops import (  # noqa: E402
    UnsupportedOp,
    edit_by_instruction,
    parse_edit_instruction,
)
from backend.vision.analysis import analyze_dom, analyze_image  # noqa: E402
from backend.vision.multimodal import validate_parts  # noqa: E402

# tests/conftest.py stubs PIL (for the OCR tests) with a module that has
# no Image.new/open — every test in this file needs the real Pillow, so
# the conftest `real_pil` fixture is applied file-wide and PIL is only
# ever imported lazily inside helpers / test bodies, never at module
# level here.
pytest.importorskip("PIL")


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield


def _pil_image():
    from PIL import Image

    return Image


# --- fixtures --------------------------------------------------------------

def _make_png(width: int, height: int, color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    _pil_image().new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_video(tmp_path: Path, name: str, *, with_audio: bool) -> Path:
    """Build a tiny real mp4 with ffmpeg (2 s, 64x48). Skipped by the
    caller when ffmpeg is unavailable."""
    out = tmp_path / name
    if with_audio:
        cmd = ["ffmpeg", "-v", "error", "-y",
               "-f", "lavfi", "-i", "color=c=red:s=64x48:d=2",
               "-f", "lavfi", "-i", "sine=frequency=440:d=2",
               "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-c:a", "aac", str(out)]
    else:
        cmd = ["ffmpeg", "-v", "error", "-y",
               "-f", "lavfi", "-i", "color=c=blue:s=64x48:d=2",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode != 0:
        # Fall back to the native mpeg4 encoder when libx264 is absent.
        cmd = [c if c != "libx264" else "mpeg4" for c in cmd]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, f"ffmpeg fixture failed: {proc.stderr}"
    assert out.exists() and out.stat().st_size > 0
    return out


_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not _FFMPEG, reason="ffmpeg/ffprobe not installed")

_DOM = """<!DOCTYPE html><html><head><title>t</title></head><body>
<header><h1>Page title</h1><nav><a href="/a">Home</a><a>Broken</a></nav></header>
<main><h2>Section</h2>
<img src="x.png" alt="chart"><img src="y.png">
<form><label for="name">Name</label><input id="name" name="name">
<input name="unlabeled" type="text">
<label>Wrapped <input name="wrapped" type="checkbox"></label>
<button>Save</button><button aria-label="Close"></button></form>
</main><footer>foot</footer></body></html>"""

_SUMMARY_TRANSCRIPT = (
    "The quarterly review covered revenue growth. "
    "Revenue growth came from the new product line. "
    "The new product line launched in March. "
    "March sales exceeded the forecast. "
    "The forecast was raised for the next quarter. "
)


# --- SG-0688: deterministic local image analysis ---------------------------

def test_analyze_image_solid_red_png():
    result = analyze_image(_make_png(8, 6, (255, 0, 0)))
    assert result["format"] == "PNG"
    assert result["width"] == 8 and result["height"] == 6
    assert result["orientation"] == "landscape"
    assert result["aspect_ratio"] == round(8 / 6, 4)
    assert result["dominant_colors"][0]["color"] == "#ff0000"
    assert result["dominant_colors"][0]["share"] == 1.0
    assert result["mean_brightness"] == pytest.approx(76.0, abs=1.0)
    assert result["colorful"] is True
    assert result["exif"] == {}


def test_analyze_image_grayscale_has_no_colour():
    buf = io.BytesIO()
    _pil_image().new("L", (4, 4), 128).save(buf, format="PNG")
    result = analyze_image(buf.getvalue())
    assert result["mode"] == "L"
    assert result["mean_brightness"] == pytest.approx(128.0, abs=1.0)
    assert result["contrast"] == pytest.approx(0.0, abs=0.01)
    assert result["colorful"] is False


def test_analyze_image_rejects_non_image_bytes():
    with pytest.raises(ValueError, match="damaged and cannot be opened"):
        analyze_image(b"this is not an image")
    with pytest.raises(ValueError):
        analyze_image(b"")


# --- SG-0689: screenshot UI analysis via DOM inventory ---------------------

def test_analyze_dom_inventory():
    result = analyze_dom(_DOM)
    assert result["headings"] == [{"level": 1, "text": "Page title"},
                                  {"level": 2, "text": "Section"}]
    assert result["links"] == {"total": 2, "without_href": 1}
    assert result["buttons"]["total"] == 2
    assert result["buttons"]["unlabelled"] == 0
    assert result["buttons"]["labels"] == ["Save"]
    assert result["forms"] == 1
    assert result["images"] == {"total": 2, "with_alt": 1, "without_alt": 1}
    assert result["landmarks"]["header"] == 1
    assert result["landmarks"]["main"] == 1
    assert result["fields_unlabelled"] == 1
    by_name = {f["name"]: f for f in result["fields"]}
    assert by_name["name"]["labelled"] is True
    assert by_name["unlabeled"]["labelled"] is False
    assert by_name["wrapped"]["labelled"] is True


def test_analyze_dom_rejects_empty():
    with pytest.raises(ValueError):
        analyze_dom("   ")


# --- SG-0692: deterministic instruction-driven editing ---------------------

def test_parse_edit_instruction_vocabulary():
    assert parse_edit_instruction("rotate 90 degrees") == ("rotate", {"degrees": 90.0})
    assert parse_edit_instruction("Rotate 180° counter-clockwise") == ("rotate", {"degrees": 180.0})
    assert parse_edit_instruction("flip horizontally") == ("flip", {"direction": "horizontal"})
    assert parse_edit_instruction("flip vertical") == ("flip", {"direction": "vertical"})
    assert parse_edit_instruction("make it black and white") == ("grayscale", {})
    assert parse_edit_instruction("grayscale") == ("grayscale", {})
    assert parse_edit_instruction("crop to 4x3") == ("crop", {"width": 4, "height": 3})
    assert parse_edit_instruction("resize to 10x5") == ("resize", {"width": 10, "height": 5})


def test_parse_edit_instruction_unmapped_is_422_shaped():
    with pytest.raises(UnsupportedOp, match="generation provider"):
        parse_edit_instruction("change the background to a beach")
    with pytest.raises(UnsupportedOp, match="generation provider"):
        parse_edit_instruction("repaint the cat as a dog")
    with pytest.raises(UnsupportedOp):
        parse_edit_instruction("")


def test_local_edits_produce_expected_pixels():
    blue = _make_png(4, 2, (0, 0, 255))
    results, method = edit_by_instruction(blue, "rotate 90 degrees")
    assert "local rotate" in method
    with _pil_image().open(io.BytesIO(results[0].data)) as img:
        assert img.size == (2, 4)
    results, method = edit_by_instruction(blue, "flip horizontal")
    assert "local flip" in method
    with _pil_image().open(io.BytesIO(results[0].data)) as img:
        assert img.size == (4, 2)
    results, method = edit_by_instruction(_make_png(4, 4, (200, 30, 30)), "black and white")
    assert "grayscale" in method
    with _pil_image().open(io.BytesIO(results[0].data)) as img:
        px = img.getpixel((0, 0))
        assert px[0] == px[1] == px[2]
    results, _ = edit_by_instruction(_make_png(10, 8, (10, 200, 10)), "crop to 4x3")
    with _pil_image().open(io.BytesIO(results[0].data)) as img:
        assert img.size == (4, 3)
    results, method = edit_by_instruction(_make_png(10, 8, (10, 200, 10)), "resize to 5x5")
    assert "not AI upscaling" in method
    with _pil_image().open(io.BytesIO(results[0].data)) as img:
        assert img.size == (5, 5)


def test_local_crop_larger_than_image_is_refused():
    with pytest.raises(UnsupportedOp, match="does not fit"):
        edit_by_instruction(_make_png(4, 4, (0, 0, 0)), "crop to 10x10")


# --- SG-0695: multimodal capability validation ------------------------------

def test_validate_parts_text_always_supported():
    assert validate_parts([{"kind": "text"}], {})["routable"] is True


def test_validate_parts_image_needs_flag():
    vision = {"chat_image_input": True}
    assert validate_parts([{"kind": "text"}, {"kind": "image"}], vision)["routable"] is True
    result = validate_parts([{"kind": "image"}], {"chat_image_input": False})
    assert result["routable"] is False
    assert result["missing_capabilities"] == ["chat_image_input"]
    assert result["parts"][0]["reason"].startswith("Model does not advertise")


def test_validate_parts_video_has_no_model_flag():
    result = validate_parts([{"kind": "video"}], {"chat_image_input": True})
    assert result["routable"] is False
    assert result["missing_capabilities"] == []
    assert "local frame analysis" in result["parts"][0]["reason"]


def test_validate_parts_unknown_kind_is_unsupported():
    result = validate_parts([{"kind": "hologram"}], {})
    assert result["routable"] is False
    assert "Unknown part kind" in result["parts"][0]["reason"]


# --- API ---------------------------------------------------------------------

class _FakeSTT:
    name = "fake-stt"

    def __init__(self, text: str):
        self.text = text

    def is_available(self):
        return True

    def transcribe(self, _audio, _filename="audio.webm"):
        return self.text


def _install_fake_stt(monkeypatch, stt):
    import backend.voice.service as svc_mod

    monkeypatch.setattr(svc_mod, "resolve_tts_engine", lambda _cfg: None)
    monkeypatch.setattr(svc_mod, "resolve_stt_engine", lambda _cfg: stt)


def _api_client(tmp_path, monkeypatch):
    import backend.voice.service as svc_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sangam.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    svc_mod.reset_voice_for_testing()
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "vision_test_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _b64_png(width=8, height=6, color=(255, 0, 0)):
    return base64.b64encode(_make_png(width, height, color)).decode()


def _poll(client, job_id, h, timeout=15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/media-jobs/{job_id}", headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        if body["status"] in ("succeeded", "failed"):
            return body
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s")


# --- SG-0688 / SG-0689 / SG-0694: POST /image/analyze ------------------------

def test_analyze_route_reports_structural_facts(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    resp = client.post("/api/image/analyze",
                       json={"image_b64": _b64_png()}, headers=h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["analysis"]["format"] == "PNG"
    assert body["analysis"]["width"] == 8
    assert body["analysis"]["dominant_colors"][0]["color"] == "#ff0000"
    assert "never a description" in body["note"]


def test_analyze_route_with_dom_and_diagram_and_chart(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    diagram = {"schema_version": 1, "diagram_type": "architecture",
               "meta": {"title": "t", "evidence": "illustrative"},
               "components": [], "connections": []}
    resp = client.post("/api/image/analyze", json={
        "image_b64": _b64_png(), "dom_html": _DOM, "diagram": diagram,
        "chart_csv": "a,b\n1,2\n3,4\n"}, headers=h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ui"]["images"]["without_alt"] == 1
    assert body["ui"]["headings"][0] == {"level": 1, "text": "Page title"}
    assert body["diagram"]["valid"] is True
    assert body["diagram"]["diagnostics"] == []
    assert body["chart"]["row_count"] == 2
    assert [c["name"] for c in body["chart"]["columns"]] == ["a", "b"]


def test_analyze_route_invalid_diagram_reports_diagnostics(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    resp = client.post("/api/image/analyze", json={
        "image_b64": _b64_png(),
        "diagram": {"schema_version": 99, "diagram_type": "nope"}}, headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["diagram"]["valid"] is False
    assert resp.json()["diagram"]["diagnostics"] != []


def test_analyze_route_rejects_non_image(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    resp = client.post("/api/image/analyze",
                       json={"image_b64": base64.b64encode(b"not an image").decode()},
                       headers=h)
    assert resp.status_code == 422


# --- SG-0692: POST /image/edit -------------------------------------------------

def test_edit_route_rotate_changes_dimensions(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    resp = client.post("/api/image/edit",
                       json={"image_b64": _b64_png(4, 2, (0, 0, 255)),
                             "instruction": "rotate 90 degrees"}, headers=h)
    assert resp.status_code == 200, resp.text
    image = resp.json()["images"][0]
    assert "local rotate" in resp.json()["method"]
    media = client.get(image["url"], headers=h)
    assert media.status_code == 200, media.text
    with _pil_image().open(io.BytesIO(media.content)) as img:
        assert img.size == (2, 4)


def test_edit_route_grayscale_and_unmapped(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    resp = client.post("/api/image/edit",
                       json={"image_b64": _b64_png(4, 4, (200, 30, 30)),
                             "instruction": "black and white"}, headers=h)
    assert resp.status_code == 200, resp.text
    image = resp.json()["images"][0]
    media = client.get(image["url"], headers=h)
    with _pil_image().open(io.BytesIO(media.content)) as img:
        px = img.convert("RGB").getpixel((0, 0))
        assert px[0] == px[1] == px[2]
    resp = client.post("/api/image/edit",
                       json={"image_b64": _b64_png(),
                             "instruction": "change the background to a beach"},
                       headers=h)
    assert resp.status_code == 422
    assert "generation provider" in resp.json()["detail"]


# --- SG-0695 / SG-0699: routing endpoints ---------------------------------------

_CATALOG = [
    {"id": "vision-model", "litellm_id": "fixture::vision",
     "input_price_per_token_usd": 0.000001, "output_price_per_token_usd": 0.000002,
     "context_window": 64000,
     "capabilities": {"chat_image_input": True, "chat_audio_input": False}},
    {"id": "text-model", "litellm_id": "fixture::text",
     "input_price_per_token_usd": 0.000001, "output_price_per_token_usd": 0.000002,
     "context_window": 64000,
     "capabilities": {"chat_image_input": False, "chat_audio_input": False}},
    {"id": "multi-model", "litellm_id": "fixture::multi",
     "input_price_per_token_usd": 0.000001, "output_price_per_token_usd": 0.000002,
     "context_window": 64000,
     "capabilities": {"chat_image_input": True, "chat_audio_input": True}},
]


def test_routing_select_required_capabilities(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    resp = client.post("/api/routing/select", json={
        "candidates": _CATALOG, "required_capabilities": ["chat_image_input"]},
        headers=h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # vision-model and multi-model both match 1/1; the tie breaks on
    # prefer (latency, both unknown) then id — multi-model wins the
    # alphabetical tie-break, vision-model must not lose to text-model.
    assert body["model_id"] in ("vision-model", "multi-model")
    assert body["capability_matches"] == 1
    assert body["required_capabilities"] == ["chat_image_input"]


def test_routing_select_vision_preset_and_union(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    resp = client.post("/api/routing/select", json={
        "task": "vision", "candidates": _CATALOG}, headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["model_id"] in ("vision-model", "multi-model")
    resp = client.post("/api/routing/select", json={
        "task": "multimodal", "candidates": _CATALOG}, headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["model_id"] == "multi-model"
    assert resp.json()["capability_matches"] == 2
    # Union: preset needs + an explicit extra flag.
    resp = client.post("/api/routing/select", json={
        "task": "vision", "candidates": _CATALOG,
        "required_capabilities": ["chat_audio_input"]}, headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["model_id"] == "multi-model"
    assert set(resp.json()["required_capabilities"]) == {
        "chat_image_input", "chat_audio_input"}


def test_routing_select_unknown_capability_is_422(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    resp = client.post("/api/routing/select", json={
        "candidates": _CATALOG, "required_capabilities": ["telepathy"]},
        headers=h)
    assert resp.status_code == 422


def test_routing_multimodal_per_part_report(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    resp = client.post("/api/routing/multimodal", json={
        "model_id": "vision-model", "candidates": _CATALOG,
        "parts": [{"kind": "text"}, {"kind": "image"}]}, headers=h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["routable"] is True
    assert body["missing_capabilities"] == []
    resp = client.post("/api/routing/multimodal", json={
        "model_id": "vision-model", "candidates": _CATALOG,
        "parts": [{"kind": "text"}, {"kind": "audio"}, {"kind": "video"}]},
        headers=h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["routable"] is False
    assert body["missing_capabilities"] == ["chat_audio_input"]
    by_kind = {p["kind"]: p for p in body["parts"]}
    assert by_kind["audio"]["supported"] is False
    assert by_kind["video"]["supported"] is False
    assert "local frame analysis" in by_kind["video"]["reason"]
    resp = client.post("/api/routing/multimodal", json={
        "model_id": "no-such-model", "candidates": _CATALOG,
        "parts": [{"kind": "text"}]}, headers=h)
    assert resp.status_code == 422


# --- SG-0696 / SG-0697: video upload + media-job frame analysis -------------

@needs_ffmpeg
def test_video_upload_and_frame_inventory(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    video = _make_video(tmp_path, "clip.mp4", with_audio=True)
    with video.open("rb") as fh:
        resp = client.post("/api/media/upload",
                           files={"file": ("clip.mp4", fh, "video/mp4")},
                           headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["kind"] == "video"
    assert resp.json()["mime_type"] == "video/mp4"
    media_id = resp.json()["id"]
    resp = client.post("/api/media-jobs",
                       json={"kind": "video_frames", "media_id": media_id},
                       headers=h)
    assert resp.status_code == 202, resp.text
    job = _poll(client, resp.json()["id"], h)
    assert job["status"] == "succeeded", job
    result = job["result"]
    assert result["probe"]["duration_s"] == pytest.approx(2.0, abs=0.5)
    assert result["probe"]["width"] == 64
    assert result["probe"]["has_audio"] is True
    assert result["frame_count"] >= 1
    frame = result["frames"][0]
    assert frame["timestamp_s"] == 0.0
    # Lossy H.264 shifts pure red slightly (#fd0000, not #ff0000), so
    # assert red-dominance rather than the exact source colour.
    dominant = frame["analysis"]["dominant_colors"][0]["color"]
    r, g, b = int(dominant[1:3], 16), int(dominant[3:5], 16), int(dominant[5:7], 16)
    assert r >= 250 and g <= 5 and b <= 5
    # Frames are retrievable image attachments.
    media = client.get(frame["url"], headers=h)
    assert media.status_code == 200
    with _pil_image().open(io.BytesIO(media.content)) as img:
        assert img.size == (64, 48)


@needs_ffmpeg
def test_video_summary_with_fake_stt(tmp_path, monkeypatch):
    _install_fake_stt(monkeypatch, _FakeSTT(_SUMMARY_TRANSCRIPT))
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    video = _make_video(tmp_path, "talk.mp4", with_audio=True)
    with video.open("rb") as fh:
        resp = client.post("/api/media/upload",
                           files={"file": ("talk.mp4", fh, "video/mp4")},
                           headers=h)
    assert resp.status_code == 200, resp.text
    media_id = resp.json()["id"]
    resp = client.post("/api/media-jobs",
                       json={"kind": "video_summary", "media_id": media_id},
                       headers=h)
    assert resp.status_code == 202, resp.text
    job = _poll(client, resp.json()["id"], h)
    assert job["status"] == "succeeded", job
    result = job["result"]
    assert result["transcript"] == _SUMMARY_TRANSCRIPT.strip()
    # Extractive summary: every summary sentence comes verbatim from
    # the transcript.
    for sentence in result["summary_sentences"]:
        assert sentence in _SUMMARY_TRANSCRIPT
    assert result["frame_count"] >= 1
    assert result["frames"][0]["timestamp_s"] == 0.0


@needs_ffmpeg
def test_video_summary_no_engine_fails_but_keeps_frames(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    video = _make_video(tmp_path, "talk2.mp4", with_audio=True)
    with video.open("rb") as fh:
        resp = client.post("/api/media/upload",
                           files={"file": ("talk2.mp4", fh, "video/mp4")},
                           headers=h)
    assert resp.status_code == 200, resp.text
    media_id = resp.json()["id"]
    resp = client.post("/api/media-jobs",
                       json={"kind": "video_summary", "media_id": media_id},
                       headers=h)
    assert resp.status_code == 202, resp.text
    job = _poll(client, resp.json()["id"], h)
    assert job["status"] == "failed", job
    error = job["error"] or ""
    assert "Listening is not set up" in error
    assert "recording was not sent anywhere" in error
    assert "Set up a local speech engine in Settings" in error
    # The frame inventory is preserved in the failed result.
    assert job["result"]["frame_count"] >= 1
    assert job["result"]["frames"][0]["timestamp_s"] == 0.0


@needs_ffmpeg
def test_video_summary_no_audio_track_succeeds_without_transcript(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    video = _make_video(tmp_path, "silent.mp4", with_audio=False)
    with video.open("rb") as fh:
        resp = client.post("/api/media/upload",
                           files={"file": ("silent.mp4", fh, "video/mp4")},
                           headers=h)
    assert resp.status_code == 200, resp.text
    media_id = resp.json()["id"]
    resp = client.post("/api/media-jobs",
                       json={"kind": "video_summary", "media_id": media_id},
                       headers=h)
    assert resp.status_code == 202, resp.text
    job = _poll(client, resp.json()["id"], h)
    assert job["status"] == "succeeded", job
    assert job["result"]["transcript"] is None
    assert "no audio track" in job["result"]["audio_note"]
    assert job["result"]["frame_count"] >= 1


def test_video_job_kinds_need_media_id(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    assert client.post("/api/media-jobs", json={"kind": "video_frames"},
                       headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={"kind": "video_summary"},
                       headers=h).status_code == 422
