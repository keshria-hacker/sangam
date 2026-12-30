"""Phase 31 P31-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend everyday.py +
image_ops.py + frontend life.js/image.js): concrete mix materials,
solar panel yield, one-appliance running cost, seed/fertiliser
field amounts, shopping-list total, plain number summary
(average/middle/most common), music scale/chord notes, and a
drawing grid over a photo. All local, deterministic, stateless,
no AI, no new route/tool/table. No medical/financial advice:
fertiliser/solar/concrete refuse to guess the user's own entered
rate/ratio/sun hours. Voice cloning / FaceSwap untouched
(flagged). Counts 729/4/0.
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


def _client(tmp_path, monkeypatch, name="p31cre.db"):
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


def _auth(client, username="p31cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_concrete_mix_materials():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "concrete",
        "concrete 10 ft x 9 ft x 4 inch, mix 1:2:3")
    # Wet 3.048 x 2.7432 x 0.1016 = 0.8495 m3; dry = x1.54.
    # Cement 1/6 of dry / 0.035 m3 a bag = 6.23 -> 7 bags.
    assert got["wet_cubic_metres"] == 0.85
    assert got["cement_bags"] == 7
    assert got["sand_cubic_metres"] == 0.44
    assert got["stone_cubic_metres"] == 0.65
    assert "engineer" in got["note"].lower()
    assert "water" in got["note"].lower()

    metric = text_tool(
        "concrete", "concrete 3 m x 2.5 m x 10 cm, mix 1:2:3")
    # Wet 0.75 m3, dry 1.155; cement 0.1925 m3 = 5.5 -> 6 bags;
    # sand 0.385, stone 0.5775.
    assert metric["wet_cubic_metres"] == 0.75
    assert metric["cement_bags"] == 6
    assert metric["sand_cubic_metres"] == 0.39
    assert metric["stone_cubic_metres"] == 0.58

    for bad in ("concrete 10 ft x 9 ft, mix 1:2:3",
                "concrete 10 ft x 9 ft x 4 inch",
                "concrete 0 ft x 9 ft x 4 inch, mix 1:2:3",
                "concrete 10 ft x 9 ft x 4 inch, mix 1:0:3",
                "concrete 10 ft x 9 ft x 4 inch, mix 2:2:3"):
        with pytest.raises(EverydayError):
            text_tool("concrete", bad)


def test_solar_panel_yield():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "solar", "solar 1 kW, 5 sun hours, efficiency 80%")
    # 1000 W x 5 h x 0.8 = 4000 Wh = 4 units a day, 120 a month.
    assert got["units_per_day"] == 4
    assert got["units_per_month"] == 120
    assert "weather" in got["note"].lower()
    assert "subsidy" in got["note"].lower()

    watts = text_tool("solar", "solar 550 W, 5 sun hours")
    assert watts["units_per_day"] == 2.75  # no efficiency invented
    assert "before losses" in watts["output"].lower()

    load = text_tool(
        "solar",
        "solar 1 kW, 5 sun hours, efficiency 80%, load 200 W")
    # At full sun the panel makes about 800 W: 600 W spare
    # over a 200 W load.
    assert load["peak_watts"] == 800
    assert load["spare_watts"] == 600

    for bad in ("solar 1 kW", "solar 0 kW, 5 sun hours",
                "solar 1 kW, 30 sun hours",
                "solar 1 kW, 5 sun hours, efficiency 120%"):
        with pytest.raises(EverydayError):
            text_tool("solar", bad)


def test_appliance_running_cost():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "appliance",
        "appliance 75 W, 10 hours a day, 30 days, ₹7.50 per unit")
    # 75 x 10 x 30 / 1000 = 22.5 units; x 7.50 = ₹168.75.
    assert got["units"] == 22.5
    assert got["cost"] == 168.75
    assert "slab" in got["note"].lower()

    no_price = text_tool(
        "appliance", "appliance 1500 W, 2 hours a day, 30 days")
    assert no_price["units"] == 90
    assert no_price["cost"] is None
    assert "per unit" in no_price["note"].lower()

    for bad in ("appliance 75 W, 10 hours a day",
                "appliance 0 W, 10 hours a day, 30 days",
                "appliance 75 W, 30 hours a day, 30 days",
                "appliance 75 W, 10 hours a day, 0 days"):
        with pytest.raises(EverydayError):
            text_tool("appliance", bad)


def test_seed_and_fertiliser_field_amounts():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "field", "seed 10 kg per acre, field 2 acre")
    assert got["total_kg"] == 20
    assert "packet" in got["note"].lower()

    hectare = text_tool(
        "field", "seed 10 kg per acre, field 1 hectare")
    # 1 hectare = 2.47105 acre -> 24.71 kg.
    assert hectare["total_kg"] == 24.71

    urea = text_tool(
        "field", "fertiliser 50 kg per acre, field 2 acre, "
                 "bag 45 kg")
    assert urea["total_kg"] == 100
    assert urea["bags"] == 3  # ceil(100 / 45)

    nutrient = text_tool(
        "field", "urea 46% nitrogen, want 46 kg nitrogen")
    assert nutrient["product_kg"] == 100
    assert "soil" in nutrient["note"].lower()

    for bad in ("seed for my field",
                "seed 0 kg per acre, field 2 acre",
                "seed 10 kg per acre, field 0 acre",
                "urea 0% nitrogen, want 46 kg nitrogen",
                "urea 120% nitrogen, want 46 kg nitrogen"):
        with pytest.raises(EverydayError):
            text_tool("field", bad)


def test_shopping_list_total():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "list_total",
        "rice 2 x ₹60, dal ₹120, oil 1.5 x ₹140")
    # 120 + 120 + 210 = 450 exactly.
    assert got["total"] == 450
    assert got["items"] == 3
    assert "450" in got["output"]

    paise = text_tool("list_total", "tea ₹99.50, sugar ₹45.25")
    assert paise["total"] == 144.75

    for bad in ("rice, dal", "rice 0 x ₹60", "rice ₹0",
                "rice 2 x 60"):
        with pytest.raises(EverydayError):
            text_tool("list_total", bad)


def test_number_summary_plain():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("numbers", "4, 8, 15, 16, 23, 42")
    # Sum 108, average 18, middle (15+16)/2 = 15.5.
    assert got["count"] == 6
    assert got["total"] == 108
    assert got["average"] == 18
    assert got["middle"] == 15.5
    assert got["smallest"] == 4
    assert got["largest"] == 42
    assert got["most_common"] == []

    repeat = text_tool("numbers", "5 5 9")
    assert repeat["most_common"] == [5]
    assert repeat["middle"] == 5

    for bad in ("", "four, eight", "4, x, 8"):
        with pytest.raises(EverydayError):
            text_tool("numbers", bad)


def test_music_scale_and_chord_notes():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("music", "C major scale")
    assert got["notes"] == ["C", "D", "E", "F", "G", "A", "B"]
    assert "Sa" in got["output"]

    minor = text_tool("music", "A minor scale")
    assert minor["notes"] == ["A", "B", "C", "D", "E", "F", "G"]

    sharp = text_tool("music", "F# major scale")
    assert sharp["notes"] == ["F#", "G#", "A#", "B", "C#",
                              "D#", "E#"]

    chord = text_tool("music", "G major chord")
    assert chord["notes"] == ["G", "B", "D"]

    minor_chord = text_tool("music", "D minor chord")
    assert minor_chord["notes"] == ["D", "F", "A"]

    for bad in ("H major scale", "C scale", "C major song",
                "C# minor chord extra"):
        with pytest.raises(EverydayError):
            text_tool("music", bad)


def test_photo_drawing_grid():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    img = Image.new("RGB", (90, 60), (10, 20, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    out, method = edit_by_instruction(buf.getvalue(),
                                      "drawing grid")
    result = Image.open(io.BytesIO(out[0].data)).convert("RGB")
    assert result.size == (90, 60)  # size unchanged
    # 3x3 default: white grid lines at thirds, photo elsewhere.
    assert result.getpixel((30, 10)) == (255, 255, 255)
    assert result.getpixel((10, 20)) == (255, 255, 255)
    assert result.getpixel((10, 10)) == (10, 20, 30)
    assert "grid" in method.lower()

    out2, _ = edit_by_instruction(buf.getvalue(), "grid 4x2")
    result2 = Image.open(io.BytesIO(out2[0].data)).convert("RGB")
    assert result2.getpixel((45, 5)) == (255, 255, 255)
    assert result2.getpixel((10, 30)) == (255, 255, 255)

    with pytest.raises(UnsupportedOp):
        edit_by_instruction(buf.getvalue(), "grid 99x99")
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(buf.getvalue(), "drawing grid please")


def test_routes_agent_and_ui_wiring(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("concrete", "concrete 10 ft x 9 ft x 4 inch, mix 1:2:3"),
        ("solar", "solar 1 kW, 5 sun hours, efficiency 80%"),
        ("appliance",
         "appliance 75 W, 10 hours a day, 30 days, ₹7.50 per unit"),
        ("field", "seed 10 kg per acre, field 2 acre"),
        ("list_total", "rice 2 x ₹60, dal ₹120"),
        ("numbers", "4, 8, 15, 16, 23, 42"),
        ("music", "C major scale"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "numbers", "text": "1, 2, 3"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description
    for word in ("concrete", "solar", "appliance", "seed",
                 "shopping list", "average", "scale"):
        assert word in desc.lower()
    assert "drawing grid" in tools["edit_photo"].description.lower()

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Concrete mix", "Solar panel", "Appliance cost",
                  "Seed &amp; fertiliser", "Shopping list total",
                  "Number summary", "Music scale"):
        assert label in life
    image_js = (_ROOT / "mainfiles/frontend/js/features/image"
                / "image.js").read_text(encoding="utf-8")
    assert "Drawing grid" in image_js
