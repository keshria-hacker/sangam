"""Phase 30 P30-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend everyday.py +
frontend life.js/image.js): pack unit-price comparison, shop
margin/markup/break-even, cash change into notes, inverter
battery hours, download time, brick-wall count, wallpaper rolls,
halftone (newspaper dots) photo. All local, deterministic,
stateless, no AI, no new route/tool/table. Voice cloning /
FaceSwap untouched (flagged). Counts 729/4/0.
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


def _client(tmp_path, monkeypatch, name="p30cre.db"):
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


def _auth(client, username="p30cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_unit_price_compare_and_single():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("unit_price",
                    "₹99 for 400 g vs ₹230 for 1 kg")
    # 99/0.4 = 247.50 a kg; 230 a kg is cheaper by 7.07%.
    assert got["per_kg"] == [247.5, 230]
    assert got["cheaper"] == 2
    assert got["saving_percent"] == 7.07
    assert "second" in got["output"].lower()
    assert "quality" in got["note"].lower()

    single = text_tool("unit_price", "₹99 for 400 g")
    assert single["per_100g"] == 24.75
    assert single["per_kg"] == [247.5]

    liquid = text_tool("unit_price",
                       "₹60 for 500 ml vs ₹110 for 1 litre")
    assert liquid["per_litre"] == [120, 110]
    assert liquid["cheaper"] == 2

    pieces = text_tool("unit_price",
                        "₹120 for 6 pieces vs ₹180 for 10 pieces")
    assert pieces["per_piece"] == [20, 18]
    assert pieces["cheaper"] == 2

    same = text_tool("unit_price", "₹50 for 500 g vs ₹100 for 1 kg")
    assert same["cheaper"] == 0
    assert "same" in same["output"].lower()

    for bad in ("₹99 for 400 g vs ₹60 for 500 ml",
                "₹0 for 400 g", "₹99 for 0 g",
                "99 for 400", "₹99 for 400 g vs"):
        with pytest.raises(EverydayError):
            text_tool("unit_price", bad)


def test_shop_margin_markup_and_break_even():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("shop", "cost ₹80, sell ₹100")
    assert got["profit"] == 20
    assert got["margin_percent"] == 20
    assert got["markup_percent"] == 25
    assert "margin" in got["note"].lower()

    loss = text_tool("shop", "cost ₹100, sell ₹80")
    assert loss["profit"] == -20
    assert loss["margin_percent"] == -25

    want = text_tool("shop", "cost ₹80, want 20% margin")
    assert want["sell_price"] == 100
    want_markup = text_tool("shop", "cost ₹80, want 25% markup")
    assert want_markup["sell_price"] == 100

    even = text_tool(
        "shop",
        "fixed ₹10,000 a month, price ₹100, cost ₹80 each")
    assert even["break_even_units"] == 500
    assert "rent" in even["note"].lower()

    # 10000 / (100 - 85) = 666.67 -> 667 whole units.
    rounded = text_tool(
        "shop", "fixed ₹10,000, price ₹100, cost ₹85 each")
    assert rounded["break_even_units"] == 667

    for bad in ("cost ₹80", "cost ₹0, sell ₹100",
                "cost ₹80, want 100% margin",
                "cost ₹80, want -5% margin",
                "fixed ₹10,000, price ₹80, cost ₹80 each",
                "fixed ₹10,000, price ₹70, cost ₹80 each"):
        with pytest.raises(EverydayError):
            text_tool("shop", bad)


def test_cash_change_into_notes():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("cash", "bill ₹763, paid ₹2,000")
    assert got["change"] == 1237
    assert got["notes"] == {"500": 2, "200": 1, "20": 1,
                            "10": 1, "5": 1, "2": 1}
    assert "1,237" in got["output"]
    assert "2,000 note" in got["note"]

    exact = text_tool("cash", "bill ₹500, paid ₹500")
    assert exact["change"] == 0
    assert exact["notes"] == {}

    broke = text_tool("cash", "break ₹1,237.50 into notes")
    assert broke["change"] == 1237.5
    assert broke["notes"]["0.50"] == 1
    total = sum(float(k) * v for k, v in broke["notes"].items())
    assert total == 1237.5

    for bad in ("bill ₹2,000, paid ₹763",
                "break ₹10.25 into notes",
                "break ₹0 into notes", "cash please"):
        with pytest.raises(EverydayError):
            text_tool("cash", bad)


def test_inverter_battery_hours():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("inverter",
                    "battery 150 Ah, 12 V, load 200 W")
    # 150 x 12 = 1800 Wh; 1800 / 200 = 9 hours before losses.
    assert got["watt_hours"] == 1800
    assert got["hours"] == 9
    assert "less" in got["note"].lower()

    eff = text_tool(
        "inverter",
        "battery 150 Ah, 12 V, load 200 W, efficiency 80%")
    assert eff["hours"] == 7.2
    assert "80%" in eff["output"]

    two = text_tool(
        "inverter", "2 batteries 150 Ah, 12 V, load 200 W")
    assert two["watt_hours"] == 3600
    assert two["hours"] == 18

    for bad in ("battery 150 Ah, load 200 W",
                "battery 0 Ah, 12 V, load 200 W",
                "battery 150 Ah, 12 V, load 0 W",
                "battery 150 Ah, 12 V, load 200 W, "
                "efficiency 120%"):
        with pytest.raises(EverydayError):
            text_tool("inverter", bad)


def test_download_time_and_reverse():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("download", "2 GB at 50 Mbps")
    # Decimal GB: 2e9 bytes x 8 / 50e6 bit/s = 320 seconds.
    assert got["seconds"] == 320
    assert "5 minutes 20 seconds" in got["output"]
    assert "real" in got["note"].lower()

    small = text_tool("download", "500 MB at 10 Mbps")
    assert small["seconds"] == 400

    back = text_tool("download", "50 Mbps for 10 minutes")
    # 50e6 x 600 / 8 = 3.75e9 bytes = 3.75 GB.
    assert back["gigabytes"] == 3.75

    for bad in ("2 GB at 0 Mbps", "0 GB at 50 Mbps",
                "2 GB at 50 MBps", "fast download"):
        with pytest.raises(EverydayError):
            text_tool("download", bad)


def test_brick_wall_count():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "bricks",
        "wall 10 ft long, 9 ft high, brick 9 x 4.5 x 3 inch, "
        "mortar 10 mm")
    # Face module (22.86+1) x (7.62+1) cm over 304.8 x 274.32 cm
    # wall = 406.53 -> 407 bricks, one layer.
    assert got["bricks"] == 407
    assert "door" in got["note"].lower()

    waste = text_tool(
        "bricks",
        "wall 10 ft long, 9 ft high, brick 9 x 4.5 x 3 inch, "
        "mortar 10 mm, 5% extra")
    assert waste["bricks"] == 428  # ceil(407 x 1.05)

    metric = text_tool(
        "bricks",
        "wall 3 m long, 2.5 m high, brick 190 x 90 x 90 mm, "
        "mortar 10 mm")
    assert metric["bricks"] == 375  # 75000 / (20 x 10) exactly

    two = text_tool(
        "bricks",
        "wall 10 ft long, 9 ft high, brick 9 x 4.5 x 3 inch, "
        "mortar 10 mm, 2 layers")
    assert two["bricks"] == 814

    for bad in ("wall 10 ft long, brick 9 x 4.5 x 3 inch",
                "wall 0 ft long, 9 ft high, "
                "brick 9 x 4.5 x 3 inch, mortar 10 mm",
                "wall 10 ft long, 9 ft high, "
                "brick 9 x 4.5 x 3 inch, mortar 99 mm"):
        with pytest.raises(EverydayError):
            text_tool("bricks", bad)


def test_wallpaper_rolls_and_repeat():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "wallpaper",
        "wall 12 ft wide, 9 ft high, roll 53 cm wide, 10 m long")
    # 365.76/53 -> 7 strips; each 2.7432 m; 3 strips a roll;
    # ceil(7/3) = 3 rolls.
    assert got["strips"] == 7
    assert got["strips_per_roll"] == 3
    assert got["rolls"] == 3
    assert "door" in got["note"].lower()

    repeat = text_tool(
        "wallpaper",
        "wall 12 ft wide, 9 ft high, roll 53 cm wide, 10 m long, "
        "pattern repeat 64 cm")
    # Strip rounded up to 5 repeats = 3.2 m; still 3 a roll.
    assert repeat["strip_metres"] == 3.2
    assert repeat["rolls"] == 3
    assert "repeat" in repeat["output"].lower()

    for bad in ("wall 12 ft wide, roll 53 cm wide, 10 m long",
                "wall 12 ft wide, 20 ft high, roll 53 cm wide, "
                "5 m long",
                "wall 0 ft wide, 9 ft high, roll 53 cm wide, "
                "10 m long"):
        with pytest.raises(EverydayError):
            text_tool("wallpaper", bad)


def test_halftone_newspaper_dots_photo():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    img = Image.new("RGB", (16, 16), (255, 255, 255))
    for x in range(8):
        for y in range(16):
            img.putpixel((x, y), (0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    out, method = edit_by_instruction(buf.getvalue(), "halftone")
    result = Image.open(io.BytesIO(out[0].data)).convert("RGB")
    assert result.size == (16, 16)
    # Dark half: a black dot centre; light half stays white.
    assert result.getpixel((6, 6)) == (0, 0, 0)
    assert result.getpixel((12, 4)) == (255, 255, 255)
    assert result.getpixel((0, 0)) == (255, 255, 255)  # dot, not fill
    assert "halftone" in method.lower() or "dots" in method.lower()

    out2, _ = edit_by_instruction(buf.getvalue(), "newspaper dots")
    assert Image.open(io.BytesIO(out2[0].data)).size == (16, 16)

    with pytest.raises(UnsupportedOp):
        edit_by_instruction(buf.getvalue(), "halftone with sparkles")


def test_routes_agent_and_ui_wiring(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("unit_price", "₹99 for 400 g vs ₹230 for 1 kg"),
        ("shop", "cost ₹80, sell ₹100"),
        ("cash", "bill ₹763, paid ₹2,000"),
        ("inverter", "battery 150 Ah, 12 V, load 200 W"),
        ("download", "2 GB at 50 Mbps"),
        ("bricks", "wall 10 ft long, 9 ft high, "
                   "brick 9 x 4.5 x 3 inch, mortar 10 mm"),
        ("wallpaper", "wall 12 ft wide, 9 ft high, "
                      "roll 53 cm wide, 10 m long"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "cash", "text": "break ₹100 into notes"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description
    for word in ("unit price", "margin", "change", "inverter",
                 "download", "brick", "wallpaper"):
        assert word in desc.lower()
    assert "halftone" in tools["edit_photo"].description.lower()

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Unit price", "Shop margin", "Cash change",
                  "Inverter battery", "Download time",
                  "Bricks for a wall", "Wallpaper rolls"):
        assert label in life
    image_js = (_ROOT / "mainfiles/frontend/js/features/image"
                / "image.js").read_text(encoding="utf-8")
    assert "Newspaper dots" in image_js
