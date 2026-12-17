"""Phase 49 P49-OFFICE-EVERYDAY — everyday depth, no AI.

Verified absent before adding (searched everyday.py,
life.js and feature_tools.py for onion, groundnut,
arecanut, cardamom, ginning, buffalo, vanilla and
saffron — all zero hits in all three files). Nearest
neighbours kept distinct: cold_storage rents generic
bags (not onion stored at an entered loss), mustard_oil
presses seed by the kilo (not groundnut pods by the
quintal), coconut_sale sells whole nuts (not arecanut
a tree), turmeric_drying dries rhizomes (not cardamom
capsules), cotton_wicks roll wicks (not seed cotton
ginned to lint), goat_milk and milk_packets are goat
and bought milk (not buffalo milk a buffalo a day),
masala_packets pack bought spice (not vanilla pods
cured down or saffron flowers picked to grams) — none
rebuilt: onion storage, groundnut oil, arecanut
harvest, cardamom drying, cotton ginning, buffalo
milk, vanilla curing and saffron harvest. All local,
deterministic, stateless, no AI, no new
route/tool/table. Every yield, loss, price, rate and
count is the user's own entered number; Sangam has no
live onion, groundnut, arecanut, cardamom, cotton,
buffalo-milk, vanilla or saffron rate and refuses
plainly instead of inventing one, and a missing price
never fakes a total. Password maker stays out of the
agent tool. Counts 729/4/0.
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


def _client(tmp_path, monkeypatch, name="p49cre.db"):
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


def _auth(client, username="p49cre_user"):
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


def test_onion_storage_loss():
    out = _tool("onion_storage",
                "onion storage 50 quintal stored, loss "
                "12 kg per quintal, sell ₹25 per kg, "
                "cost ₹80000")
    assert out["remaining_kg"] == 4400.0
    assert out["sale_value"] == 110000.0
    assert out["margin"] == 30000.0
    plain = _tool("onion_storage",
                  "onion storage 10.5 quintal stored, "
                  "loss 9.5 kg per quintal")
    assert plain["remaining_kg"] == 950.25
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("onion_storage",
             "onion storage 0 quintal stored, loss "
             "12 kg per quintal")
    _refused("onion_storage",
             "onion storage 50 quintal stored, loss "
             "101 kg per quintal")
    _refused("onion_storage", "onion storage quintal")


def test_groundnut_oil_from_pods():
    out = _tool("groundnut_oil",
                "groundnut oil 20 quintal pods, 28 "
                "litre oil per quintal, sell ₹160 per "
                "litre, cost ₹70000")
    assert out["oil_litres"] == 560.0
    assert out["sale_value"] == 89600.0
    assert out["margin"] == 19600.0
    plain = _tool("groundnut_oil",
                  "groundnut oil 7.5 quintal pods, "
                  "26.5 litre oil per quintal")
    assert plain["oil_litres"] == 198.75
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("groundnut_oil",
             "groundnut oil 0 quintal pods, 28 litre "
             "oil per quintal")
    _refused("groundnut_oil",
             "groundnut oil 20 quintal pods, 999 "
             "litre oil per quintal")
    _refused("groundnut_oil", "groundnut oil pods")


def test_arecanut_harvest_trees():
    out = _tool("arecanut_harvest",
                "arecanut 200 trees, 8 kg dry nut a "
                "tree, sell ₹450 per kg, cost ₹500000")
    assert out["nut_kg"] == 1600.0
    assert out["sale_value"] == 720000.0
    assert out["margin"] == 220000.0
    plain = _tool("arecanut_harvest",
                  "arecanut 60 trees, 6.5 kg dry nut "
                  "a tree")
    assert plain["nut_kg"] == 390.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("arecanut_harvest",
             "arecanut 0 trees, 8 kg dry nut a tree")
    _refused("arecanut_harvest",
             "arecanut 200 trees, 999 kg dry nut a tree")
    _refused("arecanut_harvest", "arecanut trees")


def test_cardamom_drying_down():
    out = _tool("cardamom_drying",
                "cardamom 500 kg fresh capsules, 20 "
                "kg dry per 100 kg, sell ₹1800 per "
                "kg, cost ₹120000")
    assert out["dry_kg"] == 100.0
    assert out["sale_value"] == 180000.0
    assert out["margin"] == 60000.0
    plain = _tool("cardamom_drying",
                  "cardamom 333 kg fresh capsules, "
                  "18.5 kg dry per 100 kg")
    assert plain["dry_kg"] == 61.61
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("cardamom_drying",
             "cardamom 0 kg fresh capsules, 20 kg "
             "dry per 100 kg")
    _refused("cardamom_drying",
             "cardamom 500 kg fresh capsules, 101 "
             "kg dry per 100 kg")
    _refused("cardamom_drying", "cardamom capsules")


def test_cotton_ginning_lint():
    out = _tool("cotton_ginning",
                "cotton ginning 100 quintal seed "
                "cotton, 34 kg lint per quintal, "
                "sell ₹160 per kg, cost ₹450000")
    assert out["lint_kg"] == 3400.0
    assert out["sale_value"] == 544000.0
    assert out["margin"] == 94000.0
    plain = _tool("cotton_ginning",
                  "cotton ginning 12.5 quintal seed "
                  "cotton, 33.5 kg lint per quintal")
    assert plain["lint_kg"] == 418.75
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("cotton_ginning",
             "cotton ginning 0 quintal seed cotton, "
             "34 kg lint per quintal")
    _refused("cotton_ginning",
             "cotton ginning 100 quintal seed "
             "cotton, 101 kg lint per quintal")
    _refused("cotton_ginning", "cotton ginning quintal")


def test_buffalo_milk_a_day():
    out = _tool("buffalo_milk",
                "buffalo milk 10 buffaloes, 6 litre "
                "a buffalo a day, 30 days, sell ₹70 "
                "per litre, cost ₹90000")
    assert out["milk_litres"] == 1800.0
    assert out["sale_value"] == 126000.0
    assert out["margin"] == 36000.0
    plain = _tool("buffalo_milk",
                  "buffalo milk 3 buffaloes, 5.5 "
                  "litre a buffalo a day, 10 days")
    assert plain["milk_litres"] == 165.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("buffalo_milk",
             "buffalo milk 0 buffaloes, 6 litre a "
             "buffalo a day, 30 days")
    _refused("buffalo_milk",
             "buffalo milk 10 buffaloes, 99 litre "
             "a buffalo a day, 30 days")
    _refused("buffalo_milk", "buffalo milk buffaloes")


def test_vanilla_curing_down():
    out = _tool("vanilla_curing",
                "vanilla 200 kg green pods, 18 kg "
                "cured per 100 kg, sell ₹25000 per "
                "kg, cost ₹600000")
    assert out["cured_kg"] == 36.0
    assert out["sale_value"] == 900000.0
    assert out["margin"] == 300000.0
    plain = _tool("vanilla_curing",
                  "vanilla 55 kg green pods, 16.5 kg "
                  "cured per 100 kg")
    assert plain["cured_kg"] == 9.08
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("vanilla_curing",
             "vanilla 0 kg green pods, 18 kg cured "
             "per 100 kg")
    _refused("vanilla_curing",
             "vanilla 200 kg green pods, 101 kg "
             "cured per 100 kg")
    _refused("vanilla_curing", "vanilla pods")


def test_saffron_harvest_flowers():
    out = _tool("saffron_harvest",
                "saffron 50000 flowers, 6 gram per "
                "1000 flowers, sell ₹250 per gram, "
                "cost ₹50000")
    assert out["saffron_gram"] == 300.0
    assert out["sale_value"] == 75000.0
    assert out["margin"] == 25000.0
    plain = _tool("saffron_harvest",
                  "saffron 12345 flowers, 5.5 gram "
                  "per 1000 flowers")
    assert plain["saffron_gram"] == 67.9
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("saffron_harvest",
             "saffron 0 flowers, 6 gram per 1000 "
             "flowers")
    _refused("saffron_harvest",
             "saffron 50000 flowers, 9999 gram per "
             "1000 flowers")
    _refused("saffron_harvest", "saffron flowers")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("onion_storage",
         "onion storage 50 quintal stored, loss 12 "
         "kg per quintal, sell ₹25 per kg"),
        ("groundnut_oil",
         "groundnut oil 20 quintal pods, 28 litre "
         "oil per quintal, sell ₹160 per litre"),
        ("arecanut_harvest",
         "arecanut 200 trees, 8 kg dry nut a tree, "
         "sell ₹450 per kg"),
        ("cardamom_drying",
         "cardamom 500 kg fresh capsules, 20 kg "
         "dry per 100 kg, sell ₹1800 per kg"),
        ("cotton_ginning",
         "cotton ginning 100 quintal seed cotton, "
         "34 kg lint per quintal, sell ₹160 per kg"),
        ("buffalo_milk",
         "buffalo milk 10 buffaloes, 6 litre a "
         "buffalo a day, 30 days, sell ₹70 per litre"),
        ("vanilla_curing",
         "vanilla 200 kg green pods, 18 kg cured "
         "per 100 kg, sell ₹25000 per kg"),
        ("saffron_harvest",
         "saffron 50000 flowers, 6 gram per 1000 "
         "flowers, sell ₹250 per gram"),
    ]
    for action, text in cases:
        resp = client.post("/api/everyday/text", headers=headers,
                           json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    resp = client.post("/api/everyday/text",
                       json={"action": "buffalo_milk",
                             "text": "buffalo milk 1 "
                                     "buffaloes, 1 litre a "
                                     "buffalo a day, 1 days"})
    assert resp.status_code in (401, 403)
    from backend.tools.feature_tools import FEATURE_TOOLS
    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum, action
    desc = tools["everyday_tool"].description.lower()
    for word in ("onion storage", "groundnut oil",
                 "arecanut", "cardamom", "cotton ginning",
                 "buffalo milk", "vanilla", "saffron"):
        assert word in desc, word
    assert "password" not in enum
    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Onion storage", "Groundnut oil",
                  "Arecanut", "Cardamom", "Cotton ginning",
                  "Buffalo milk", "Vanilla", "Saffron"):
        assert label in life, label
