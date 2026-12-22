"""Phase 40 P40-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched everyday.py, life.js and
feature_tools.py for water can, meter reading, garland, bead
necklace, flex banner, nursery/seedling and screen print — all
zero hits; mandi appeared only in grain_sale's note saying mandi
fees are excluded, which mandi_sale now fills. Nearest neighbours
kept distinct: water_tanker is tanker loads, slab_bill starts
from units already counted, grain_sale is gross sale value,
frame_moulding is picture framing, printing_cost is pages,
field is seed/fertiliser per acre, tailor_cloth is stitching —
none rebuilt): drinking-water can refills, meter-reading units,
mandi sale net after commission, flower garlands, bead necklace,
flex banner, nursery seedling trays, and screen printing. All
local, deterministic, stateless, no AI, no new route/tool/table.
Every rate/price/waste/extra is the user's own entered number;
Sangam refuses plainly instead of inventing one, and a missing
price never fakes a total. Password maker stays out of the agent
tool. Counts 729/4/0.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="p40cre.db"):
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


def _auth(client, username="p40cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _tool(action, text):
    from backend.everyday import text_tool

    return text_tool(action, text)


def _refused(action, text):
    from backend.everyday import EverydayError, text_tool

    with pytest.raises(EverydayError):
        text_tool(action, text)


def test_water_can_refills_a_month():
    out = _tool("water_can",
                "water can 20 litres at ₹40, 15 cans a month, "
                "deposit ₹150")
    assert out["litres_a_month"] == 300.0
    assert out["monthly_total"] == 600.0
    assert out["per_litre"] == 2.0
    assert out["deposit"] == 150.0
    assert out["first_payment"] == 750.0
    plain = _tool("water_can",
                  "water can 20 litres at ₹45, 10 cans a month")
    assert plain["monthly_total"] == 450.0
    assert plain["deposit"] is None
    assert plain["first_payment"] is None
    _refused("water_can",
             "water can 200 litres at ₹40, 15 cans a month")
    _refused("water_can", "water can 20 litres, 15 cans a month")


def test_meter_reading_units():
    out = _tool("meter_units",
                "meter reading 12345 to 12595, ₹7 per unit")
    assert out["units"] == 250.0
    assert out["total"] == 1750.0
    same = _tool("meter_units",
                 "meter reading 100 to 100, ₹7.50 per unit")
    assert same["units"] == 0.0
    assert same["total"] == 0.0
    # A backwards reading is never guessed into a rollover.
    _refused("meter_units",
             "meter reading 12595 to 12345, ₹7 per unit")
    _refused("meter_units", "meter reading 12345, ₹7 per unit")


def test_mandi_sale_net_after_deductions():
    out = _tool("mandi_sale",
                "mandi sale ₹50000, commission 2%, "
                "transport ₹1500, labour ₹500")
    assert out["commission_amount"] == 1000.0
    assert out["deductions"] == 3000.0
    assert out["net"] == 47000.0
    assert out["net"] + out["deductions"] == 50000.0
    plain = _tool("mandi_sale", "mandi sale ₹20000, commission 1.5%")
    assert plain["commission_amount"] == 300.0
    assert plain["net"] == 19700.0
    assert plain["transport"] is None
    _refused("mandi_sale", "mandi sale ₹50000, commission 60%")
    _refused("mandi_sale",
             "mandi sale ₹1000, commission 2%, transport ₹1500")
    _refused("mandi_sale", "mandi sale ₹50000")


def test_flower_garlands_with_waste():
    out = _tool("flower_garland",
                "garland 12 garlands, 80 flowers each, "
                "waste 10%, flowers ₹300 per 100")
    assert out["flowers_needed"] == 960
    assert out["flowers_with_waste"] == 1056
    assert out["hundreds_to_buy"] == 11
    assert out["total"] == 3300.0
    plain = _tool("flower_garland",
                  "garland 5 garlands, 60 flowers each")
    assert plain["flowers_needed"] == 300
    assert plain["flowers_with_waste"] == 300
    assert plain["total"] is None
    _refused("flower_garland",
             "garland 12 garlands, 9000 flowers each")
    _refused("flower_garland",
             "garland 12 garlands, 80 flowers each, waste 80%")
    _refused("flower_garland", "garland 12 garlands")


def test_bead_necklace_strands():
    out = _tool("bead_necklace",
                "bead necklace 45 cm long, bead 8 mm, "
                "strand 40 cm at ₹120")
    assert out["beads"] == 57
    assert out["strands"] == 2
    assert out["spare_beads"] == 43
    assert out["total"] == 240.0
    plain = _tool("bead_necklace",
                  "bead necklace 40 cm long, bead 10 mm")
    assert plain["beads"] == 40
    assert plain["strands"] is None
    assert plain["total"] is None
    _refused("bead_necklace",
             "bead necklace 45 cm long, bead 80 mm")
    _refused("bead_necklace", "bead necklace pretty")


def test_flex_banner_by_square_foot():
    out = _tool("flex_banner",
                "flex banner 6 ft x 3 ft, ₹25 per sq ft, "
                "4 banners")
    assert out["area_sq_ft"] == 18.0
    assert out["per_banner"] == 450.0
    assert out["total"] == 1800.0
    one = _tool("flex_banner",
                "flex banner 10 ft x 4 ft, ₹30 per sq ft")
    assert one["total"] == 1200.0
    assert one["banners"] == 1
    _refused("flex_banner",
             "flex banner 600 ft x 3 ft, ₹25 per sq ft")
    _refused("flex_banner", "flex banner 6 ft x 3 ft")


def test_nursery_seedling_trays():
    out = _tool("nursery_trays",
                "nursery 1000 seedlings, 98 cells a tray, "
                "extra 10%, tray ₹60")
    assert out["to_sow"] == 1100
    assert out["trays"] == 12
    assert out["cells"] == 1176
    assert out["spare_cells"] == 76
    assert out["total"] == 720.0
    plain = _tool("nursery_trays",
                  "nursery 500 seedlings, 50 cells a tray")
    assert plain["trays"] == 10
    assert plain["total"] is None
    _refused("nursery_trays",
             "nursery 1000 seedlings, 5000 cells a tray")
    _refused("nursery_trays",
             "nursery 1000 seedlings, 98 cells a tray, extra 200%")
    _refused("nursery_trays", "nursery seedlings")


def test_screen_printing_shirts():
    out = _tool("screen_printing",
                "screen printing 100 shirts, ₹80 a shirt, "
                "screen ₹500")
    assert out["printing_cost"] == 8000.0
    assert out["total"] == 8500.0
    assert out["per_shirt"] == 85.0
    plain = _tool("screen_printing",
                  "screen printing 50 shirts, ₹90 a shirt")
    assert plain["total"] == 4500.0
    assert plain["screen_cost"] is None
    assert plain["per_shirt"] == 90.0
    _refused("screen_printing",
             "screen printing 0 shirts, ₹80 a shirt")
    _refused("screen_printing", "screen printing shirts")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("water_can", "water can 20 litres at ₹40, 15 cans a month"),
        ("meter_units", "meter reading 12345 to 12595, ₹7 per unit"),
        ("mandi_sale", "mandi sale ₹50000, commission 2%"),
        ("flower_garland", "garland 12 garlands, 80 flowers each"),
        ("bead_necklace", "bead necklace 45 cm long, bead 8 mm"),
        ("flex_banner", "flex banner 6 ft x 3 ft, ₹25 per sq ft"),
        ("nursery_trays", "nursery 1000 seedlings, 98 cells a tray"),
        ("screen_printing",
         "screen printing 100 shirts, ₹80 a shirt"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "water_can",
              "text": "water can 20 litres at ₹40, 15 cans a month"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("water can", "meter", "mandi", "garland",
                 "bead necklace", "flex banner", "nursery",
                 "screen printing"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Water can", "Meter units", "Mandi sale",
                  "Flower garland", "Bead necklace", "Flex banner",
                  "Nursery trays", "Screen printing"):
        assert label in life
