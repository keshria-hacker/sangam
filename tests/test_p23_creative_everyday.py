"""Phase 23 P23-CREATIVE-EVERYDAY — creative/everyday/voice/code depth.

Audit vs P22 (colour-vision, .srt, pattern tester, photo details,
watermark), P21 (photo colours, gradient, rounded/fit, transcript
tidy, contact extraction) and P20 (palettes, sepia/invert/border,
speakable, encode/hash/compare) — none repeated. QR already exists
client-side in Calendar; tints/shades already in colour_tool.
Verified absent: a unit converter, duotone/vignette photo finishing,
WebVTT subtitles + shifting subtitle timing, adding working days,
and a readability estimate in word count. All local, deterministic,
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


def _client(tmp_path, monkeypatch, name="p23cre.db"):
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


def _auth(client, username="p23cre_user"):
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


def test_unit_converter_plain_words():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("units", "5 km to miles")
    assert got["value"] == pytest.approx(3.10686, abs=1e-4)
    assert got["from_unit"] == "km" and got["to_unit"] == "mile"
    assert "3.107" in got["output"]  # plain rounding, exact in value
    # Temperature is affine, not a plain factor.
    assert text_tool("units", "100 c to f")["value"] == pytest.approx(212)
    assert text_tool("units", "32 fahrenheit to celsius")["value"] == 0
    # Indian everyday + data (decimal, stated) + speed.
    assert text_tool("units", "1 acre to sqft")["value"] == \
        pytest.approx(43560, abs=1)
    data = text_tool("units", "2 gb to mb")
    assert data["value"] == pytest.approx(2000)
    assert "1000" in data["note"]
    assert text_tool("units", "60 kmh to mph")["value"] == \
        pytest.approx(37.2823, abs=1e-3)
    # Same unit is itself; plurals and commas in the number work.
    assert text_tool("units", "1,000 grams to kg")["value"] == 1
    # Refusals are plain and honest.
    with pytest.raises(EverydayError):
        text_tool("units", "5 km to kg")          # different kinds
    with pytest.raises(EverydayError):
        text_tool("units", "5 blorks to miles")   # unknown unit
    with pytest.raises(EverydayError):
        text_tool("units", "just some words")     # no conversion asked
    with pytest.raises(EverydayError):
        text_tool("units", "-300 c to f")         # below absolute zero


def test_duotone_and_vignette_photo():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    # Gradient photo: dark left, bright right.
    img = Image.new("RGB", (200, 100))
    for x in range(200):
        shade = round(255 * x / 199)
        for y in range(100):
            img.putpixel((x, y), (shade, shade, shade))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    gradient = buf.getvalue()

    results, method = edit_by_instruction(gradient, "duotone")
    assert "duotone" in method
    out = Image.open(io.BytesIO(results[0].data)).convert("RGB")
    dark, bright = out.getpixel((2, 50)), out.getpixel((197, 50))
    # Two-colour look: shadows lean to the ink colour, highlights to
    # the paper colour, and it is not plain grey any more.
    assert dark[2] > dark[0]
    assert bright[0] > bright[2]
    assert dark != bright

    results, method = edit_by_instruction(_png(), "vignette")
    assert "vignette" in method
    out = Image.open(io.BytesIO(results[0].data)).convert("RGB")
    centre = out.getpixel((100, 100))
    corner = out.getpixel((2, 2))
    assert centre[0] > 100            # middle stays (nearly) itself
    assert corner[0] < centre[0] - 30  # corners darken clearly
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png(), "vignette a lot please")


def test_subtitles_webvtt_and_shift():
    from backend.everyday import EverydayError, text_tool

    vtt = text_tool("subtitles", "[00:00] Hello there friend today.",
                    mode="vtt")
    assert vtt["output"].startswith("WEBVTT")
    assert "00:00:00.000 -->" in vtt["output"]  # dot, not comma
    assert "Hello there" in vtt["output"]
    # The shared UI mode select must not turn .srt into something else.
    srt = text_tool("subtitles", "[00:00] Hello there friend today.",
                    mode="title")
    assert "00:00:00,000 -->" in srt["output"]
    assert not srt["output"].startswith("WEBVTT")

    source = ("1\n00:00:01,000 --> 00:00:03,000\nHello\n\n"
              "2\n00:00:04,500 --> 00:00:06,000\nWorld\n")
    later = text_tool("subtitle_shift", source, other="+2.5")
    assert "00:00:03,500 --> 00:00:05,500" in later["output"]
    assert "00:00:07,000 --> 00:00:08,500" in later["output"]
    assert later["cues"] == 2 and later["dropped"] == 0
    # Shifting before zero: a cue wholly before zero is dropped and
    # counted; a straddling cue starts at zero. Nothing goes negative.
    earlier = text_tool("subtitle_shift", source, other="-4")
    assert earlier["dropped"] == 1 and earlier["cues"] == 1
    assert "00:00:00,500 --> 00:00:02,000" in earlier["output"]
    assert "-" not in earlier["output"].split("-->")[0]
    with pytest.raises(EverydayError):
        text_tool("subtitle_shift", source, other="soon")
    with pytest.raises(EverydayError):
        text_tool("subtitle_shift", "no cues here", other="+1")
    with pytest.raises(EverydayError):
        text_tool("subtitle_shift", source, other="")


def test_add_working_days():
    from backend.everyday import EverydayError, date_tool

    # 2026-12-14 is a Monday; +5 working days lands next Monday.
    got = date_tool("add_working", start="2026-12-14", days=5)
    assert got["result"] == "2026-12-21"
    assert got["weekday"] == "Monday"
    assert "holiday" in got["note"].lower()
    # Friday + 1 working day is Monday, not Saturday.
    assert date_tool("add_working", start="2026-12-18",
                     days=1)["result"] == "2026-12-21"
    # Backwards works; zero stays put even on a weekend.
    assert date_tool("add_working", start="2026-12-21",
                     days=-1)["result"] == "2026-12-18"
    assert date_tool("add_working", start="2026-12-19",
                     days=0)["result"] == "2026-12-19"
    with pytest.raises(EverydayError):
        date_tool("add_working", start="2026-12-14", days=100000)
    # Existing actions unchanged.
    assert date_tool("add", start="2026-12-14", days=5)["result"] == \
        "2026-12-19"


def test_count_readability_estimate():
    from backend.everyday import text_tool

    easy = text_tool("count", "The cat sat. The dog ran. We had fun.")
    assert easy["words"] == 9 and easy["sentences"] == 3
    assert easy["avg_words_per_sentence"] == 3.0
    assert easy["longest_sentence_words"] == 3
    assert easy["reading_ease"] >= 80
    assert "easy" in easy["readability"].lower()
    hard = text_tool("count", " ".join(
        ["institutionalisation"] * 30) + ".")
    assert hard["reading_ease"] < easy["reading_ease"]
    assert hard["longest_sentence_words"] == 30
    assert "estimate" in hard["note"].lower()
    # Empty text: no invented score.
    empty = text_tool("count", "")
    assert empty["words"] == 0
    assert empty["reading_ease"] is None


def test_routes_agent_and_ui(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "units", "text": "5 km to miles"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["value"] == pytest.approx(3.10686, abs=1e-4)

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "subtitle_shift",
        "text": "1\n00:00:01,000 --> 00:00:02,000\nHi\n",
        "other": "+1"})
    assert resp.status_code == 200, resp.text
    assert "00:00:02,000" in resp.json()["output"]

    resp = client.post("/api/everyday/dates", headers=headers, json={
        "action": "add_working", "start": "2026-12-18", "days": 1})
    assert resp.status_code == 200, resp.text
    assert resp.json()["result"] == "2026-12-21"

    # Unauthenticated is refused.
    assert client.post("/api/everyday/text", json={
        "action": "units", "text": "5 km to miles"}
    ).status_code in (401, 403)

    # Agent tool: same everyday_tool, new actions listed.
    from backend.tools.feature_tools import everyday_tool_tool
    props = everyday_tool_tool.parameters["properties"]
    assert "units" in props["text_action"]["enum"]
    assert "subtitle_shift" in props["text_action"]["enum"]
    assert "add_working" in props["date_action"]["enum"]
    from backend.tools.feature_tools import edit_photo_tool
    assert "duotone" in edit_photo_tool.description
    assert "vignette" in edit_photo_tool.description

    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    assert "Convert units" in life
    assert "Move subtitles" in life
    assert "working days" in life
    image_js = (_ROOT / "mainfiles/frontend/js/features/image/image.js"
                ).read_text(encoding="utf-8")
    assert "Duotone" in image_js and "Vignette" in image_js
