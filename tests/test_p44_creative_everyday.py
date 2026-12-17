"""Phase 44 P44-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched everyday.py, life.js and
feature_tools.py for roti/chapati, paneer, dung cake/upla,
handloom/saree, dry fruit — all zero hits in all three; chai,
ration, cooler and atta appear only as substrings or unrelated
words — chain/duration, colour warmer/cooler, code fence — with
no such tool. Nearest neighbours kept distinct: samosa_batch is
dough into samosas, sugarcane_juice is juice glasses, biogas_yield
is gas from dung, jute_bags/tailor_cloth are cloth into bags/
garments, grain_sale is a sale, tank/pump_fill are tank litres and
fill time, masala_packets pack by weight — none rebuilt): a roti
batch from flour, chai cups from milk, paneer from milk at the
entered yield, dung cakes into packs, handloom sarees from cloth,
a ration kit at entered quantities and prices, cooler water and
refills, and dry-fruit boxes. All local, deterministic, stateless,
no AI, no new route/tool/table. Every rate/price/count is the
user's own entered number; Sangam has no live price, yield or
ration entitlement and refuses plainly instead of inventing one,
and a missing price never fakes a total. Password maker stays out
of the agent tool. Counts 729/4/0.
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


def _client(tmp_path, monkeypatch, name="p44cre.db"):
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


def _auth(client, username="p44cre_user"):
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


def test_roti_batch_from_flour():
    out = _tool("roti_batch",
                "roti 5 kg flour, 40 g flour a roti, "
                "sell ₹10 each, cost ₹300")
    assert out["rotis"] == 125
    assert out["leftover_flour_g"] == 0.0
    assert out["sale_value"] == 1250.0
    assert out["margin"] == 950.0
    plain = _tool("roti_batch", "roti 1 kg flour, 60 g flour a roti")
    assert plain["rotis"] == 16
    assert plain["leftover_flour_g"] == 40.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("roti_batch", "roti 0.03 kg flour, 40 g flour a roti")
    _refused("roti_batch", "roti 5 kg flour, 5000 g flour a roti")
    _refused("roti_batch", "roti flour")


def test_chai_cups_from_milk():
    out = _tool("chai_cups",
                "chai 10 litres milk, 100 ml milk a cup, "
                "sell ₹20 a cup, cost ₹900")
    assert out["cups"] == 100
    assert out["leftover_milk_ml"] == 0.0
    assert out["sale_value"] == 2000.0
    assert out["margin"] == 1100.0
    plain = _tool("chai_cups", "chai 1 litres milk, 120 ml milk a cup")
    assert plain["cups"] == 8
    assert plain["leftover_milk_ml"] == 40.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("chai_cups", "chai 0.05 litres milk, 100 ml milk a cup")
    _refused("chai_cups", "chai 10 litres milk, 5000 ml milk a cup")
    _refused("chai_cups", "chai milk")


def test_paneer_batch_from_milk():
    out = _tool("paneer_batch",
                "paneer 20 litres milk, yield 180 g per litre, "
                "sell ₹400 per kg, cost ₹1200")
    assert out["paneer_kg"] == 3.6
    assert out["sale_value"] == 1440.0
    assert out["margin"] == 240.0
    plain = _tool("paneer_batch",
                  "paneer 10 litres milk, yield 150 g per litre")
    assert plain["paneer_kg"] == 1.5
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("paneer_batch",
             "paneer 20 litres milk, yield 2000 g per litre")
    _refused("paneer_batch",
             "paneer 0 litres milk, yield 180 g per litre")
    _refused("paneer_batch", "paneer milk")


def test_dung_cakes_into_packs():
    out = _tool("dung_cakes",
                "dung cakes 50 kg dung, 500 g a cake, "
                "10 cakes a pack, sell ₹100 a pack")
    assert out["cakes"] == 100
    assert out["packs"] == 10
    assert out["leftover_cakes"] == 0
    assert out["leftover_dung_g"] == 0.0
    assert out["sale_value"] == 1000.0
    plain = _tool("dung_cakes",
                  "dung cakes 12 kg dung, 700 g a cake, "
                  "5 cakes a pack")
    assert plain["cakes"] == 17
    assert plain["packs"] == 3
    assert plain["leftover_cakes"] == 2
    assert plain["leftover_dung_g"] == 100.0
    assert plain["sale_value"] is None
    _refused("dung_cakes",
             "dung cakes 1 kg dung, 500 g a cake, 10 cakes a pack")
    _refused("dung_cakes", "dung cakes dung")


def test_handloom_sarees_from_cloth():
    out = _tool("handloom_sarees",
                "handloom 60 metres cloth, 6 metres a saree, "
                "sell ₹2500 each, cost ₹18000")
    assert out["sarees"] == 10
    assert out["leftover_cloth_metres"] == 0.0
    assert out["sale_value"] == 25000.0
    assert out["margin"] == 7000.0
    plain = _tool("handloom_sarees",
                  "handloom 25 metres cloth, 6 metres a saree")
    assert plain["sarees"] == 4
    assert plain["leftover_cloth_metres"] == 1.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("handloom_sarees",
             "handloom 5 metres cloth, 6 metres a saree")
    _refused("handloom_sarees",
             "handloom 60 metres cloth, 60 metres a saree")
    _refused("handloom_sarees", "handloom cloth")


def test_ration_kit_entered_quantities():
    out = _tool("ration_kit",
                "ration 5 people, rice 5 kg a person at "
                "₹3 per kg, wheat 2 kg a person at ₹2 per kg")
    assert out["rice_kg"] == 25.0
    assert out["rice_cost"] == 75.0
    assert out["wheat_kg"] == 10.0
    assert out["wheat_cost"] == 20.0
    assert out["total_cost"] == 95.0
    plain = _tool("ration_kit",
                  "ration 4 people, rice 5 kg a person at "
                  "₹3.50 per kg")
    assert plain["rice_kg"] == 20.0
    assert plain["total_cost"] == 70.0
    assert plain["wheat_kg"] is None
    assert plain["wheat_cost"] is None
    _refused("ration_kit",
             "ration 0 people, rice 5 kg a person at ₹3 per kg")
    _refused("ration_kit",
             "ration 5 people, rice 99 kg a person at ₹3 per kg")
    _refused("ration_kit", "ration people")


def test_cooler_water_refills():
    out = _tool("cooler_water",
                "cooler tank 40 litres, uses 5 litres an hour, "
                "run 12 hours")
    assert out["water_used_litres"] == 60.0
    assert out["tanks_needed"] == 2
    assert out["refills"] == 1
    assert out["leftover_litres"] == 20.0
    assert out["hours_a_tank"] == 8.0
    plain = _tool("cooler_water",
                  "cooler tank 40 litres, uses 4 litres an hour, "
                  "run 5 hours")
    assert plain["water_used_litres"] == 20.0
    assert plain["tanks_needed"] == 1
    assert plain["refills"] == 0
    assert plain["leftover_litres"] == 20.0
    assert plain["hours_a_tank"] == 10.0
    _refused("cooler_water",
             "cooler tank 0 litres, uses 5 litres an hour, "
             "run 8 hours")
    _refused("cooler_water",
             "cooler tank 40 litres, uses 5 litres an hour, "
             "run 9999 hours")
    _refused("cooler_water", "cooler tank")


def test_dry_fruit_boxes():
    out = _tool("dry_fruit_boxes",
                "dry fruit 10 kg, 250 g a box, "
                "sell ₹600 a box, cost ₹4500")
    assert out["boxes"] == 40
    assert out["leftover_g"] == 0.0
    assert out["sale_value"] == 24000.0
    assert out["margin"] == 19500.0
    plain = _tool("dry_fruit_boxes", "dry fruit 1 kg, 300 g a box")
    assert plain["boxes"] == 3
    assert plain["leftover_g"] == 100.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("dry_fruit_boxes", "dry fruit 0.2 kg, 250 g a box")
    _refused("dry_fruit_boxes", "dry fruit 10 kg, 9000 g a box")
    _refused("dry_fruit_boxes", "dry fruit boxes")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("roti_batch", "roti 5 kg flour, 40 g flour a roti"),
        ("chai_cups", "chai 10 litres milk, 100 ml milk a cup"),
        ("paneer_batch",
         "paneer 20 litres milk, yield 180 g per litre"),
        ("dung_cakes",
         "dung cakes 50 kg dung, 500 g a cake, 10 cakes a pack"),
        ("handloom_sarees",
         "handloom 60 metres cloth, 6 metres a saree"),
        ("ration_kit",
         "ration 5 people, rice 5 kg a person at ₹3 per kg"),
        ("cooler_water",
         "cooler tank 40 litres, uses 5 litres an hour, "
         "run 12 hours"),
        ("dry_fruit_boxes", "dry fruit 10 kg, 250 g a box"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "roti_batch",
              "text": "roti 5 kg flour, 40 g flour a roti"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("roti", "chai", "paneer", "dung cake",
                 "handloom", "ration", "cooler", "dry fruit"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Roti batch", "Chai cups", "Paneer batch",
                  "Dung cakes", "Handloom sarees", "Ration kit",
                  "Cooler water", "Dry-fruit boxes"):
        assert label in life
