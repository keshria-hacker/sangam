"""Phase 22 P22-CREATIVE-EVERYDAY — design/photo/voice/code depth.

Audit vs P21 (photo colours, gradient, rounded/fit, transcript tidy,
extract contacts) and P20 (palette harmonies, sepia/invert/border,
speakable, encode/hash/compare) — none repeated. Verified absent:
colour-vision simulation for a colour pair, subtitles (.srt) from a
transcript, a bounded pattern (regex) tester, photo details before
sharing (location/camera presence, values never shown), and a text
watermark on a photo (the P20 leftover). All local, deterministic,
stateless, no AI, no new route/tool/table. Voice cloning untouched
(flagged). Counts 729/4/0; language held.
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield


_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="p22cre.db"):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="p22cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _png(colour=(30, 30, 30), size=(400, 200)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="PNG")
    return buf.getvalue()


def test_colour_vision_simulation():
    from backend.everyday import colour_tool

    got = colour_tool("#ff0000", "#00ff00")
    vision = got["colour_vision"]
    assert set(vision) == {"protanopia", "deuteranopia", "tritanopia"}
    for entry in vision.values():
        assert entry["colour"].startswith("#")
        assert entry["background"].startswith("#")
        assert entry["contrast"] >= 1.0
        assert isinstance(entry["readable"], bool)
    # Red on green is the classic pair that collapses for red-green
    # colour blindness: the simulated colours end up far closer to
    # each other than the originals, and neither reads well.
    def rgb(hex_value):
        return tuple(int(hex_value[i:i + 2], 16) for i in (1, 3, 5))

    sim = vision["deuteranopia"]
    distance = sum((a - b) ** 2 for a, b in zip(
        rgb(sim["colour"]), rgb(sim["background"]), strict=True)) ** 0.5
    assert distance < 180  # originals are ~360 apart
    assert sim["readable"] is False
    assert sim["colour"] != "#ff0000"
    # A grey has no hue to lose: simulation keeps it (near-)grey.
    grey = colour_tool("#808080", "#ffffff")["colour_vision"]
    for entry in grey.values():
        r, g, b = (int(entry["colour"][i:i + 2], 16) for i in (1, 3, 5))
        assert max(r, g, b) - min(r, g, b) <= 2
    # Existing contract unchanged.
    assert got["hex"] == "#ff0000" and "palette" in got


def test_subtitles_from_transcript():
    from backend.everyday import EverydayError, text_tool

    timed = text_tool(
        "subtitles",
        "[00:00] Hello everyone, welcome back to the channel today. "
        "[00:05] Now we make the poster step by step together.")
    assert timed["timed_from_transcript"] is True
    assert timed["cues"] >= 2
    assert "00:00:00,000 -->" in timed["output"]
    assert "00:00:05,000 -->" in timed["output"]
    assert "Hello everyone" in timed["output"]
    # No word is dropped or invented.
    spoken = " ".join(
        line for line in timed["output"].splitlines()
        if line and "-->" not in line and not line.isdigit())
    assert spoken.split() == ["Hello", "everyone,", "welcome", "back", "to", "the", "channel", "today.", "Now", "we", "make", "the", "poster", "step", "by", "step", "together."]

    plain = text_tool(
        "subtitles",
        "One short line. " + " ".join(["word"] * 60) + ".")
    assert plain["timed_from_transcript"] is False
    assert "estimated" in plain["note"]
    assert plain["cues"] >= 3  # long speech is split into readable cues
    for line in plain["output"].splitlines():
        if line and "-->" not in line and not line.isdigit():
            assert len(line) <= 42
    with pytest.raises(EverydayError):
        text_tool("subtitles", "   ")


def test_pattern_tester_bounded():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("regex", "Order 123, order 45 and ORDER 6",
                    mode="i", other=r"order (\d+)")
    assert got["count"] == 3
    assert [m["text"] for m in got["matches"]] == [
        "Order 123", "order 45", "ORDER 6"]
    assert got["matches"][0]["groups"] == ["123"]
    assert got["matches"][0]["start"] == 0
    assert got["matches"][0]["end"] == 9
    none = text_tool("regex", "nothing here", other=r"\d+")
    assert none["count"] == 0 and none["matches"] == []
    with pytest.raises(EverydayError):
        text_tool("regex", "text", other="([unclosed")
    with pytest.raises(EverydayError):
        text_tool("regex", "text", other="")
    with pytest.raises(EverydayError):
        text_tool("regex", "text", mode="z", other="x")


def test_photo_details_before_sharing():
    from backend.everyday import EverydayError, photo_details
    from PIL import Image

    plain = photo_details(_png(size=(80, 40)))
    assert plain["format"] == "PNG"
    assert plain["width"] == 80 and plain["height"] == 40
    assert plain["has_location"] is False
    assert plain["has_camera_details"] is False
    assert plain["size_bytes"] > 0

    img = Image.new("RGB", (80, 40), (10, 20, 30))
    exif = Image.Exif()
    exif[271] = "TestMake"          # Make
    exif[272] = "TestModel"         # Model
    exif[306] = "2026:12:14 10:00:00"  # DateTime
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    tagged = photo_details(buf.getvalue())
    assert tagged["format"] == "JPEG"
    assert tagged["has_camera_details"] is True
    # Presence only — the values themselves are never returned.
    assert "TestMake" not in str(tagged)
    assert "2026" not in str(tagged)
    with pytest.raises(EverydayError):
        photo_details(b"not a photo")


def test_photo_text_watermark():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    results, method = edit_by_instruction(
        _png(), 'add text "Sangam 2026"')
    assert "Sangam 2026" in method
    out = Image.open(io.BytesIO(results[0].data)).convert("RGB")
    assert out.size == (400, 200)
    assert out.getpixel((2, 2)) == (30, 30, 30)  # top-left untouched
    bottom_right = [out.getpixel((x, y))
                    for x in range(200, 400) for y in range(150, 200)]
    assert any(px != (30, 30, 30) for px in bottom_right)
    # Watermark wording also works; case is kept in the method string.
    _, method2 = edit_by_instruction(_png(), 'watermark "My Photo"')
    assert "My Photo" in method2
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png(), 'add text ""')
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png(), 'add text "' + "x" * 90 + '"')


def test_routes_agent_and_ui(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "subtitles", "text": "[00:00] Hello there friend."})
    assert resp.status_code == 200, resp.text
    assert "-->" in resp.json()["output"]

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "regex", "text": "a1 b2", "other": r"[a-z]\d"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["count"] == 2

    resp = client.post(
        "/api/everyday/image", headers=headers,
        files={"file": ("p.png", _png(size=(80, 40)), "image/png")},
        data={"job": "details"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["width"] == 80

    resp = client.post("/api/everyday/colour", headers=headers, json={
        "colour": "#ff0000", "background": "#00ff00"})
    assert resp.status_code == 200, resp.text
    assert "deuteranopia" in resp.json()["colour_vision"]

    # Unauthenticated is refused.
    assert client.post("/api/everyday/text", json={
        "action": "subtitles", "text": "hi"}).status_code in (401, 403)

    # Agent tool: same everyday_tool, new text actions listed.
    from backend.tools.feature_tools import everyday_tool_tool
    enum = everyday_tool_tool.parameters["properties"]["text_action"]["enum"]
    assert "subtitles" in enum and "regex" in enum
    from backend.tools.feature_tools import edit_photo_tool
    assert "add text" in edit_photo_tool.description

    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    assert "Make subtitles (.srt)" in life
    # B103: label clarified to plain words; pin exact current text.
    assert "Test a text pattern (regex)" in life
    assert "Check photo details" in life
    assert "colour vision" in life.lower()
    studio = (_ROOT / "mainfiles/frontend/js/features/voice/studio.js"
              ).read_text(encoding="utf-8")
    assert "Download subtitles (.srt)" in studio
    image_js = (_ROOT / "mainfiles/frontend/js/features/image/image.js"
                ).read_text(encoding="utf-8")
    assert "Add text to photo" in image_js
