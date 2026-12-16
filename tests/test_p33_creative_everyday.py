"""Phase 33 P33-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend everyday.py +
frontend life.js and the wider backend/frontend for slab bill /
cgpa / steel rod / plaster / ev charging / recharge validity /
grain quintal sale / dilution mix): slab-wise bill, credit-weighted
CGPA, steel rod weight, plaster cement/sand, EV charging energy/
time/cost, recharge cost a day, grain sale by quintal, and a
parts dilution mix. Quintal existed only as a unit conversion and
plaster only as a bricks note. All local, deterministic, stateless,
no AI, no new route/tool/table. Every rate/price/ratio is the
user's own entered number; Sangam refuses plainly instead of
inventing one. Password maker stays out of the agent tool.
Counts 729/4/0.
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


def _client(tmp_path, monkeypatch, name="p33cre.db"):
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


def _auth(client, username="p33cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_slab_bill_breakdown():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "slab_bill",
        "bill 250 units, slabs 100 at ₹3, next 100 at ₹5, "
        "rest at ₹7, fixed ₹50")
    # 100x3 + 100x5 + 50x7 = 1150 energy, + 50 fixed = 1200.
    assert [s["amount"] for s in got["slabs"]] == [300, 500, 350]
    assert got["energy_charge"] == 1150
    assert got["fixed_charge"] == 50
    assert got["total"] == 1200
    assert "slab" in got["note"].lower()

    # Free first slab and tax on energy+fixed, parts add up.
    free = text_tool(
        "slab_bill",
        "bill 120 units, slabs 100 at ₹0, rest at ₹6.50, "
        "fixed ₹40, tax 5%")
    # Energy 20 x 6.50 = 130; subtotal 170; tax 8.50.
    assert free["energy_charge"] == 130
    assert free["tax"] == 8.5
    assert free["total"] == 178.5

    # Zero units: only the fixed charge remains.
    zero = text_tool(
        "slab_bill", "bill 0 units, slabs rest at ₹7, fixed ₹50")
    assert zero["energy_charge"] == 0
    assert zero["total"] == 50

    for bad in ("bill 250 units",
                # Units run past the slabs with no 'rest' slab.
                "bill 250 units, slabs 100 at ₹3, next 100 at ₹5",
                "bill 250 units, slabs rest at ₹7, next 100 at ₹5",
                "bill -5 units, slabs rest at ₹7",
                "bill 50 units, slabs 0 at ₹3, rest at ₹7",
                "bill 50 units, slabs rest at ₹7, tax 150%"):
        with pytest.raises(EverydayError):
            text_tool("slab_bill", bad)


def test_cgpa_credit_weighted():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "cgpa",
        "cgpa 9 for 4 credits, 8 for 3 credits, 10 for 2 credits")
    # (36 + 24 + 20) / 9 = 80/9 = 8.89.
    assert got["cgpa"] == 8.89
    assert got["total_credits"] == 9
    assert "percent" in got["note"].lower()

    # A failed subject (0 points) still counts its credits.
    failed = text_tool("cgpa", "cgpa 0 for 4 credits, 10 for 4 credits")
    assert failed["cgpa"] == 5

    for bad in ("cgpa 9, 8, 10",
                "cgpa 11 for 4 credits",
                "cgpa 9 for 0 credits",
                "cgpa -1 for 4 credits"):
        with pytest.raises(EverydayError):
            text_tool("cgpa", bad)


def test_steel_rod_weight_and_cost():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "steel_rod",
        "steel rod 12 mm, length 12 m, 10 rods, ₹75 per kg")
    # pi x 0.006^2 x 12 m x 7850 kg/m3 = 10.65 kg a rod.
    assert got["kg_per_rod"] == 10.65
    assert got["total_kg"] == 106.54
    # Cost from the exact weight: 106.5377 x 75 = 7990.33.
    assert got["cost"] == 7990.33
    assert "7850" in got["note"]

    one = text_tool("steel_rod", "steel rod 8 mm, length 12 m")
    assert one["rods"] == 1
    assert one["cost"] is None

    for bad in ("steel rod 12 mm",
                "steel rod 0 mm, length 12 m",
                "steel rod 200 mm, length 12 m",
                "steel rod 12 mm, length 0 m",
                "steel rod 12 mm, length 12 m, 0 rods",
                "steel rod 12 mm, length 12 m, ₹0 per kg"):
        with pytest.raises(EverydayError):
            text_tool("steel_rod", bad)


def test_plaster_cement_and_sand():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "plaster",
        "plaster wall 10 ft x 9 ft, thickness 12 mm, mix 1:4")
    # Area 8.36 m2; wet 0.10 m3; dry x1.33; cement 1/5 of dry
    # = 0.76 bags exact, so 1 bag; sand 4/5 of dry = 0.11 m3.
    assert got["area_square_metres"] == 8.36
    assert got["cement_bags_exact"] == 0.76
    assert got["cement_bags"] == 1
    assert got["sand_cubic_metres"] == 0.11
    assert "1.33" in got["note"]

    both = text_tool(
        "plaster",
        "plaster wall 10 ft x 9 ft, thickness 12 mm, mix 1:4, "
        "both sides")
    assert both["area_square_metres"] == 16.72
    assert both["cement_bags_exact"] == 1.53
    assert both["cement_bags"] == 2

    for bad in ("plaster wall 10 ft x 9 ft",
                "plaster wall 10 ft x 9 ft, thickness 2 mm, mix 1:4",
                "plaster wall 10 ft x 9 ft, thickness 12 mm, mix 2:4",
                "plaster wall 0 ft x 9 ft, thickness 12 mm, mix 1:4"):
        with pytest.raises(EverydayError):
            text_tool("plaster", bad)


def test_ev_charging_energy_time_cost():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "ev_charge",
        "ev battery 40 kWh, from 20% to 80%, charger 7 kW, "
        "efficiency 90%, ₹15 per unit")
    # Into battery 24 kWh; drawn 24/0.9 = 26.67 units;
    # time 26.67/7 = 3.81 hours; cost 26.67 x 15 = 400 exact.
    assert got["energy_to_battery_kwh"] == 24
    assert got["units_drawn"] == 26.67
    assert got["hours"] == 3.81
    assert got["cost"] == 400
    assert "taper" in got["note"].lower() or \
        "slow" in got["note"].lower()

    bare = text_tool("ev_charge", "ev battery 40 kWh, from 20% to 80%")
    assert bare["units_drawn"] == 24
    assert bare["hours"] is None
    assert bare["cost"] is None
    assert "before losses" in bare["output"].lower() or \
        "before losses" in bare["note"].lower()

    for bad in ("ev battery 40 kWh",
                "ev battery 40 kWh, from 80% to 20%",
                "ev battery 40 kWh, from 20% to 120%",
                "ev battery 0 kWh, from 20% to 80%",
                "ev battery 40 kWh, from 20% to 80%, charger 0 kW",
                "ev battery 40 kWh, from 20% to 80%, "
                "efficiency 120%"):
        with pytest.raises(EverydayError):
            text_tool("ev_charge", bad)


def test_recharge_cost_a_day():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("recharge", "recharge ₹299, 28 days, 1.5 GB a day")
    # 299/28 = 10.68 a day; 42 GB total; 299/42 = 7.12 a GB.
    assert got["cost_per_day"] == 10.68
    assert got["total_gb"] == 42
    assert got["cost_per_gb"] == 7.12
    assert "validity" in got["note"].lower()

    total = text_tool("recharge", "recharge ₹199, 28 days, 56 GB total")
    assert total["total_gb"] == 56
    assert total["cost_per_day"] == 7.11

    plain = text_tool("recharge", "recharge ₹479, 84 days")
    assert plain["cost_per_day"] == 5.7
    assert plain["total_gb"] is None

    for bad in ("recharge ₹299",
                "recharge ₹0, 28 days",
                "recharge ₹299, 0 days",
                "recharge ₹299, 28.5 days",
                "recharge ₹299, 28 days, 0 GB a day"):
        with pytest.raises(EverydayError):
            text_tool("recharge", bad)


def test_grain_sale_by_quintal():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "grain_sale",
        "grain 12 quintal 35 kg, ₹2275 per quintal, "
        "deduction 2%, transport ₹500")
    # 1235 kg = 12.35 quintal x 2275 = 28096.25 gross;
    # deduction 561.93 (half-up paise); net parts add up.
    assert got["total_kg"] == 1235
    assert got["gross"] == 28096.25
    assert got["deduction_amount"] == 561.93
    assert got["net"] == 27034.32
    assert "100 kg" in got["note"]

    kg = text_tool("grain_sale", "grain 500 kg, ₹2000 per quintal")
    assert kg["gross"] == 10000
    assert kg["net"] == 10000
    assert kg["deduction_amount"] is None

    for bad in ("grain 12 quintal",
                "grain 0 kg, ₹2000 per quintal",
                "grain 12 quintal 135 kg, ₹2275 per quintal",
                "grain 500 kg, ₹0 per quintal",
                "grain 500 kg, ₹2000 per quintal, deduction 100%",
                # Transport more than the grain is worth.
                "grain 100 kg, ₹2000 per quintal, transport ₹5000"):
        with pytest.raises(EverydayError):
            text_tool("grain_sale", bad)


def test_dilution_mix_parts():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "dilution",
        "mix 1 part concentrate with 9 parts water, make 5 litres")
    assert got["concentrate_litres"] == 0.5
    assert got["water_litres"] == 4.5
    assert "label" in got["note"].lower()

    ml = text_tool(
        "dilution",
        "mix 1 part concentrate with 3 parts water, make 500 ml")
    assert ml["concentrate_litres"] == 0.125
    assert ml["water_litres"] == 0.375
    assert "125" in ml["output"]

    for bad in ("mix 1 part with water",
                "mix 0 part concentrate with 9 parts water, "
                "make 5 litres",
                "mix 1 part concentrate with 9 parts water, "
                "make 0 litres",
                "mix 1 part concentrate with 9 parts water, "
                "make 999999 litres"):
        with pytest.raises(EverydayError):
            text_tool("dilution", bad)


def test_routes_agent_and_ui_wiring(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("slab_bill",
         "bill 250 units, slabs 100 at ₹3, rest at ₹7"),
        ("cgpa", "cgpa 9 for 4 credits, 8 for 3 credits"),
        ("steel_rod", "steel rod 12 mm, length 12 m"),
        ("plaster",
         "plaster wall 10 ft x 9 ft, thickness 12 mm, mix 1:4"),
        ("ev_charge", "ev battery 40 kWh, from 20% to 80%"),
        ("recharge", "recharge ₹299, 28 days, 1.5 GB a day"),
        ("grain_sale", "grain 500 kg, ₹2000 per quintal"),
        ("dilution",
         "mix 1 part concentrate with 9 parts water, make 5 litres"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "cgpa", "text": "cgpa 9 for 4 credits"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("slab", "cgpa", "steel rod", "plaster", "ev ",
                 "recharge", "grain", "dilution"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Slab bill", "CGPA", "Steel rod weight",
                  "Plaster cement", "EV charging",
                  "Recharge cost a day", "Grain sale",
                  "Mix dilution"):
        assert label in life
