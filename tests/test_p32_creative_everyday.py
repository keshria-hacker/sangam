"""Phase 32 P32-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend everyday.py +
image_ops.py + frontend life.js/image.js and the wider backend/
frontend for rainwater/power bank/bitrate/typing/LPG/staircase/
contact sheet): roof rainwater litres, LPG cylinder days, stair
steps, power-bank phone charges, video file size, typing speed,
rent rise year by year, and a contact sheet of photo copies.
All local, deterministic, stateless, no AI, no new route/tool/
table. Every rate/price/efficiency is the user's own entered
number; Sangam refuses plainly instead of inventing one.
Password maker stays out of the agent tool. Counts 729/4/0.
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


def _client(tmp_path, monkeypatch, name="p32cre.db"):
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


def _auth(client, username="p32cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_roof_rainwater_litres():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "rainwater",
        "rain 50 mm on roof 10 ft x 12 ft, collect 80%")
    # Roof 3.048 x 3.6576 = 11.148 m2; 1 mm on 1 m2 = 1 litre,
    # so 50 mm = 557.42 litres, 80% collected = 445.93.
    assert got["roof_square_metres"] == 11.15
    assert got["litres"] == 557.42
    assert got["collected_litres"] == 445.93
    assert "first" in got["note"].lower()

    metric = text_tool("rainwater", "rain 10 mm on roof 5 m x 4 m")
    assert metric["litres"] == 200
    assert metric["collected_litres"] is None
    assert "collect" in metric["note"].lower()

    for bad in ("rain on my roof",
                "rain 0 mm on roof 5 m x 4 m",
                "rain 50 mm on roof 5 m x 4 m, collect 120%",
                "rain 50 mm on roof 0 m x 4 m"):
        with pytest.raises(EverydayError):
            text_tool("rainwater", bad)


def test_lpg_cylinder_days():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "lpg", "lpg 14.2 kg, use 300 g a day, refill ₹950")
    # 14200 g / 300 g a day = 47.33 days; 950 x 300 / 14200
    # = ₹20.07 a day, ₹602.11 for 30 days.
    assert got["days"] == 47.33
    assert got["cost_per_day"] == 20.07
    assert got["cost_30_days"] == 602.11
    assert "subsidy" in got["note"].lower()

    kg = text_tool("lpg", "lpg 5 kg, use 0.25 kg a day")
    assert kg["days"] == 20
    assert kg["cost_per_day"] is None
    assert "refill" in kg["note"].lower()

    for bad in ("lpg cylinder",
                "lpg 0 kg, use 300 g a day",
                "lpg 14.2 kg, use 0 g a day",
                "lpg 14.2 kg, use 300 g a day, refill ₹0"):
        with pytest.raises(EverydayError):
            text_tool("lpg", bad)


def test_stair_steps():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "stairs",
        "stairs rise 3 m, step height 17 cm, tread 25 cm")
    # ceil(300 / 17) = 18 risers of 16.67 cm; 17 treads (the top
    # floor is the last step) x 25 cm = 4.25 m of run.
    assert got["steps"] == 18
    assert got["riser_cm"] == 16.67
    assert got["run_metres"] == 4.25
    assert got["angle_degrees"] == 33.69
    assert "railing" in got["note"].lower()

    no_tread = text_tool(
        "stairs", "stairs rise 280 cm, step height 17.5 cm")
    assert no_tread["steps"] == 16
    assert no_tread["riser_cm"] == 17.5
    assert no_tread["run_metres"] is None

    for bad in ("stairs for my house",
                "stairs rise 0 m, step height 17 cm",
                "stairs rise 3 m, step height 40 cm",
                "stairs rise 3 m, step height 17 cm, tread 0 cm"):
        with pytest.raises(EverydayError):
            text_tool("stairs", bad)


def test_power_bank_phone_charges():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "powerbank",
        "power bank 20000 mAh, 3.7 V, phone 5000 mAh, 3.85 V, "
        "efficiency 85%")
    # Bank 20 x 3.7 = 74 Wh, usable 62.9 Wh; phone 5 x 3.85
    # = 19.25 Wh; 62.9 / 19.25 = 3.27 charges.
    assert got["watt_hours"] == 74
    assert got["usable_watt_hours"] == 62.9
    assert got["phone_charges"] == 3.27
    assert "voltage" in got["note"].lower()

    no_eff = text_tool(
        "powerbank",
        "power bank 20000 mAh, 3.7 V, phone 5000 mAh, 3.85 V")
    assert no_eff["phone_charges"] == 3.84  # before losses
    assert "before losses" in no_eff["output"].lower()

    bank_only = text_tool("powerbank", "power bank 10000 mAh, 3.7 V")
    assert bank_only["watt_hours"] == 37
    assert bank_only["phone_charges"] is None

    for bad in ("power bank",
                "power bank 0 mAh, 3.7 V",
                "power bank 20000 mAh, 3.7 V, efficiency 120%",
                "power bank 20000 mAh, 0 V"):
        with pytest.raises(EverydayError):
            text_tool("powerbank", bad)


def test_video_file_size():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "video_size",
        "video 8 Mbps, 10 minutes, audio 128 kbps, card 32 GB")
    # Video 8 x 600 / 8 = 600 MB; audio 0.128 x 600 / 8
    # = 9.6 MB; total 609.6 MB; 32000 / 609.6 = 52 fit.
    assert got["megabytes"] == 609.6
    assert got["gigabytes"] == 0.61
    assert got["videos_that_fit"] == 52
    assert "varies" in got["note"].lower()

    hours = text_tool("video_size", "video 25 Mbps, 1.5 hours")
    assert hours["megabytes"] == 16875
    assert hours["gigabytes"] == 16.88
    assert hours["videos_that_fit"] is None

    for bad in ("video size",
                "video 0 Mbps, 10 minutes",
                "video 8 Mbps, 0 minutes",
                "video 8 Mbps, 10 minutes, card 0 GB"):
        with pytest.raises(EverydayError):
            text_tool("video_size", bad)


def test_typing_speed():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "typing", "typed 1500 characters in 5 minutes, 15 errors")
    # 1500 / 5 chars a word = 300 words in 5 min = 60 wpm;
    # accuracy 1485/1500 = 99%; net 59.4 wpm.
    assert got["words_per_minute"] == 60
    assert got["accuracy_percent"] == 99
    assert got["net_words_per_minute"] == 59.4
    assert "5 characters" in got["note"].lower()

    seconds = text_tool("typing", "typed 450 characters in 90 seconds")
    assert seconds["words_per_minute"] == 60
    assert seconds["accuracy_percent"] is None

    for bad in ("typing test",
                "typed 0 characters in 5 minutes",
                "typed 100 characters in 0 minutes",
                "typed 100 characters in 5 minutes, 101 errors"):
        with pytest.raises(EverydayError):
            text_tool("typing", bad)


def test_rent_rise_year_by_year():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "rent_rise",
        "rent ₹15000 a month, rise 5% a year, 3 years")
    # 15000, 15750, 16537.50 a month; years 180000 + 189000
    # + 198450 = 567450 exactly.
    assert got["monthly_by_year"] == [15000, 15750, 16537.5]
    assert got["total"] == 567450
    assert "deposit" in got["note"].lower()

    paise = text_tool(
        "rent_rise", "rent ₹9,999 a month, rise 10% a year, 2 years")
    # Year 2 monthly 10998.90; total 119988 + 131986.80.
    assert paise["monthly_by_year"] == [9999, 10998.9]
    assert paise["total"] == 251974.8

    for bad in ("rent rise",
                "rent ₹0 a month, rise 5% a year, 3 years",
                "rent ₹15000 a month, rise 5% a year, 0 years",
                "rent ₹15000 a month, rise 150% a year, 3 years"):
        with pytest.raises(EverydayError):
            text_tool("rent_rise", bad)


def test_photo_contact_sheet_copies():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    img = Image.new("RGB", (90, 60), (10, 20, 30))
    img.putpixel((0, 0), (200, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    out, method = edit_by_instruction(buf.getvalue(), "contact sheet")
    result = Image.open(io.BytesIO(out[0].data)).convert("RGB")
    # 2x2 copies with an 8px white cutting gap between them.
    assert result.size == (188, 128)
    assert result.getpixel((0, 0)) == (200, 0, 0)
    assert result.getpixel((98, 0)) == (200, 0, 0)  # second copy
    assert result.getpixel((0, 68)) == (200, 0, 0)  # third copy
    assert result.getpixel((94, 10)) == (255, 255, 255)  # gap
    assert "contact sheet" in method.lower()
    assert "2x2" in method

    out2, _ = edit_by_instruction(buf.getvalue(), "contact sheet 3x1")
    result2 = Image.open(io.BytesIO(out2[0].data)).convert("RGB")
    assert result2.size == (286, 60)

    # A 12 MP phone photo at 2x2 would pass the 40 MP device
    # bound: copies shrink evenly and the sheet stays inside it.
    big = Image.new("RGB", (4000, 3000), (9, 9, 9))
    big_buf = io.BytesIO()
    big.save(big_buf, format="PNG")
    out3, method3 = edit_by_instruction(
        big_buf.getvalue(), "contact sheet")
    result3 = Image.open(io.BytesIO(out3[0].data))
    assert result3.width * result3.height <= 40_000_000
    assert "shrunk" in method3

    with pytest.raises(UnsupportedOp):
        edit_by_instruction(buf.getvalue(), "contact sheet 9x9")
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(buf.getvalue(), "contact sheet 1x1")
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(buf.getvalue(), "contact sheet please")


def test_routes_agent_and_ui_wiring(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("rainwater", "rain 50 mm on roof 10 ft x 12 ft, collect 80%"),
        ("lpg", "lpg 14.2 kg, use 300 g a day, refill ₹950"),
        ("stairs", "stairs rise 3 m, step height 17 cm, tread 25 cm"),
        ("powerbank",
         "power bank 20000 mAh, 3.7 V, phone 5000 mAh, 3.85 V, "
         "efficiency 85%"),
        ("video_size", "video 8 Mbps, 10 minutes"),
        ("typing", "typed 1500 characters in 5 minutes, 15 errors"),
        ("rent_rise", "rent ₹15000 a month, rise 5% a year, 3 years"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "lpg", "text": "lpg 5 kg, use 250 g a day"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("rainwater", "lpg", "stair", "power bank",
                 "video file size", "typing speed", "rent rise"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum
    assert "contact sheet" in tools["edit_photo"].description.lower()

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Rainwater from roof", "LPG cylinder days",
                  "Stair steps", "Power bank charges",
                  "Video file size", "Typing speed", "Rent rise"):
        assert label in life
    image_js = (_ROOT / "mainfiles/frontend/js/features/image"
                / "image.js").read_text(encoding="utf-8")
    assert "Contact sheet copies" in image_js
