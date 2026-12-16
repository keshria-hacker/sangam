"""Phase 38 P38-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend everyday.py for
room-rent day split, maid/cook monthly pro-rata, water tanker,
spray dose per litre, poultry feed, tailor cloth, biogas yield
and chit fund; daily_wage is day-rate pay, split_expense is
who-owes-whom, dilution is parts, fabric is curtains, field is
seed/fertiliser per acre — none rebuilt): room rent split by
days stayed with paise-exact largest-remainder shares, maid/
cook monthly wage less absent days, water tanker count and
cost, spray chemical from the entered label dose, poultry feed
bags and cost, tailor cloth plus stitching, biogas from the
entered yield, and chit-fund instalment/dividend arithmetic.
All local, deterministic, stateless, no AI, no new route/tool/
table. Every rate/price/dose/yield is the user's own entered
number; Sangam refuses plainly instead of inventing one.
Password maker stays out of the agent tool. Counts 729/4/0.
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


def _client(tmp_path, monkeypatch, name="p38cre.db"):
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


def _auth(client, username="p38cre_user"):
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


def test_room_rent_split_by_days_stayed():
    out = _tool("room_rent_split",
                "room rent ₹9000, stayed 30, 20, 10 days")
    assert out["shares"] == [4500.0, 3000.0, 1500.0]
    assert out["person_days"] == 60
    assert "4,500" in out["output"]
    # Paise-exact: shares always add back to the rent.
    odd = _tool("room_rent_split",
                "room rent ₹10000, stayed 1, 1, 1 days")
    assert odd["shares"] == [3333.34, 3333.33, 3333.33]
    assert round(sum(odd["shares"]), 2) == 10000.0
    _refused("room_rent_split", "room rent ₹9000, stayed 30 days")
    _refused("room_rent_split",
             "room rent ₹9000, stayed 30, 400 days")
    _refused("room_rent_split", "room rent 9000, stayed 30, 20 days")


def test_maid_wage_less_absent_days():
    out = _tool("maid_wage",
                "maid ₹4000 a month, 26 working days, "
                "absent 3 days")
    assert out["payable"] == 3538.46
    assert out["deduction"] == 461.54
    assert out["payable"] + out["deduction"] == 4000.0
    full = _tool("maid_wage", "cook ₹6000 a month, 30 working days")
    assert full["payable"] == 6000.0
    assert full["deduction"] == 0.0
    none = _tool("maid_wage",
                 "maid ₹4000 a month, 26 working days, "
                 "absent 26 days")
    assert none["payable"] == 0.0
    _refused("maid_wage",
             "maid ₹4000 a month, 26 working days, absent 27 days")
    _refused("maid_wage", "maid ₹4000 a month, 40 working days")


def test_water_tanker_count_and_cost():
    out = _tool("water_tanker",
                "tanker 5000 litres at ₹800, need 12000 litres")
    assert out["tankers"] == 3
    assert out["delivered_litres"] == 15000.0
    assert out["spare_litres"] == 3000.0
    assert out["total"] == 2400.0
    exact = _tool("water_tanker",
                  "tanker 5000 litres at ₹800, need 10000 litres")
    assert exact["tankers"] == 2
    assert exact["spare_litres"] == 0.0
    _refused("water_tanker",
             "tanker 5000 litres at ₹800, need 0 litres")
    _refused("water_tanker", "tanker 5000 litres, need 12000 litres")


def test_spray_mix_from_entered_dose():
    out = _tool("spray_mix",
                "spray tank 15 litres, dose 2 ml per litre, "
                "spray 200 litres")
    assert out["chemical_amount"] == 400.0
    assert out["chemical_unit"] == "ml"
    assert out["per_tank"] == 30.0
    assert out["tanks"] == 14
    grams = _tool("spray_mix",
                  "spray tank 15 litres, dose 2 g per litre, "
                  "spray 200 litres")
    assert grams["chemical_amount"] == 400.0
    assert grams["chemical_unit"] == "g"
    _refused("spray_mix",
             "spray tank 15 litres, dose 2000 ml per litre, "
             "spray 200 litres")
    _refused("spray_mix", "spray 200 litres at 2 ml per litre")


def test_poultry_feed_bags_and_cost():
    out = _tool("poultry_feed",
                "poultry 500 birds, 110 g feed a bird a day, "
                "30 days, bag 50 kg at ₹1800")
    assert out["feed_kg_a_day"] == 55.0
    assert out["feed_kg"] == 1650.0
    assert out["bags"] == 33
    assert out["total"] == 59400.0
    plain = _tool("poultry_feed",
                  "poultry 100 birds, 100 g feed a bird a day, "
                  "10 days")
    assert plain["feed_kg"] == 100.0
    assert plain["bags"] is None
    assert plain["total"] is None
    _refused("poultry_feed",
             "poultry 500 birds, 2000 g feed a bird a day, 30 days")
    _refused("poultry_feed", "poultry 500 birds, 30 days")


def test_tailor_cloth_and_stitching():
    out = _tool("tailor_cloth",
                "tailor 4 kurtas, 2.5 m cloth each, cloth ₹180 "
                "per metre, stitching ₹600 each")
    assert out["cloth_metres"] == 10.0
    assert out["cloth_cost"] == 1800.0
    assert out["stitching_cost"] == 2400.0
    assert out["total"] == 4200.0
    cloth_only = _tool("tailor_cloth",
                       "tailor 2 blouses, 1 m cloth each")
    assert cloth_only["cloth_metres"] == 2.0
    assert cloth_only["total"] is None
    _refused("tailor_cloth", "tailor 4 kurtas, 25 m cloth each")
    _refused("tailor_cloth", "tailor kurtas, 2.5 m cloth each")


def test_biogas_from_entered_yield():
    out = _tool("biogas_yield",
                "biogas 40 kg dung a day, yield 0.04 cubic metres "
                "per kg, stove 0.45 cubic metres an hour")
    assert out["gas_cubic_metres"] == 1.6
    assert out["stove_hours"] == 3.56
    plain = _tool("biogas_yield",
                  "biogas 40 kg dung a day, yield 0.04 cubic "
                  "metres per kg")
    assert plain["gas_cubic_metres"] == 1.6
    assert plain["stove_hours"] is None
    _refused("biogas_yield",
             "biogas 40 kg dung a day, yield 2 cubic metres per kg")
    _refused("biogas_yield", "biogas 40 kg dung a day")


def test_chit_fund_instalment_and_dividend():
    out = _tool("chit_fund",
                "chit ₹100000, 20 members, auction discount ₹18000")
    assert out["instalment"] == 5000.0
    assert out["winner_receives"] == 82000.0
    assert out["dividend"] == 900.0
    assert out["pay_this_month"] == 4100.0
    _refused("chit_fund",
             "chit ₹100000, 20 members, auction discount ₹100000")
    _refused("chit_fund",
             "chit ₹100000, 1 members, auction discount ₹18000")
    _refused("chit_fund", "chit ₹100000, 20 members")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("room_rent_split",
         "room rent ₹9000, stayed 30, 20, 10 days"),
        ("maid_wage",
         "maid ₹4000 a month, 26 working days, absent 3 days"),
        ("water_tanker",
         "tanker 5000 litres at ₹800, need 12000 litres"),
        ("spray_mix",
         "spray tank 15 litres, dose 2 ml per litre, "
         "spray 200 litres"),
        ("poultry_feed",
         "poultry 500 birds, 110 g feed a bird a day, 30 days"),
        ("tailor_cloth", "tailor 4 kurtas, 2.5 m cloth each"),
        ("biogas_yield",
         "biogas 40 kg dung a day, yield 0.04 cubic metres per kg"),
        ("chit_fund",
         "chit ₹100000, 20 members, auction discount ₹18000"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "chit_fund",
              "text": "chit ₹100000, 20 members, "
                      "auction discount ₹18000"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("room rent", "maid", "tanker", "spray",
                 "poultry", "tailor", "biogas", "chit"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Room rent split", "Maid/cook wage",
                  "Water tanker", "Spray mix", "Poultry feed",
                  "Tailor cloth", "Biogas", "Chit fund"):
        assert label in life
