"""Phase 20 P20-CREATIVE-EVERYDAY — design/voice/code/everyday depth.

Audit vs P15-CREATIVE (photo adjust/convert, voice download, poster
Ctrl+D, stale-save guard), P18-EVERYDAY (money/dates/text count-case-
lines-slug-table/colour contrast/photo shrink) and P19-EVERYDAY
(lists findable/recoverable) — none repeated. Verified absent:
colour palette harmonies + best text colour, sepia/invert/border
local photo finishing, speakable-text preparation for TTS (markdown
is read aloud as symbols today), and code/everyday text jobs
(encode/decode, hash fingerprint, compare two texts). All local,
deterministic, stateless, no AI, no new route/tool/table. Voice
cloning untouched (flagged). Counts 729/4/0; language held.
"""
from __future__ import annotations

import asyncio
import hashlib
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


def _client(tmp_path, monkeypatch, name="p20cre.db"):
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


def _auth(client, username="p20cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _png(colour=(200, 30, 30), size=(40, 30)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="PNG")
    return buf.getvalue()


def test_colour_palette_and_best_text_colour():
    from backend.everyday import colour_tool

    red = colour_tool("#ff0000", "#ffffff")
    assert red["palette"]["complementary"] == "#00ffff"
    assert len(red["palette"]["analogous"]) == 2
    assert len(red["palette"]["triadic"]) == 2
    assert len(red["palette"]["tints"]) == 3
    assert len(red["palette"]["shades"]) == 3
    # Tints get lighter, shades darker than the colour itself.
    assert red["palette"]["tints"][0] != "#ff0000"
    assert red["palette"]["shades"][-1] != "#ff0000"
    # White text on marigold-dark vs black: the readable one wins.
    dark = colour_tool("#1a1a2e")
    assert dark["best_text_colour"] == "#ffffff"
    assert dark["best_text_contrast"] >= 4.5
    light = colour_tool("#fff7e6")
    assert light["best_text_colour"] == "#000000"
    # Existing contract unchanged.
    assert red["contrast"] == 4.0 and red["passes_aa_large"] is True


def test_text_encode_decode_hash_compare():
    from backend.everyday import EverydayError, text_tool

    enc = text_tool("encode", "Namaste Sangam!", "base64")
    assert text_tool("decode", enc["output"], "base64")["output"] == \
        "Namaste Sangam!"
    url = text_tool("encode", "a b&c=d", "url")
    assert url["output"] == "a%20b%26c%3Dd"
    assert text_tool("decode", url["output"], "url")["output"] == "a b&c=d"
    hx = text_tool("encode", "Hi", "hex")
    assert hx["output"] == "4869"
    assert text_tool("decode", "48 69", "hex")["output"] == "Hi"
    with pytest.raises(EverydayError):
        text_tool("decode", "not!!base64", "base64")
    with pytest.raises(EverydayError):
        text_tool("encode", "x", "rot13")

    digest = text_tool("hash", "sangam", "sha256")
    assert digest["output"] == hashlib.sha256(b"sangam").hexdigest()
    md5 = text_tool("hash", "sangam", "md5")
    assert md5["output"] == hashlib.md5(b"sangam").hexdigest()
    assert "not" in md5["note"].lower()  # never sold as security

    same = text_tool("compare", "one\ntwo", "", other="one\ntwo")
    assert same["identical"] is True and same["output"] == ""
    diff = text_tool("compare", "one\ntwo\nthree", "",
                     other="one\nTWO\nthree\nfour")
    assert diff["identical"] is False
    assert diff["added_lines"] == 2 and diff["removed_lines"] == 1
    assert "-two" in diff["output"] and "+TWO" in diff["output"]
    with pytest.raises(EverydayError):
        text_tool("compare", "one", "")


def test_speakable_text_preparation():
    from backend.everyday import text_tool

    raw = ("# Welcome\n\n**Dr. Asha** paid ₹500 & saved 10% — see "
           "[the guide](https://example.com/x) or https://example.com.\n\n"
           "- first point\n- second `code` point\n\n"
           "```python\nprint('hi')\n```\n")
    out = text_tool("speakable", raw)
    spoken = out["output"]
    assert "#" not in spoken and "**" not in spoken
    assert "https://" not in spoken and "the guide" in spoken
    assert "Doctor Asha" in spoken
    assert "500 rupees" in spoken and "10 percent" in spoken
    assert "and saved" in spoken
    assert "print('hi')" in spoken and "```" not in spoken
    assert out["words"] == len(spoken.split())
    assert out["characters"] == len(spoken)
    assert out["speaking_minutes"] > 0
    import re as _re

    assert out["parts"] and _re.sub(r"\s", "", "".join(out["parts"])) == \
        _re.sub(r"\s", "", spoken)
    # Long text splits into engine-sized parts at sentence edges.
    long_text = " ".join(f"Sentence number {i} is here." for i in range(120))
    long_out = text_tool("speakable", long_text)
    assert long_out["part_count"] > 1
    assert all(len(part) <= 800 for part in long_out["parts"])


def test_photo_sepia_invert_border_local():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    images, method = edit_by_instruction(_png(), "sepia")
    assert "sepia" in method
    px = Image.open(io.BytesIO(images[0].data)).convert("RGB").getpixel((5, 5))
    assert px[0] >= px[1] >= px[2]  # warm brown order, not the red input

    images, method = edit_by_instruction(_png((10, 20, 30)), "invert colours")
    px = Image.open(io.BytesIO(images[0].data)).convert("RGB").getpixel((5, 5))
    assert px == (245, 235, 225)

    images, method = edit_by_instruction(_png(), "add white border")
    img = Image.open(io.BytesIO(images[0].data)).convert("RGB")
    assert img.size[0] > 40 and img.size[1] > 30
    assert img.getpixel((0, 0)) == (255, 255, 255)
    assert img.getpixel((img.size[0] // 2, img.size[1] // 2)) == (200, 30, 30)

    images, _ = edit_by_instruction(_png(), "add black border 10")
    img = Image.open(io.BytesIO(images[0].data)).convert("RGB")
    assert img.size == (60, 50)
    assert img.getpixel((0, 0)) == (0, 0, 0)
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png(), "add white border 9999")


def test_routes_and_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "compare", "text": "a\nb", "other": "a\nc"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["added_lines"] == 1

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "speakable", "text": "# Hi **there**"})
    assert resp.status_code == 200 and resp.json()["output"] == "Hi there"

    resp = client.post("/api/everyday/colour", headers=headers, json={
        "colour": "#b45309", "background": "#ffffff"})
    assert resp.status_code == 200
    assert resp.json()["palette"]["complementary"].startswith("#")

    # Unauthenticated stays refused.
    assert client.post("/api/everyday/text", json={
        "action": "hash", "text": "x", "mode": "sha256"}
    ).status_code in (401, 403)

    from backend.tools.feature_tools import everyday_tool_handler

    got = asyncio.run(everyday_tool_handler(
        "text", text_action="hash", text="sangam", mode="sha256"))
    assert got["output"] == hashlib.sha256(b"sangam").hexdigest()
    got = asyncio.run(everyday_tool_handler(
        "text", text_action="compare", text="a", other="b"))
    assert got["identical"] is False

    life_js = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
               ).read_text(encoding="utf-8")
    for label in ("Compare two texts", "Encode", "Fingerprint (hash)",
                  "Second text", "colours that go with it",
                  "best text on it"):
        assert label.lower() in life_js.lower(), label
    voice_js = (_ROOT / "mainfiles/frontend/js/features/voice/studio.js"
                ).read_text(encoding="utf-8")
    assert "Clean for reading" in voice_js
    assert "8,000" in voice_js
    image_js = (_ROOT / "mainfiles/frontend/js/features/image/image.js"
                ).read_text(encoding="utf-8")
    for label in ("Sepia", "Invert colours", "White border"):
        assert label in image_js, label
