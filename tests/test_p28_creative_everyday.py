"""Phase 28 P28-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend + frontend):
recipe scaling, paint/tiles home maths, travel speed/time/distance,
pay conversion, tip + split with exact paise shares, subtitle
.srt <-> .vtt conversion, passport-size photo. All local,
deterministic, stateless, no AI, no new route/tool/table. Voice
cloning untouched (flagged). Counts 729/4/0.
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
from decimal import Decimal
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield


_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="p28cre.db"):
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


def _auth(client, username="p28cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_recipe_scaling_exact_fractions():
    from backend.everyday import EverydayError, text_tool

    scaled = text_tool(
        "recipe",
        "serves 4 to 6: 200 g flour, 2 eggs, 1/2 tsp salt, "
        "1.5 cups milk, 1 1/2 tbsp oil, salt to taste")
    assert scaled["scale"] == "3/2"
    out = scaled["output"]
    assert "300 g flour" in out
    assert "3 eggs" in out
    assert "3/4 tsp salt" in out
    assert "2 1/4 cups milk" in out
    assert "2 1/4 tbsp oil" in out
    assert "salt to taste" in out  # no quantity: kept, not invented
    assert "unchanged" in scaled["note"].lower()

    doubled = text_tool("recipe", "double: 200 g flour\n3 eggs")
    assert "400 g flour" in doubled["output"]
    assert "6 eggs" in doubled["output"]

    halved = text_tool("recipe", "half: 3 eggs, 2-3 chillies")
    assert "1 1/2 eggs" in halved["output"]
    assert "1-1 1/2 chillies" in halved["output"]

    for bad in ("serves 0 to 6: 2 eggs", "serves 4 to 0: 2 eggs",
                "200 g flour", "double: salt to taste",
                "serves 4 to 6:", ""):
        with pytest.raises(EverydayError):
            text_tool("recipe", bad)


def test_home_paint_and_tiles():
    from backend.everyday import EverydayError, text_tool

    paint = text_tool(
        "home",
        "room 12 ft x 10 ft, height 9 ft, paint covers "
        "100 sq ft per litre, 2 coats")
    assert paint["wall_area_sq_ft"] == 396.0
    assert paint["litres"] == 7.92
    assert "door" in paint["note"].lower()  # openings not included

    minus = text_tool(
        "home",
        "room 12 ft x 10 ft, height 9 ft, minus 40 sq ft for "
        "doors and windows, paint covers 100 sq ft per litre")
    assert minus["wall_area_sq_ft"] == 356.0
    assert minus["litres"] == 3.56

    ceiling = text_tool(
        "home",
        "room 12 ft x 10 ft, height 9 ft, include ceiling, "
        "paint covers 100 sq ft per litre")
    assert ceiling["wall_area_sq_ft"] == 516.0

    tiles = text_tool(
        "home",
        "floor 12 ft x 10 ft, tile 2 ft x 2 ft, 10% extra, "
        "8 per box")
    assert tiles["tiles"] == 33  # 30 exact + 10%, rounded up
    assert tiles["boxes"] == 5

    plain_tiles = text_tool(
        "home", "floor 10 ft x 10 ft, tile 2 ft x 2 ft")
    assert plain_tiles["tiles"] == 25
    assert "boxes" not in plain_tiles
    assert "cut" in plain_tiles["note"].lower()

    for bad in ("room 0 ft x 10 ft, height 9 ft, paint covers "
                "100 sq ft per litre",
                "room 12 ft x 10 ft, paint covers 100 sq ft "
                "per litre",
                "floor 12 ft x 10 ft, tile 0 ft x 2 ft",
                "paint my room please", ""):
        with pytest.raises(EverydayError):
            text_tool("home", bad)


def test_travel_speed_time_distance():
    from backend.everyday import EverydayError, text_tool

    speed = text_tool("travel", "120 km in 2 hours 30 minutes")
    assert speed["km_per_hour"] == 48.0
    assert "48" in speed["output"]
    assert "average" in speed["note"].lower()

    pace = text_tool("travel", "5 km in 30 minutes")
    assert pace["km_per_hour"] == 10.0
    assert "6" in pace["output"]  # 6 minutes per km

    when = text_tool("travel", "120 km at 60 km/h")
    assert when["minutes"] == 120.0
    assert "2 hours" in when["output"]

    far = text_tool("travel", "60 km/h for 45 minutes")
    assert far["distance_km"] == 45.0

    miles = text_tool("travel", "60 miles in 1 hour")
    assert miles["km_per_hour"] == 96.56  # exact mile, paise-style 2dp

    for bad in ("120 km in 0 minutes", "0 km at 60 km/h",
                "120 km at 0 km/h", "how fast is a train", ""):
        with pytest.raises(EverydayError):
            text_tool("travel", bad)


def test_pay_conversion_honest_gross():
    from backend.everyday import EverydayError, text_tool

    yearly = text_tool("pay", "₹6,00,000 a year")
    assert yearly["monthly"] == 50000.0
    assert "tax" in yearly["note"].lower()
    assert "in-hand" in yearly["note"].lower() or \
        "in hand" in yearly["note"].lower()

    lakh = text_tool("pay", "₹6 lakh a year")
    assert lakh["monthly"] == 50000.0

    hourly = text_tool(
        "pay", "₹500 an hour, 8 hours a day, 22 days a month")
    assert hourly["daily"] == 4000.0
    assert hourly["monthly"] == 88000.0
    assert hourly["yearly"] == 1056000.0

    reverse = text_tool(
        "pay", "₹50,000 a month, 22 days a month, 8 hours a day")
    assert reverse["daily"] == 2272.73
    assert reverse["hourly"] == 284.09

    daily = text_tool("pay", "₹1,000 a day, 26 days a month")
    assert daily["monthly"] == 26000.0
    assert daily["yearly"] == 312000.0

    # In-hand / CTC cannot be derived honestly: refused, not guessed.
    for bad in ("in-hand salary from ₹6 lakh CTC",
                "take home pay for ₹50,000 a month",
                "₹0 a month", "salary please", ""):
        with pytest.raises(EverydayError):
            text_tool("pay", bad)


def test_tip_and_split_shares_sum_exactly():
    from backend.everyday import EverydayError, text_tool

    even = text_tool("tip", "₹1,250 bill, 10% tip, split 4")
    assert even["tip"] == 125.0 and even["total"] == 1375.0
    assert even["shares"] == [343.75, 343.75, 343.75, 343.75]

    odd = text_tool("tip", "₹100 bill, 10% tip, split 3")
    assert odd["total"] == 110.0
    assert odd["shares"] == [36.67, 36.67, 36.66]
    assert sum(Decimal(str(s)) for s in odd["shares"]) == \
        Decimal("110.00")
    assert "paise" in odd["note"].lower() or \
        "paisa" in odd["note"].lower()

    plain = text_tool("tip", "₹900 bill, split between 4 people")
    assert plain["tip"] == 0.0 and plain["shares"] == [225.0] * 4

    fixed = text_tool("tip", "₹1,000 bill, ₹100 tip, split 3")
    assert fixed["total"] == 1100.0
    assert sum(Decimal(str(s)) for s in fixed["shares"]) == \
        Decimal("1100.00")

    for bad in ("₹100 bill, split 0", "₹0 bill, split 3",
                "₹100 bill, 150% tip, split 3", "tip please", ""):
        with pytest.raises(EverydayError):
            text_tool("tip", bad)


def test_subtitle_convert_srt_vtt_both_ways():
    from backend.everyday import EverydayError, text_tool

    srt = ("1\n00:00:01,500 --> 00:00:03,000\nHello there\n\n"
           "2\n00:00:04,5 --> 00:00:06,250\nSecond line\n")
    vtt = text_tool("subtitle_convert", srt, mode="vtt")
    assert vtt["output"].startswith("WEBVTT")
    assert "00:00:01.500 --> 00:00:03.000" in vtt["output"]
    # ,5 is half a second (500 ms), not 5 ms.
    assert "00:00:04.500 --> 00:00:06.250" in vtt["output"]
    assert "Hello there" in vtt["output"]
    assert vtt["cues"] == 2 and vtt["format"] == "vtt"

    back = text_tool("subtitle_convert", vtt["output"], mode="srt")
    assert "1\n00:00:01,500 --> 00:00:03,000\nHello there" in \
        back["output"]
    assert "WEBVTT" not in back["output"]
    assert back["format"] == "srt"

    # No mode (shared UI select): convert to the other format.
    auto = text_tool("subtitle_convert", srt, mode="title")
    assert auto["format"] == "vtt"

    for bad in ("just some words", ""):
        with pytest.raises(EverydayError):
            text_tool("subtitle_convert", bad, mode="vtt")


def test_passport_size_photo_centre_crop():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    img = Image.new("RGB", (800, 600), (200, 180, 160))
    for x in range(350, 450):  # centred "face" block
        for y in range(200, 400):
            img.putpixel((x, y), (60, 60, 70))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    results, method = edit_by_instruction(buf.getvalue(),
                                          "passport size")
    out = Image.open(io.BytesIO(results[0].data)).convert("RGB")
    assert out.size == (413, 531)  # 35x45 mm at 300 dpi
    assert out.getpixel((206, 265)) == (60, 60, 70)
    assert "passport" in method.lower()
    assert "background" in method.lower()  # unchanged, said plainly

    results, _ = edit_by_instruction(buf.getvalue(),
                                     "make it passport size")
    assert results

    # Background change is not claimed: refused, not faked.
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(buf.getvalue(),
                            "passport size with blue background")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    for action, text in (
            ("recipe", "double: 200 g flour, 2 eggs"),
            ("home", "floor 12 ft x 10 ft, tile 2 ft x 2 ft"),
            ("travel", "120 km in 2 hours"),
            ("pay", "₹6,00,000 a year"),
            ("tip", "₹1,250 bill, 10% tip, split 4"),
            ("subtitle_convert",
             "1\n00:00:01,000 --> 00:00:02,000\nHi\n")):
        resp = client.post("/api/everyday/text", headers=headers,
                           json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True

    unauth = client.post("/api/everyday/text", json={
        "action": "tip", "text": "₹100 bill, split 2"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import (
        edit_photo_tool,
        everyday_tool_tool,
    )
    props = everyday_tool_tool.parameters["properties"]
    for action in ("recipe", "home", "travel", "pay", "tip",
                   "subtitle_convert"):
        assert action in props["text_action"]["enum"]
    for word in ("recipe", "tiles", "travel", "pay", "tip",
                 "subtitle"):
        assert word in everyday_tool_tool.description.lower()
    assert "passport" in edit_photo_tool.description.lower()

    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    for label in ("Recipe scaling (serves 4 to 6)",
                  "Paint &amp; tiles (room 12 ft x 10 ft)",
                  "Travel speed &amp; time (120 km in 2 hours)",
                  "Pay (₹6,00,000 a year)",
                  "Tip &amp; split (₹1,250 bill, 10% tip, split 4)",
                  "Convert subtitles (.srt to .vtt)"):
        assert label in life, label
    image_js = (_ROOT / "mainfiles/frontend/js/features/image/image.js"
                ).read_text(encoding="utf-8")
    assert "Passport size" in image_js
