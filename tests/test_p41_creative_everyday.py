"""Phase 41 P41-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched everyday.py, life.js and
feature_tools.py for egg tray, tuition, coconut, rangoli, mehndi,
agarbatti, diya and sugarcane — all zero hits. Nearest neighbours
kept distinct: poultry_feed is bird feed, fees_instalments splits a
total fee, grain_sale/mandi_sale are crop sale values, candle_batch
is wax jars, pickle_jars packs by jar weight, tailor_cloth is
stitching, catering_plates is plate counts — none rebuilt): egg
trays with broken eggs, tuition classes with missed classes,
coconut sale with spoilt nuts, rangoli powder, mehndi cones,
agarbatti packs, a diya batch, and sugarcane juice glasses. All
local, deterministic, stateless, no AI, no new route/tool/table.
Every rate/price/count is the user's own entered number; Sangam
refuses plainly instead of inventing one, and a missing price
never fakes a total. Password maker stays out of the agent tool.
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


def _client(tmp_path, monkeypatch, name="p41cre.db"):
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


def _auth(client, username="p41cre_user"):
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


def test_egg_trays_with_broken():
    out = _tool("egg_tray",
                "eggs 10 trays, 30 eggs a tray, ₹180 a tray, "
                "broken 12 eggs")
    assert out["eggs_total"] == 300
    assert out["good_eggs"] == 288
    assert out["total_cost"] == 1800.0
    assert out["cost_per_good_egg"] == 6.25
    plain = _tool("egg_tray",
                  "eggs 2 trays, 30 eggs a tray, ₹150 a tray")
    assert plain["total_cost"] == 300.0
    assert plain["cost_per_good_egg"] == 5.0
    assert plain["broken_eggs"] is None
    _refused("egg_tray",
             "eggs 1 tray, 30 eggs a tray, ₹180 a tray, "
             "broken 30 eggs")
    _refused("egg_tray", "eggs 10 trays, 300 eggs a tray, ₹180 a tray")
    _refused("egg_tray", "eggs 10 trays")


def test_tuition_classes_missed():
    out = _tool("tuition_classes",
                "tuition 16 classes a month at ₹500 a class, "
                "missed 2 classes")
    assert out["attended"] == 14
    assert out["full_amount"] == 8000.0
    assert out["payable"] == 7000.0
    assert out["missed_amount"] == 1000.0
    assert out["payable"] + out["missed_amount"] == out["full_amount"]
    plain = _tool("tuition_classes",
                  "tuition 12 classes a month at ₹400 a class")
    assert plain["payable"] == 4800.0
    assert plain["missed"] is None
    _refused("tuition_classes",
             "tuition 16 classes a month at ₹500 a class, "
             "missed 20 classes")
    _refused("tuition_classes", "tuition classes")


def test_coconut_sale_spoilt_and_transport():
    out = _tool("coconut_sale",
                "coconut 500 nuts at ₹18 each, spoilt 20 nuts, "
                "transport ₹1000")
    assert out["sellable"] == 480
    assert out["sale"] == 8640.0
    assert out["net"] == 7640.0
    plain = _tool("coconut_sale", "coconut 100 nuts at ₹15 each")
    assert plain["sale"] == 1500.0
    assert plain["net"] == 1500.0
    assert plain["spoilt"] is None
    _refused("coconut_sale",
             "coconut 100 nuts at ₹15 each, spoilt 100 nuts")
    _refused("coconut_sale",
             "coconut 100 nuts at ₹15 each, transport ₹2000")
    _refused("coconut_sale", "coconut nuts")


def test_rangoli_powder_by_area():
    out = _tool("rangoli_powder",
                "rangoli 3 ft x 3 ft, powder 50 g per sq ft, "
                "colours 5, powder ₹80 per kg")
    assert out["area_sq_ft"] == 9.0
    assert out["powder_g"] == 450.0
    assert out["powder_per_colour_g"] == 90.0
    assert out["total"] == 36.0
    plain = _tool("rangoli_powder",
                  "rangoli 2 ft x 2 ft, powder 40 g per sq ft")
    assert plain["powder_g"] == 160.0
    assert plain["powder_per_colour_g"] is None
    assert plain["total"] is None
    _refused("rangoli_powder",
             "rangoli 300 ft x 3 ft, powder 50 g per sq ft")
    _refused("rangoli_powder",
             "rangoli 3 ft x 3 ft, powder 5000 g per sq ft")
    _refused("rangoli_powder", "rangoli pretty")


def test_mehndi_cones_from_powder():
    out = _tool("mehndi_cones",
                "mehndi 1000 g powder, 30 g a cone, "
                "sell ₹25 a cone")
    assert out["cones"] == 33
    assert out["leftover_g"] == 10.0
    assert out["sale_value"] == 825.0
    plain = _tool("mehndi_cones", "mehndi 500 g powder, 25 g a cone")
    assert plain["cones"] == 20
    assert plain["sale_value"] is None
    _refused("mehndi_cones", "mehndi 20 g powder, 30 g a cone")
    _refused("mehndi_cones", "mehndi powder")


def test_agarbatti_packs():
    out = _tool("agarbatti_packs",
                "agarbatti 1000 sticks, 20 sticks a pack, "
                "sell ₹40 a pack, cost ₹1200")
    assert out["packs"] == 50
    assert out["leftover_sticks"] == 0
    assert out["sale_value"] == 2000.0
    assert out["margin"] == 800.0
    plain = _tool("agarbatti_packs",
                  "agarbatti 105 sticks, 20 sticks a pack")
    assert plain["packs"] == 5
    assert plain["leftover_sticks"] == 5
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("agarbatti_packs", "agarbatti 10 sticks, 20 sticks a pack")
    _refused("agarbatti_packs", "agarbatti sticks")


def test_diya_batch_clay_and_sale():
    out = _tool("diya_batch",
                "diyas 200 diyas, clay 100 g each, "
                "clay ₹20 per kg, sell ₹15 each")
    assert out["clay_kg"] == 20.0
    assert out["clay_cost"] == 400.0
    assert out["sale_value"] == 3000.0
    assert out["margin"] == 2600.0
    plain = _tool("diya_batch", "diyas 50 diyas, clay 80 g each")
    assert plain["clay_kg"] == 4.0
    assert plain["clay_cost"] is None
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("diya_batch", "diyas 200 diyas, clay 9000 g each")
    _refused("diya_batch", "diyas clay")


def test_sugarcane_juice_glasses():
    out = _tool("sugarcane_juice",
                "sugarcane juice 100 glasses, 250 ml a glass, "
                "₹30 a glass, cane ₹2000")
    assert out["juice_litres"] == 25.0
    assert out["sale"] == 3000.0
    assert out["left_after_cane"] == 1000.0
    plain = _tool("sugarcane_juice",
                  "sugarcane juice 40 glasses, 200 ml a glass, "
                  "₹25 a glass")
    assert plain["juice_litres"] == 8.0
    assert plain["sale"] == 1000.0
    assert plain["left_after_cane"] is None
    _refused("sugarcane_juice",
             "sugarcane juice 100 glasses, 5000 ml a glass, "
             "₹30 a glass")
    _refused("sugarcane_juice", "sugarcane juice glasses")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("egg_tray", "eggs 10 trays, 30 eggs a tray, ₹180 a tray"),
        ("tuition_classes",
         "tuition 16 classes a month at ₹500 a class"),
        ("coconut_sale", "coconut 500 nuts at ₹18 each"),
        ("rangoli_powder",
         "rangoli 3 ft x 3 ft, powder 50 g per sq ft"),
        ("mehndi_cones", "mehndi 1000 g powder, 30 g a cone"),
        ("agarbatti_packs",
         "agarbatti 1000 sticks, 20 sticks a pack"),
        ("diya_batch", "diyas 200 diyas, clay 100 g each"),
        ("sugarcane_juice",
         "sugarcane juice 100 glasses, 250 ml a glass, "
         "₹30 a glass"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "egg_tray",
              "text": "eggs 10 trays, 30 eggs a tray, ₹180 a tray"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("egg tray", "tuition", "coconut", "rangoli",
                 "mehndi", "agarbatti", "diya", "sugarcane"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Egg tray", "Tuition classes", "Coconut sale",
                  "Rangoli powder", "Mehndi cones",
                  "Agarbatti packs", "Diya batch",
                  "Sugarcane juice"):
        assert label in life
