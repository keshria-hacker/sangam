"""Phase 39 P39-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched everyday.py, life.js and
feature_tools.py for laundry/dhobi, generator, chairs hire,
crochet blanket squares, pickle jars, tractor, flour mill/chakki
and borewell — all zero hits; nearest neighbours kept distinct:
fuel is vehicle mileage, knitting is gauge stitches/rows,
yarn_balls is pattern length, catering is plates, field is
seed/fertiliser per acre, grain_sale is selling grain — none
rebuilt): laundry wash-plus-iron bill, generator diesel for a
run, tent chairs/tables hire by the day, crochet blanket
squares and yarn balls, pickle jar packing and sale value,
tractor hire by hour or acre, flour-mill grinding with entered
loss, and borewell drilling plus casing. All local,
deterministic, stateless, no AI, no new route/tool/table.
Every rate/price/loss is the user's own entered number; Sangam
refuses plainly instead of inventing one, and a missing price
never fakes a total. Password maker stays out of the agent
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


def _client(tmp_path, monkeypatch, name="p39cre.db"):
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


def _auth(client, username="p39cre_user"):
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


def test_laundry_wash_plus_iron():
    out = _tool("laundry_bill",
                "laundry 5 kg at ₹60 per kg, iron 20 clothes "
                "at ₹10 each")
    assert out["wash_cost"] == 300.0
    assert out["iron_cost"] == 200.0
    assert out["total"] == 500.0
    assert out["wash_cost"] + out["iron_cost"] == out["total"]
    wash_only = _tool("laundry_bill", "laundry 3.5 kg at ₹70 per kg")
    assert wash_only["total"] == 245.0
    assert wash_only["iron_cost"] is None
    _refused("laundry_bill", "laundry 0 kg at ₹60 per kg")
    _refused("laundry_bill",
             "laundry 5 kg at ₹60 per kg, iron 0 clothes at ₹10 each")
    _refused("laundry_bill", "laundry 5 kg, iron 20 clothes")


def test_generator_diesel_for_a_run():
    out = _tool("generator_fuel",
                "generator 2 litres an hour, run 6 hours, "
                "diesel ₹95 per litre, tank 15 litres")
    assert out["litres"] == 12.0
    assert out["total"] == 1140.0
    assert out["tankfuls"] == 1
    assert out["hours_a_tank"] == 7.5
    plain = _tool("generator_fuel",
                  "generator 1.5 litres an hour, run 10 hours, "
                  "diesel ₹92.50 per litre")
    assert plain["litres"] == 15.0
    assert plain["total"] == 1387.5
    assert plain["tankfuls"] is None
    _refused("generator_fuel",
             "generator 50 litres an hour, run 6 hours, "
             "diesel ₹95 per litre")
    _refused("generator_fuel", "generator run 6 hours")


def test_tent_chairs_tables_hire():
    out = _tool("tent_hire",
                "tent hire 200 chairs at ₹15 each, 20 tables "
                "at ₹100 each, 2 days")
    assert out["chairs_cost"] == 3000.0
    assert out["tables_cost"] == 2000.0
    assert out["per_day"] == 5000.0
    assert out["total"] == 10000.0
    one_day = _tool("tent_hire", "tent hire 50 chairs at ₹20 each")
    assert one_day["total"] == 1000.0
    assert one_day["tables_cost"] is None
    assert one_day["days"] == 1
    _refused("tent_hire", "tent hire 0 chairs at ₹15 each")
    _refused("tent_hire",
             "tent hire 200 chairs at ₹15 each, 400 days")
    _refused("tent_hire", "tent hire chairs and tables")


def test_crochet_blanket_squares_and_yarn():
    out = _tool("crochet_blanket",
                "crochet blanket 10 squares wide, 12 squares "
                "long, 15 g yarn a square, ball 100 g at ₹120")
    assert out["squares"] == 120
    assert out["yarn_grams"] == 1800.0
    assert out["balls"] == 18
    assert out["total"] == 2160.0
    assert out["spare_grams"] == 0.0
    plain = _tool("crochet_blanket",
                  "crochet blanket 8 squares wide, 10 squares "
                  "long, 12 g yarn a square")
    assert plain["squares"] == 80
    assert plain["yarn_grams"] == 960.0
    assert plain["balls"] is None
    assert plain["total"] is None
    _refused("crochet_blanket",
             "crochet blanket 10 squares wide, 12 squares "
             "long, 900 g yarn a square")
    _refused("crochet_blanket", "crochet blanket 10 by 12")


def test_pickle_jars_and_sale_value():
    out = _tool("pickle_jars",
                "pickle 5 kg ready, 250 g a jar, sell ₹150 a jar")
    assert out["jars"] == 20
    assert out["last_jar_grams"] == 250.0
    assert out["sale_value"] == 3000.0
    part = _tool("pickle_jars", "pickle 5.2 kg ready, 250 g a jar")
    assert part["jars"] == 21
    assert part["last_jar_grams"] == 200.0
    assert part["sale_value"] is None
    _refused("pickle_jars", "pickle 5 kg ready, 0 g a jar")
    _refused("pickle_jars", "pickle 5 kg ready, 6000 g a jar")
    _refused("pickle_jars", "pickle mango 5 kg")


def test_tractor_hire_by_hour_or_acre():
    out = _tool("tractor_hire",
                "tractor 5 acres, 1.5 hours an acre, ₹900 an hour")
    assert out["hours"] == 7.5
    assert out["total"] == 6750.0
    by_acre = _tool("tractor_hire", "tractor 5 acres at ₹2500 an acre")
    assert by_acre["total"] == 12500.0
    assert by_acre["hours"] is None
    _refused("tractor_hire",
             "tractor 5 acres, 30 hours an acre, ₹900 an hour")
    _refused("tractor_hire", "tractor 5 acres")


def test_flour_mill_grinding_with_loss():
    out = _tool("flour_mill",
                "flour mill 50 kg wheat, grinding ₹4 per kg, "
                "loss 2%")
    assert out["flour_kg"] == 49.0
    assert out["total"] == 200.0
    assert out["per_kg_flour"] == 4.08
    plain = _tool("flour_mill", "chakki 20 kg wheat, grinding ₹5 per kg")
    assert plain["flour_kg"] == 20.0
    assert plain["total"] == 100.0
    _refused("flour_mill",
             "flour mill 50 kg wheat, grinding ₹4 per kg, "
             "loss 80%")
    _refused("flour_mill", "flour mill 50 kg wheat")


def test_borewell_drilling_and_casing():
    out = _tool("borewell_cost",
                "borewell 300 feet at ₹90 per foot, casing "
                "100 feet at ₹250 per foot")
    assert out["drilling_cost"] == 27000.0
    assert out["casing_cost"] == 25000.0
    assert out["total"] == 52000.0
    plain = _tool("borewell_cost", "borewell 250 feet at ₹85 per foot")
    assert plain["total"] == 21250.0
    assert plain["casing_cost"] is None
    _refused("borewell_cost",
             "borewell 300 feet at ₹90 per foot, casing "
             "400 feet at ₹250 per foot")
    _refused("borewell_cost", "borewell 0 feet at ₹90 per foot")
    _refused("borewell_cost", "borewell deep at ₹90 per foot")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("laundry_bill", "laundry 5 kg at ₹60 per kg"),
        ("generator_fuel",
         "generator 2 litres an hour, run 6 hours, "
         "diesel ₹95 per litre"),
        ("tent_hire", "tent hire 200 chairs at ₹15 each"),
        ("crochet_blanket",
         "crochet blanket 10 squares wide, 12 squares long, "
         "15 g yarn a square"),
        ("pickle_jars", "pickle 5 kg ready, 250 g a jar"),
        ("tractor_hire",
         "tractor 5 acres, 1.5 hours an acre, ₹900 an hour"),
        ("flour_mill",
         "flour mill 50 kg wheat, grinding ₹4 per kg"),
        ("borewell_cost", "borewell 300 feet at ₹90 per foot"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "borewell_cost",
              "text": "borewell 300 feet at ₹90 per foot"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("laundry", "generator", "tent", "crochet",
                 "pickle", "tractor", "flour mill", "borewell"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Laundry bill", "Generator fuel", "Tent hire",
                  "Crochet blanket", "Pickle jars", "Tractor hire",
                  "Flour mill", "Borewell cost"):
        assert label in life
