"""Phase 21 P21-CREATIVE-EVERYDAY — design/voice/code/everyday depth.

Audit vs P20-CREATIVE-EVERYDAY (palette harmonies, sepia/invert/
border, speakable prep, encode/hash/compare) — none repeated.
Verified absent: colours picked from a photo, gradient steps between
two colours, rounded corners (P20 leftover) and fit-to-shape without
cropping, transcript tidy for speech-to-text, and pulling emails /
links / phone numbers out of messy text. All local, deterministic,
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


def _client(tmp_path, monkeypatch, name="p21cre.db"):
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


def _auth(client, username="p21cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _two_colour_png():
    from PIL import Image

    img = Image.new("RGB", (80, 40), (200, 30, 30))
    for x in range(60, 80):  # right quarter blue
        for y in range(40):
            img.putpixel((x, y), (30, 30, 200))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _png(colour=(200, 30, 30), size=(80, 40)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="PNG")
    return buf.getvalue()


def test_photo_palette_and_colour_gradient():
    from backend.everyday import EverydayError, colour_tool, photo_palette

    got = photo_palette(_two_colour_png(), count=4)
    hexes = [c["hex"] for c in got["colours"]]
    assert "#c81e1e" in hexes and "#1e1ec8" in hexes
    shares = {c["hex"]: c["share_percent"] for c in got["colours"]}
    assert shares["#c81e1e"] > shares["#1e1ec8"]
    assert abs(sum(shares.values()) - 100) < 1.5
    assert all(c["best_text_colour"] in ("#000000", "#ffffff")
               for c in got["colours"])
    assert got["width"] == 80 and got["height"] == 40
    with pytest.raises(EverydayError):
        photo_palette(b"not a photo")
    with pytest.raises(EverydayError):
        photo_palette(_png(), count=99)

    grad = colour_tool("#000000", "#ffffff")
    assert grad["gradient"][0] == "#000000"
    assert grad["gradient"][-1] == "#ffffff"
    assert len(grad["gradient"]) == 5
    assert grad["gradient"][2] in ("#7f7f7f", "#808080")
    assert grad["mix"] == grad["gradient"][2]
    # Existing contract unchanged.
    assert grad["palette"]["complementary"] == "#000000"


def test_photo_rounded_corners_and_fit_without_crop():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    images, method = edit_by_instruction(_png(), "rounded corners 12")
    assert "rounded" in method
    img = Image.open(io.BytesIO(images[0].data)).convert("RGBA")
    assert img.size == (80, 40)
    assert img.getpixel((0, 0))[3] == 0          # corner see-through
    assert img.getpixel((40, 20)) == (200, 30, 30, 255)
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png(), "rounded corners 999")

    # Wide photo fitted into a square: nothing cropped, blurred fill.
    images, method = edit_by_instruction(_two_colour_png(), "fit square")
    assert "fit" in method and "no crop" in method
    img = Image.open(io.BytesIO(images[0].data)).convert("RGB")
    assert img.size == (80, 80)
    # Original centre row kept exactly; fill above is not the original.
    assert img.getpixel((10, 40)) == (200, 30, 30)
    assert img.getpixel((70, 40)) == (30, 30, 200)
    images, _ = edit_by_instruction(_png(), "fit 16:9")
    img = Image.open(io.BytesIO(images[0].data)).convert("RGB")
    assert abs(img.width / img.height - 16 / 9) < 0.03
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png(), "fit 0:9")


def test_transcript_tidy():
    from backend.everyday import text_tool

    raw = ("[00:12] um so i went to the the shop , and uh it was "
           "closed . then i came home")
    out = text_tool("transcript", raw)
    assert out["output"] == ("So I went to the shop, and it was "
                             "closed. Then I came home.")
    assert out["fillers_removed"] == 2
    assert out["repeats_removed"] == 1
    assert out["words_after"] < out["words_before"]
    # Meaning words are never swapped for other words.
    clean = text_tool("transcript", "Namaste, welcome home.")
    assert clean["output"] == "Namaste, welcome home."
    assert clean["fillers_removed"] == 0


def test_extract_emails_links_phones():
    from backend.everyday import EverydayError, text_tool

    messy = ("Mail Asha@Example.com or asha@example.com, see "
             "https://example.com/a?x=1. Call +91 98765 43210 or "
             "9876543210. Order 123456 is ready.")
    out = text_tool("extract", messy, "all")
    assert out["emails"] == ["asha@example.com"]
    assert out["links"] == ["https://example.com/a?x=1"]
    assert out["phones"] == ["+919876543210"]
    assert "asha@example.com" in out["output"]
    only = text_tool("extract", messy, "emails")
    assert only["emails"] and only["links"] == [] and only["phones"] == []
    none = text_tool("extract", "nothing to pull out here", "all")
    assert none["emails"] == [] and "No " in none["note"]
    with pytest.raises(EverydayError):
        text_tool("extract", messy, "addresses")


def test_routes_and_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    resp = client.post(
        "/api/everyday/image", headers=headers,
        files={"file": ("p.png", _two_colour_png(), "image/png")},
        data={"job": "palette"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["colours"][0]["hex"] == "#c81e1e"

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "transcript", "text": "um hello there"})
    assert resp.status_code == 200 and resp.json()["output"] == "Hello there."

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "extract", "mode": "all",
        "text": "write to a@b.co today"})
    assert resp.status_code == 200 and resp.json()["emails"] == ["a@b.co"]

    assert client.post("/api/everyday/text", json={
        "action": "extract", "text": "a@b.co"}).status_code in (401, 403)

    from backend.tools.feature_tools import everyday_tool_handler

    got = asyncio.run(everyday_tool_handler(
        "text", text_action="extract", mode="emails", text="a@b.co"))
    assert got["emails"] == ["a@b.co"]
    got = asyncio.run(everyday_tool_handler(
        "text", text_action="transcript", text="uh hello"))
    assert got["output"] == "Hello."

    life_js = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
               ).read_text(encoding="utf-8")
    for label in ("Colours from this photo", "Pull out emails",
                  "Steps to the background"):
        assert label.lower() in life_js.lower(), label
    voice_js = (_ROOT / "mainfiles/frontend/js/features/voice/studio.js"
                ).read_text(encoding="utf-8")
    assert "Tidy transcript" in voice_js
    image_js = (_ROOT / "mainfiles/frontend/js/features/image/image.js"
                ).read_text(encoding="utf-8")
    for label in ("Rounded corners", "Fit square (no crop)"):
        assert label in image_js, label
