"""Phase 24 P24-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Audit vs P23 (units, duotone/vignette, WebVTT + subtitle shift,
working days, readability), P22 (colour-vision, .srt, pattern
tester, photo details, watermark), P21 (photo colours, gradient,
rounded/fit, transcript tidy, contact extraction) and P20
(palettes, sepia/invert/border, speakable, encode/hash/compare) —
none repeated. Verified absent: an amount in words (lakh/crore for
cheques/invoices + international), percentages in plain words, a
subtitle check (overlaps / too-fast reading / long lines), and
pencil-sketch / posterize photo finishing. All local,
deterministic, stateless, no AI, no new route/tool/table. Voice
cloning untouched (flagged). Counts 729/4/0; language held.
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


def _client(tmp_path, monkeypatch, name="p24cre.db"):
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


def _auth(client, username="p24cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _png(colour=(120, 120, 120), size=(200, 200)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="PNG")
    return buf.getvalue()


def test_amount_in_words_indian_and_international():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("number_words", "123456")
    assert got["indian"] == ("One lakh twenty-three thousand "
                             "four hundred fifty-six")
    assert got["international"] == ("One hundred twenty-three "
                                    "thousand four hundred fifty-six")
    assert "lakh" in got["output"]
    # The cheque case: rupees and paise, Indian comma grouping.
    cheque = text_tool("number_words", "₹1,00,000.50")
    assert cheque["indian"] == "One lakh rupees and fifty paise"
    assert "hundred thousand" in cheque["international"]
    assert text_tool("number_words", "10000000")["indian"] == \
        "One crore"
    assert text_tool("number_words", "0")["indian"] == "Zero"
    assert text_tool("number_words", "-42")["indian"] == \
        "Minus forty-two"
    # Plain decimal spoken digit by digit, exactly.
    assert text_tool("number_words", "3.50")["indian"] == \
        "Three point five zero"
    with pytest.raises(EverydayError):
        text_tool("number_words", "lots of money")
    with pytest.raises(EverydayError):
        text_tool("number_words", "₹10.999")   # paise cannot split
    with pytest.raises(EverydayError):
        text_tool("number_words", "99999999999999999")  # too large


def test_percent_in_plain_words():
    from backend.everyday import EverydayError, text_tool

    assert text_tool("percent", "15% of 2400")["value"] == 360
    assert text_tool("percent", "15 percent of 2,400")["value"] == 360
    share = text_tool("percent", "450 is what percent of 900")
    assert share["value"] == 50 and "50%" in share["output"]
    change = text_tool("percent", "from 2400 to 3000")
    assert change["value"] == 25 and "increase" in change["output"]
    fall = text_tool("percent", "from 3000 to 2400")
    assert fall["value"] == -20 and "decrease" in fall["output"]
    assert text_tool("percent", "increase 2400 by 15%")["value"] == 2760
    assert text_tool("percent", "decrease 2400 by 15%")["value"] == 2040
    assert text_tool("percent", "2400 + 15%")["value"] == 2760
    # Repeating decimal is labelled approximate, never fake-exact.
    third = text_tool("percent", "1 is what percent of 3")
    assert third["value"] == pytest.approx(33.3333, abs=1e-3)
    assert "≈" in third["output"] or "about" in third["output"]
    with pytest.raises(EverydayError):
        text_tool("percent", "50% of nothing")
    with pytest.raises(EverydayError):
        text_tool("percent", "from 0 to 100")     # change from zero
    with pytest.raises(EverydayError):
        text_tool("percent", "5 is what percent of 0")


def test_subtitle_check_finds_real_problems():
    from backend.everyday import EverydayError, text_tool

    good = ("1\n00:00:01,000 --> 00:00:03,000\nHello there\n\n"
            "2\n00:00:04,000 --> 00:00:06,000\nGeneral reply\n")
    got = text_tool("subtitle_check", good)
    assert got["cues"] == 2 and got["clean"] is True
    assert got["problems"] == []

    bad = ("1\n00:00:01,000 --> 00:00:03,000\nHello there\n\n"
           "2\n00:00:02,500 --> 00:00:03,000\n"
           "This line is far too long to read in half a second flat\n\n"
           "3\n00:00:05,000 --> 00:00:04,000\nBackwards\n")
    got = text_tool("subtitle_check", bad)
    assert got["clean"] is False
    joined = " ".join(got["problems"]).lower()
    assert "overlap" in joined          # cue 2 starts before cue 1 ends
    assert "too fast" in joined or "characters a second" in joined
    assert "long" in joined             # line over 42 characters
    assert "ends before" in joined      # cue 3 backwards
    assert "guideline" in got["note"].lower()
    # WebVTT input is checked the same way.
    vtt = text_tool("subtitle_check",
                    "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHi\n")
    assert vtt["cues"] == 1
    with pytest.raises(EverydayError):
        text_tool("subtitle_check", "no cues at all")


def test_pencil_sketch_and_posterize_photo():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    # Half black, half white: sketch stays a drawing (grey only),
    # dark side dark, flat white side stays paper-white.
    img = Image.new("RGB", (200, 100), (255, 255, 255))
    for x in range(100):
        for y in range(100):
            img.putpixel((x, y), (0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    results, method = edit_by_instruction(buf.getvalue(),
                                          "pencil sketch")
    assert "sketch" in method
    out = Image.open(io.BytesIO(results[0].data)).convert("RGB")
    dark, paper = out.getpixel((10, 50)), out.getpixel((190, 50))
    assert dark[0] == dark[1] == dark[2]      # grey, no colour
    assert dark[0] < 80 and paper[0] > 240

    # Posterize: many shades collapse to few flat levels, colour kept.
    grad = Image.new("RGB", (200, 50))
    for x in range(200):
        for y in range(50):
            grad.putpixel((x, y), (x, 255 - x, 128))
    buf = io.BytesIO()
    grad.save(buf, format="PNG")
    results, method = edit_by_instruction(buf.getvalue(), "posterize")
    assert "poster" in method.lower()
    out = Image.open(io.BytesIO(results[0].data)).convert("RGB")
    reds = {out.getpixel((x, 25))[0] for x in range(200)}
    assert len(reds) <= 4                      # 4 flat levels default
    results, _ = edit_by_instruction(buf.getvalue(),
                                     "posterize 8 levels")
    out = Image.open(io.BytesIO(results[0].data)).convert("RGB")
    reds = {out.getpixel((x, 25))[0] for x in range(200)}
    assert 4 < len(reds) <= 8
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png(), "posterize 7 levels")
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png(), "sketch it like a master please")


def test_routes_agent_and_ui(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "number_words", "text": "₹5000.25"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["indian"] == \
        "Five thousand rupees and twenty-five paise"

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "percent", "text": "18% of 1000"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["value"] == 180

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "subtitle_check",
        "text": "1\n00:00:01,000 --> 00:00:02,000\nHi\n"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["cues"] == 1

    # Unauthenticated is refused.
    assert client.post("/api/everyday/text", json={
        "action": "percent", "text": "18% of 1000"}
    ).status_code in (401, 403)

    # Agent tool: same everyday_tool / edit_photo, new actions listed.
    from backend.tools.feature_tools import edit_photo_tool, everyday_tool_tool
    props = everyday_tool_tool.parameters["properties"]
    for action in ("number_words", "percent", "subtitle_check"):
        assert action in props["text_action"]["enum"]
    assert "sketch" in edit_photo_tool.description
    assert "posterize" in edit_photo_tool.description

    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    assert "Amount in words" in life
    assert "Percent" in life
    assert "Check subtitles" in life
    image_js = (_ROOT / "mainfiles/frontend/js/features/image/image.js"
                ).read_text(encoding="utf-8")
    assert "Pencil sketch" in image_js and "Poster" in image_js
