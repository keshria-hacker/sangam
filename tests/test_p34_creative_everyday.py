"""Phase 34 P34-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend everyday.py +
frontend life.js and the wider backend/frontend for gold karat /
making charge, daily wage / overtime, printing / photocopy cost,
milk bill, plywood sheet cutting, yarn balls, pump fill time and
bus pass): gold price by karat, daily-wage pay with overtime and
advance, printing cost with copies and binding, monthly milk
bill, sheet cutting into pieces, yarn balls needed, pump fill
time/energy, and bus pass vs tickets. All local, deterministic,
stateless, no AI, no new route/tool/table. Every rate/price is
the user's own entered number; Sangam refuses plainly instead of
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


def _client(tmp_path, monkeypatch, name="p34cre.db"):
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


def _auth(client, username="p34cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_gold_price_by_karat():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "gold_price",
        "gold 10 g, 22 karat, ₹7,000 per gram, making 12%, tax 3%")
    # Metal 10 x 7000 x 22/24 = 64,166.67; making 12% = 7,700;
    # tax 3% of 71,866.67 = 2,156; parts add to the total.
    assert got["metal_value"] == 64166.67
    assert got["making_charge"] == 7700
    assert got["tax"] == 2156
    assert got["total"] == 74022.67
    assert "no live" in got["note"].lower() or \
        "entered" in got["note"].lower()

    bare = text_tool(
        "gold_price", "gold 5 g, 24 karat, ₹7000 per gram")
    assert bare["metal_value"] == 35000
    assert bare["making_charge"] is None
    assert bare["total"] == 35000

    for bad in ("gold 10 g, 22 karat",
                "gold 0 g, 22 karat, ₹7000 per gram",
                "gold 10 g, 25 karat, ₹7000 per gram",
                "gold 10 g, 0 karat, ₹7000 per gram",
                "gold 10 g, 22 karat, ₹0 per gram",
                "gold 10 g, 22 karat, ₹7000 per gram, making 150%",
                # Tax before making is out of the stated order.
                "gold 10 g, 22 karat, ₹7000 per gram, tax 3%, "
                "making 12%"):
        with pytest.raises(EverydayError):
            text_tool("gold_price", bad)


def test_daily_wage_with_overtime_and_advance():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "daily_wage",
        "wage ₹600 a day, 26 days, overtime 10 hours at ₹100 "
        "an hour, advance ₹2,000")
    # 26 x 600 = 15,600; overtime 1,000; less advance = 14,600.
    assert got["base_pay"] == 15600
    assert got["overtime_pay"] == 1000
    assert got["advance"] == 2000
    assert got["net_pay"] == 14600
    assert "minimum wage" in got["note"].lower() or \
        "not included" in got["note"].lower()

    bare = text_tool("daily_wage", "wage ₹500 a day, 20 days")
    assert bare["net_pay"] == 10000
    assert bare["overtime_pay"] is None

    for bad in ("wage ₹600 a day",
                "wage ₹0 a day, 26 days",
                "wage ₹600 a day, 0 days",
                "wage ₹600 a day, 32 days",
                "wage ₹600 a day, 26 days, overtime 10 hours",
                # Advance more than was earned.
                "wage ₹600 a day, 10 days, advance ₹9000"):
        with pytest.raises(EverydayError):
            text_tool("daily_wage", bad)


def test_printing_cost_copies_and_binding():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "printing_cost",
        "print 120 pages, 2 copies, ₹3 a page, binding ₹50 a copy")
    # 240 printed pages x 3 = 720; binding 2 x 50 = 100.
    assert got["printed_pages"] == 240
    assert got["printing_charge"] == 720
    assert got["binding_charge"] == 100
    assert got["total"] == 820
    assert "side" in got["note"].lower()

    bare = text_tool("printing_cost", "print 50 pages, ₹2 a page")
    assert bare["copies"] == 1
    assert bare["binding_charge"] is None
    assert bare["total"] == 100

    for bad in ("print 120 pages",
                "print 0 pages, ₹3 a page",
                "print 120 pages, 0 copies, ₹3 a page",
                "print 120 pages, ₹0 a page",
                "print 120 pages, ₹3 a page, binding ₹0 a copy"):
        with pytest.raises(EverydayError):
            text_tool("printing_cost", bad)


def test_milk_bill_month():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "milk_bill",
        "milk 1.5 litres a day, ₹62 per litre, 30 days, "
        "missed 2 days")
    # 28 days taken x 1.5 litres x 62 = 2,604.
    assert got["days_taken"] == 28
    assert got["total_litres"] == 42
    assert got["total"] == 2604

    ml = text_tool(
        "milk_bill", "milk 500 ml a day, ₹60 per litre, 30 days")
    assert ml["total_litres"] == 15
    assert ml["total"] == 900
    assert ml["missed_days"] is None

    for bad in ("milk 1.5 litres a day, 30 days",
                "milk 0 litres a day, ₹62 per litre, 30 days",
                "milk 1.5 litres a day, ₹0 per litre, 30 days",
                "milk 1.5 litres a day, ₹62 per litre, 0 days",
                "milk 1.5 litres a day, ₹62 per litre, 30 days, "
                "missed 31 days"):
        with pytest.raises(EverydayError):
            text_tool("milk_bill", bad)


def test_sheet_cut_into_pieces():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "sheet_cut",
        "sheet 8 ft x 4 ft, pieces 2 ft x 1.5 ft, need 10 "
        "pieces, ₹2,400 a sheet")
    # Turned pieces fit 5 x 2 = 10 a sheet, so one sheet.
    assert got["pieces_per_sheet"] == 10
    assert got["sheets"] == 1
    assert got["spare_pieces"] == 0
    assert got["cost"] == 2400
    assert "blade" in got["note"].lower() or \
        "kerf" in got["note"].lower()

    # Keeping the grain direction forbids turning pieces:
    # 4 x 2 = 8 a sheet, so 10 pieces need two sheets.
    grain = text_tool(
        "sheet_cut",
        "sheet 8 ft x 4 ft, pieces 2 ft x 1.5 ft, need 10 "
        "pieces, keep grain direction")
    assert grain["pieces_per_sheet"] == 8
    assert grain["sheets"] == 2
    assert grain["spare_pieces"] == 6
    assert grain["cost"] is None

    for bad in ("sheet 8 ft x 4 ft, pieces 2 ft x 1.5 ft",
                "sheet 0 ft x 4 ft, pieces 2 ft x 1.5 ft, "
                "need 10 pieces",
                # A piece bigger than the sheet either way.
                "sheet 8 ft x 4 ft, pieces 9 ft x 5 ft, "
                "need 1 pieces",
                "sheet 8 ft x 4 ft, pieces 2 ft x 1.5 ft, "
                "need 0 pieces",
                "sheet 8 ft x 4 ft, pieces 2 ft x 1.5 ft, "
                "need 10 pieces, ₹0 a sheet"):
        with pytest.raises(EverydayError):
            text_tool("sheet_cut", bad)


def test_yarn_balls_needed():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "yarn_balls",
        "yarn need 850 m, 120 m a ball, ₹90 a ball")
    # 850 / 120 = 7.08, so 8 balls = 960 m, 110 m left.
    assert got["balls"] == 8
    assert got["total_metres"] == 960
    assert got["left_metres"] == 110
    assert got["cost"] == 720
    assert "dye" in got["note"].lower()

    exact = text_tool("yarn_balls", "yarn need 240 m, 120 m a ball")
    assert exact["balls"] == 2
    assert exact["left_metres"] == 0
    assert exact["cost"] is None

    for bad in ("yarn need 850 m",
                "yarn need 0 m, 120 m a ball",
                "yarn need 850 m, 0 m a ball",
                "yarn need 850 m, 120 m a ball, ₹0 a ball"):
        with pytest.raises(EverydayError):
            text_tool("yarn_balls", bad)


def test_pump_fill_time_and_energy():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "pump_fill",
        "pump 20 litres a minute, tank 1000 litres, from 25% "
        "to 100%, 750 W, ₹7 per unit")
    # 750 litres at 20 a minute = 37.5 minutes; 0.75 kW for
    # 0.625 hours = 0.46875 units, costing 3.28 at 7 a unit.
    assert got["litres_to_fill"] == 750
    assert got["minutes"] == 37.5
    assert got["units"] == 0.47
    assert got["cost"] == 3.28
    assert "head" in got["note"].lower() or \
        "height" in got["note"].lower()

    bare = text_tool(
        "pump_fill",
        "pump 20 litres a minute, tank 1000 litres, from 25% "
        "to 100%")
    assert bare["minutes"] == 37.5
    assert bare["units"] is None
    assert bare["cost"] is None

    for bad in ("pump 20 litres a minute, tank 1000 litres",
                "pump 0 litres a minute, tank 1000 litres, "
                "from 25% to 100%",
                "pump 20 litres a minute, tank 0 litres, "
                "from 25% to 100%",
                "pump 20 litres a minute, tank 1000 litres, "
                "from 100% to 25%",
                "pump 20 litres a minute, tank 1000 litres, "
                "from 25% to 120%",
                # A price with no watts cannot give a cost.
                "pump 20 litres a minute, tank 1000 litres, "
                "from 25% to 100%, ₹7 per unit"):
        with pytest.raises(EverydayError):
            text_tool("pump_fill", bad)


def test_bus_pass_vs_tickets():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "bus_pass",
        "bus ₹30 a trip, 2 trips a day, 22 days, pass ₹900")
    # 44 trips x 30 = 1,320 in tickets; pass saves 420 and
    # pays for itself at 30 trips.
    assert got["trips"] == 44
    assert got["ticket_total"] == 1320
    assert got["saving_with_pass"] == 420
    assert got["break_even_trips"] == 30
    assert got["cheaper"] == "pass"
    assert "validity" in got["note"].lower() or \
        "operator" in got["note"].lower()

    dear = text_tool(
        "bus_pass",
        "bus ₹30 a trip, 2 trips a day, 22 days, pass ₹1500")
    assert dear["saving_with_pass"] == -180
    assert dear["cheaper"] == "tickets"

    for bad in ("bus ₹30 a trip, 2 trips a day, 22 days",
                "bus ₹0 a trip, 2 trips a day, 22 days, pass ₹900",
                "bus ₹30 a trip, 0 trips a day, 22 days, pass ₹900",
                "bus ₹30 a trip, 2 trips a day, 0 days, pass ₹900",
                "bus ₹30 a trip, 2 trips a day, 22 days, pass ₹0"):
        with pytest.raises(EverydayError):
            text_tool("bus_pass", bad)


def test_routes_agent_and_ui_wiring(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("gold_price", "gold 10 g, 22 karat, ₹7000 per gram"),
        ("daily_wage", "wage ₹600 a day, 26 days"),
        ("printing_cost", "print 120 pages, ₹3 a page"),
        ("milk_bill",
         "milk 1.5 litres a day, ₹62 per litre, 30 days"),
        ("sheet_cut",
         "sheet 8 ft x 4 ft, pieces 2 ft x 1.5 ft, need 10 pieces"),
        ("yarn_balls", "yarn need 850 m, 120 m a ball"),
        ("pump_fill",
         "pump 20 litres a minute, tank 1000 litres, from 25% "
         "to 100%"),
        ("bus_pass",
         "bus ₹30 a trip, 2 trips a day, 22 days, pass ₹900"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "gold_price",
              "text": "gold 10 g, 22 karat, ₹7000 per gram"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("gold", "wage", "printing", "milk", "sheet",
                 "yarn", "pump", "bus pass"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Gold price", "Daily wage", "Printing cost",
                  "Milk bill", "Sheet cutting", "Yarn balls",
                  "Pump fill time", "Bus pass"):
        assert label in life
