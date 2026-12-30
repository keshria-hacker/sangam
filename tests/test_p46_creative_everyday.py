"""Phase 46 P46-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched everyday.py, life.js and
feature_tools.py for bamboo, scrap/raddi, utensil, kulfi,
mushroom, sapling, purifier and umbrella — all zero hits in all
three files). Nearest neighbours kept distinct: broom_batch/
jute_bags make goods from a weight/length (not baskets from
poles), newspaper_bill is a subscription (not scrap sold by
weight), steel_rod is construction rod weight (not utensils
bought by weight), idli_plates/chai_cups are batter/milk
servings (not kulfi from mix), nursery_trays/seed_packets are
trays/seeds (not mushroom bags at an entered harvest),
garden is a bed (not saplings with guards at an entered
survive rate), filter_candle is a gravity candle over years
(not purifier service visits and filters), shop is generic
margin/break-even (not umbrella stock less damaged pieces) —
none rebuilt: bamboo baskets, a scrap (raddi) sale, steel
utensils by weight, a kulfi batch, mushroom bags, a sapling
plantation, purifier service and umbrella stock. All local,
deterministic, stateless, no AI, no new route/tool/table.
Every rate/price/count/percent is the user's own entered
number; Sangam has no live scrap, steel, mushroom, sapling,
service or umbrella rate and refuses plainly instead of
inventing one, and a missing price never fakes a total.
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


def _client(tmp_path, monkeypatch, name="p46cre.db"):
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


def _auth(client, username="p46cre_user"):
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


def test_bamboo_baskets_from_poles():
    out = _tool("bamboo_baskets",
                "bamboo baskets 20 poles, 2 baskets a pole, "
                "sell ₹180 each, cost ₹1500")
    assert out["baskets"] == 40
    assert out["sale_value"] == 7200.0
    assert out["margin"] == 5700.0
    plain = _tool("bamboo_baskets",
                  "bamboo baskets 7 poles, 3 baskets a pole")
    assert plain["baskets"] == 21
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("bamboo_baskets",
             "bamboo baskets 0 poles, 2 baskets a pole")
    _refused("bamboo_baskets",
             "bamboo baskets 20 poles, 99 baskets a pole")
    _refused("bamboo_baskets", "bamboo baskets poles")


def test_scrap_sale_by_weight():
    out = _tool("scrap_sale",
                "scrap paper 45 kg at ₹14 per kg, "
                "plastic 8 kg at ₹10 per kg, "
                "iron 3 kg at ₹25 per kg")
    assert out["paper_amount"] == 630.0
    assert out["plastic_amount"] == 80.0
    assert out["iron_amount"] == 75.0
    assert out["total"] == 785.0
    plain = _tool("scrap_sale",
                  "scrap paper 12.5 kg at ₹13.33 per kg")
    assert plain["paper_amount"] == 166.63
    assert plain["total"] == 166.63
    assert plain["plastic_amount"] is None
    assert plain["iron_amount"] is None
    _refused("scrap_sale", "scrap paper 0 kg at ₹14 per kg")
    _refused("scrap_sale",
             "scrap paper 999999 kg at ₹14 per kg")
    _refused("scrap_sale", "scrap paper")


def test_steel_utensils_by_weight():
    out = _tool("steel_utensils",
                "steel utensils 12.5 kg at ₹450 per kg, "
                "making ₹800")
    assert out["metal_cost"] == 5625.0
    assert out["total_cost"] == 6425.0
    assert out["cost_per_kg"] == 514.0
    plain = _tool("steel_utensils",
                  "steel utensils 2 kg at ₹333.33 per kg")
    assert plain["total_cost"] == 666.66
    assert plain["making"] is None
    assert plain["cost_per_kg"] == 333.33
    _refused("steel_utensils",
             "steel utensils 0 kg at ₹450 per kg")
    _refused("steel_utensils",
             "steel utensils 99999 kg at ₹450 per kg")
    _refused("steel_utensils", "steel utensils kg")


def test_kulfi_batch_from_mix():
    out = _tool("kulfi_batch",
                "kulfi 4.8 litres mix, 80 ml a kulfi, "
                "sell ₹30 each, cost ₹600")
    assert out["kulfis"] == 60
    assert out["leftover_ml"] == 0.0
    assert out["sale_value"] == 1800.0
    assert out["margin"] == 1200.0
    plain = _tool("kulfi_batch",
                  "kulfi 5 litres mix, 90 ml a kulfi")
    assert plain["kulfis"] == 55
    assert plain["leftover_ml"] == 50.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("kulfi_batch", "kulfi 0.05 litres mix, 80 ml a kulfi")
    _refused("kulfi_batch", "kulfi 5 litres mix, 5000 ml a kulfi")
    _refused("kulfi_batch", "kulfi mix")


def test_mushroom_bags_harvest():
    out = _tool("mushroom_bags",
                "mushroom 40 bags, harvest 2 kg a bag, "
                "sell ₹180 per kg, spoilt 5 kg, cost ₹3600")
    assert out["total_kg"] == 80.0
    assert out["sellable_kg"] == 75.0
    assert out["sale_value"] == 13500.0
    assert out["margin"] == 9900.0
    plain = _tool("mushroom_bags",
                  "mushroom 10 bags, harvest 1.5 kg a bag, "
                  "sell ₹200 per kg")
    assert plain["sellable_kg"] == 15.0
    assert plain["sale_value"] == 3000.0
    assert plain["spoilt_kg"] is None
    assert plain["margin"] is None
    _refused("mushroom_bags",
             "mushroom 10 bags, harvest 1 kg a bag, "
             "sell ₹200 per kg, spoilt 10 kg")
    _refused("mushroom_bags",
             "mushroom 0 bags, harvest 2 kg a bag, "
             "sell ₹180 per kg")
    _refused("mushroom_bags",
             "mushroom 40 bags, harvest 99 kg a bag, "
             "sell ₹180 per kg")
    _refused("mushroom_bags", "mushroom bags")


def test_saplings_guards_survive():
    out = _tool("saplings",
                "saplings 200 saplings at ₹40 each, "
                "guards ₹60 each, survive 80 percent")
    assert out["sapling_cost"] == 8000.0
    assert out["guard_cost"] == 12000.0
    assert out["total_cost"] == 20000.0
    assert out["expected_alive"] == 160.0
    assert out["cost_per_surviving"] == 125.0
    plain = _tool("saplings",
                  "saplings 50 saplings at ₹33.33 each")
    assert plain["total_cost"] == 1666.5
    assert plain["guard_cost"] is None
    assert plain["expected_alive"] is None
    assert plain["cost_per_surviving"] is None
    _refused("saplings",
             "saplings 0 saplings at ₹40 each")
    _refused("saplings",
             "saplings 200 saplings at ₹40 each, "
             "survive 120 percent")
    _refused("saplings",
             "saplings 2 saplings at ₹40 each, "
             "survive 10 percent")
    _refused("saplings", "saplings")


def test_purifier_service_year():
    out = _tool("purifier_service",
                "purifier service 4 visits a year at ₹800 "
                "a visit, filters ₹2400 a year")
    assert out["visit_cost"] == 3200.0
    assert out["total_a_year"] == 5600.0
    assert out["cost_a_month"] == 466.67
    plain = _tool("purifier_service",
                  "purifier service 2 visits a year at "
                  "₹999.99 a visit")
    assert plain["total_a_year"] == 1999.98
    assert plain["cost_a_month"] == 166.67
    assert plain["filters_a_year"] is None
    _refused("purifier_service",
             "purifier service 0 visits a year at ₹800 a visit")
    _refused("purifier_service",
             "purifier service 99 visits a year at ₹800 a visit")
    _refused("purifier_service", "purifier service")


def test_umbrella_stock_less_damaged():
    out = _tool("umbrella_stock",
                "umbrellas 50 umbrellas, cost ₹220 each, "
                "sell ₹350 each, damaged 3")
    assert out["sellable"] == 47
    assert out["total_cost"] == 11000.0
    assert out["sale_value"] == 16450.0
    assert out["margin"] == 5450.0
    plain = _tool("umbrella_stock",
                  "umbrellas 10 umbrellas, cost ₹100 each, "
                  "sell ₹150 each")
    assert plain["sellable"] == 10
    assert plain["margin"] == 500.0
    assert plain["damaged"] is None
    _refused("umbrella_stock",
             "umbrellas 10 umbrellas, cost ₹100 each, "
             "sell ₹150 each, damaged 10")
    _refused("umbrella_stock",
             "umbrellas 0 umbrellas, cost ₹220 each, "
             "sell ₹350 each")
    _refused("umbrella_stock", "umbrellas")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("bamboo_baskets",
         "bamboo baskets 20 poles, 2 baskets a pole"),
        ("scrap_sale", "scrap paper 45 kg at ₹14 per kg"),
        ("steel_utensils",
         "steel utensils 12.5 kg at ₹450 per kg"),
        ("kulfi_batch", "kulfi 4.8 litres mix, 80 ml a kulfi"),
        ("mushroom_bags",
         "mushroom 40 bags, harvest 2 kg a bag, "
         "sell ₹180 per kg"),
        ("saplings",
         "saplings 200 saplings at ₹40 each"),
        ("purifier_service",
         "purifier service 4 visits a year at ₹800 a visit"),
        ("umbrella_stock",
         "umbrellas 50 umbrellas, cost ₹220 each, "
         "sell ₹350 each"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "bamboo_baskets",
              "text": "bamboo baskets 20 poles, "
                      "2 baskets a pole"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("bamboo basket", "scrap", "steel utensil",
                 "kulfi", "mushroom", "sapling",
                 "purifier service", "umbrella"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Bamboo baskets", "Scrap sale",
                  "Steel utensils", "Kulfi batch",
                  "Mushroom bags", "Sapling plantation",
                  "Purifier service", "Umbrella stock"):
        assert label in life
