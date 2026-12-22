"""P51B118-F media/image/audio plain re-probe + docs.

Re-probed first at base d3df27855: media import/upload already
refused damaged picture/audio/video plainly (P51B108-F/109-F
hold), but a garbage file renamed .mp3 was kept as a voice
note with success (201), valid base64 carrying garbage picture
bytes leaked raw Pillow text ("cannot identify image file
<_io.BytesIO object at 0x...>") or was masked by the missing
engine/model, and caption answered 200 for a damaged picture.
Media-job and voice refusals echoed typed values and spoke
field names. Docs re-based to batches 1-117 / d3df27855.
Tabs/journeys live results are in P51B118-F.md.
"""
import asyncio
import base64
import io
import json
import os
import re
import sys
import wave
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("SECRETXYZ", "BytesIO", "cannot identify", "Pillow",
           "RIFF", "base_url", "http(s)", "ISO code",
           "Empty audio file", "exceeds size limit",
           "Voice is not enabled", "Unknown media job kind",
           "local_edit", "fetch_url", "scene_code",
           "budget_cap_usd", "media_ids", "awaiting_approval",
           "corrupt", "max_results", "Unknown edit",
           "needs a prompt describing", "Media job not found")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def _wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * 800)
    return buf.getvalue()


def _png(real_pil) -> bytes:
    buf = io.BytesIO()
    real_pil.new("RGB", (8, 8), (255, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()


def test_damaged_picture_refused_at_decode(real_pil):
    from backend.api_routes.image_routes import _decode_b64
    from backend.image_ops import UnsupportedOp, compare_images
    from backend.vision.analysis import analyze_image
    from fastapi import HTTPException

    garbage = base64.b64encode(
        b"SECRETXYZ garbage not a picture").decode()
    for field in ("image_b64", "mask_b64", "other_b64",
                  "references_b64"):
        try:
            _decode_b64(garbage, field)
        except HTTPException as exc:
            assert exc.status_code == 422
            _plain(exc.detail)
        else:  # pragma: no cover - damaged picture accepted
            raise AssertionError(field)
    # A real picture still decodes, wrapped encoding included.
    real = base64.b64encode(_png(real_pil)).decode()
    wrapped = "\n".join(
        real[i:i + 16] for i in range(0, len(real), 16))
    assert _decode_b64(wrapped, "image_b64") == _png(real_pil)
    # Engine-side readable checks are plain too, no raw leak.
    for call in (lambda: analyze_image(b"SECRETXYZ garbage"),
                 lambda: compare_images(b"SECRETXYZ", _png(real_pil))):
        try:
            call()
        except (ValueError, UnsupportedOp) as exc:
            _plain(str(exc))
        else:  # pragma: no cover
            raise AssertionError(call)


def test_media_image_audio_api_plain_states(tmp_path, monkeypatch, real_pil):
    from backend.config import settings
    from backend.database import (
        Base,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b118f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    data = client.post(
        "/api/auth/register",
        json={"username": "p51b118f_user",
              "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])
        return response

    garbage_b64 = base64.b64encode(
        b"SECRETXYZ garbage not media").decode()
    # Damaged import still refused, every kind (108/109 hold).
    for name, mime in (("x.png", "image/png"),
                       ("x.mp3", "audio/mpeg"),
                       ("x.mp4", "video/mp4")):
        refused(client.post(
            "/api/media/import", headers=headers,
            json={"format": "sangam.media", "version": 1,
                  "attachment": {"filename": name,
                                 "mime_type": mime},
                  "data_b64": garbage_b64}))
    # Damaged picture refused before engine/model state.
    for path, body in (
            ("/api/image/vary", {"image_b64": garbage_b64}),
            ("/api/image/upscale", {"image_b64": garbage_b64}),
            ("/api/image/remove-background",
             {"image_b64": garbage_b64}),
            ("/api/image/caption", {"image_b64": garbage_b64}),
            ("/api/image/describe", {"image_b64": garbage_b64}),
            ("/api/image/analyze", {"image_b64": garbage_b64}),
            ("/api/image/mask", {"mask_b64": garbage_b64}),
            ("/api/image/edit",
             {"image_b64": garbage_b64,
              "instruction": "flip horizontal"})):
        refused(client.post(path, headers=headers, json=body))
    # Real picture still analysed.
    real = client.post(
        "/api/image/analyze", headers=headers,
        json={"image_b64": base64.b64encode(_png(real_pil)).decode()})
    assert real.status_code == 200, real.text
    assert real.json()["analysis"]["format"] == "PNG"

    # Damaged voice note refused, nothing kept; real wav kept.
    refused(client.post(
        "/api/voice/notes", headers=headers,
        files={"file": ("note.mp3", b"SECRETXYZ garbage",
                        "audio/mpeg")}))
    refused(client.post(
        "/api/voice/notes", headers=headers,
        files={"file": ("note.txt", b"hello", "text/plain")}))
    empty = client.post(
        "/api/voice/notes", headers=headers,
        files={"file": ("note.mp3", b"", "audio/mpeg")})
    refused(empty, 400)
    kept = client.post(
        "/api/voice/notes", headers=headers,
        files={"file": ("note.wav", _wav(), "audio/wav")})
    assert kept.status_code == 201, kept.text
    assert kept.json()["media"]["kind"] == "audio"

    # Audio plain states: wrong kind, language, engine address,
    # wav reading — no jargon, no echo.
    refused(client.post(
        "/api/voice/stt", headers=headers,
        files={"file": ("note.txt", b"hello", "text/plain")}))
    refused(client.post(
        "/api/voice/stt", headers=headers,
        files={"file": ("note.wav", _wav(), "audio/wav")},
        data={"language": "not-a-code!"}))
    refused(client.post(
        "/api/voice/engine/test", headers=headers,
        json={"base_url": "SECRETXYZ"}))
    refused(client.post(
        "/api/voice/vad", headers=headers,
        files={"file": ("note.wav", b"SECRETXYZ garbage",
                        "audio/wav")}))

    # Media jobs: unknown kind/edit and missing pieces plain.
    for body in (
            {"kind": "SECRETXYZ"},
            {"kind": "image", "prompt": "  "},
            {"kind": "video"},
            {"kind": "music", "prompt": "  "},
            {"kind": "local_edit"},
            {"kind": "local_edit", "operation": "SECRETXYZ",
             "media_ids": ["x"]},
            {"kind": "fetch_url"},
            {"kind": "motion"},
            {"kind": "motion", "scene_code": "x = 1",
             "quality": "SECRETXYZ"},
            {"kind": "image", "prompt": "cat",
             "budget_cap_usd": -1}):
        refused(client.post("/api/media-jobs", headers=headers,
                            json=body))
    refused(client.get("/api/media-jobs/nopeSECRETXYZ",
                       headers=headers), 404)
    refused(client.post("/api/media-jobs/nope/cancel",
                        headers=headers, json={}), 404)


def test_docs_current_to_batch117():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "d3df27855" in text, rel
        assert "0efc799ff" in text, rel  # batch-116 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–117 merged" in read("README.md")
    assert "1,557" in read("README.md")
    assert "3,978 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    assert "4,755 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,077 tracked" in index and "1,072 tracked" in index
    assert "| `docs/planning/` | 1,011 |" in index
    assert "961 → 966" in index
    assert "956 → 961" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "d3df27855" in links
    assert "batches 19–125" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
