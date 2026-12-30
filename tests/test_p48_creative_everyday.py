"""Phase 48 P48-CREATIVE-EVERYDAY — everyday depth, no AI.

Verified absent before adding (searched everyday.py,
life.js and feature_tools.py for jaggery, cashew,
rubber, tea plucking, fish pond, coir, turmeric and
goat — all zero hits in all three files). Nearest
neighbours kept distinct: sugarcane_juice is juice
glasses (not cane boiled to jaggery at an entered
out-turn), coconut_sale sells whole nuts (not cashew
kernels from raw nuts), flower_garland strings
flowers (not tea leaf plucked a worker a day),
mushroom_bags are a harvest a bag (not fish survived
in a pond), jute_bags are bags from fibre (not coir
rope metres a kilo), masala_packets pack bought
spice (not fresh turmeric dried down), milk_packets
buy packets (not goat milk a goat a day), dung_cakes
are fuel cakes (not rubber latex a tree a month) —
none rebuilt: jaggery making, cashew kernels, rubber
tapping, tea plucking, fish pond, coir rope,
turmeric drying and goat milk. All local,
deterministic, stateless, no AI, no new
route/tool/table. Every yield, price, rate and count
is the user's own entered number; Sangam has no live
jaggery, cashew, rubber, tea, fish, coir, turmeric
or goat-milk rate and refuses plainly instead of
inventing one, and a missing price never fakes a
total. Password maker stays out of the agent tool.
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


def _client(tmp_path, monkeypatch, name="p48cre.db"):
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


def _auth(client, username="p48cre_user"):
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


def test_jaggery_from_cane():
    out = _tool("jaggery_making",
                "jaggery 10 tonne cane, 100 kg jaggery "
                "per tonne, sell ₹60 per kg, cost ₹45000")
    assert out["jaggery_kg"] == 1000.0
    assert out["sale_value"] == 60000.0
    assert out["margin"] == 15000.0
    plain = _tool("jaggery_making",
                  "jaggery 2.5 tonne cane, 95 kg jaggery "
                  "per tonne")
    assert plain["jaggery_kg"] == 237.5
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("jaggery_making",
             "jaggery 0 tonne cane, 100 kg jaggery "
             "per tonne")
    _refused("jaggery_making",
             "jaggery 10 tonne cane, 1001 kg jaggery "
             "per tonne")
    _refused("jaggery_making", "jaggery cane")


def test_cashew_kernels_from_raw_nuts():
    out = _tool("cashew_kernels",
                "cashew 500 kg raw nuts, 24 kg kernel "
                "per 100 kg, sell ₹700 per kg, "
                "cost ₹90000")
    assert out["kernel_kg"] == 120.0
    assert out["sale_value"] == 84000.0
    assert out["margin"] == -6000.0
    assert "short" in out["output"]
    plain = _tool("cashew_kernels",
                  "cashew 250 kg raw nuts, 22.5 kg "
                  "kernel per 100 kg")
    assert plain["kernel_kg"] == 56.25
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("cashew_kernels",
             "cashew 0 kg raw nuts, 24 kg kernel "
             "per 100 kg")
    _refused("cashew_kernels",
             "cashew 500 kg raw nuts, 101 kg kernel "
             "per 100 kg")
    _refused("cashew_kernels", "cashew nuts")


def test_rubber_tapping_trees():
    out = _tool("rubber_tapping",
                "rubber 400 trees, 0.4 kg latex a tree "
                "a month, 10 months, sell ₹180 per kg, "
                "cost ₹200000")
    assert out["latex_kg"] == 1600.0
    assert out["sale_value"] == 288000.0
    assert out["margin"] == 88000.0
    plain = _tool("rubber_tapping",
                  "rubber 100 trees, 0.35 kg latex a "
                  "tree a month, 9 months")
    assert plain["latex_kg"] == 315.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("rubber_tapping",
             "rubber 0 trees, 0.4 kg latex a tree "
             "a month, 10 months")
    _refused("rubber_tapping",
             "rubber 400 trees, 0.4 kg latex a tree "
             "a month, 13 months")
    _refused("rubber_tapping", "rubber trees")


def test_tea_plucking_workers():
    out = _tool("tea_plucking",
                "tea plucking 20 workers, 25 kg green "
                "leaf a worker a day, 26 days, "
                "wage ₹350 a worker a day")
    assert out["leaf_kg"] == 13000.0
    assert out["wage_total"] == 182000.0
    assert out["wage_per_kg"] == 14.0
    plain = _tool("tea_plucking",
                  "tea plucking 5 workers, 20.5 kg "
                  "green leaf a worker a day, 10 days")
    assert plain["leaf_kg"] == 1025.0
    assert plain["wage_total"] is None
    assert plain["wage_per_kg"] is None
    _refused("tea_plucking",
             "tea plucking 0 workers, 25 kg green "
             "leaf a worker a day, 26 days")
    _refused("tea_plucking",
             "tea plucking 20 workers, 25 kg green "
             "leaf a worker a day, 367 days")
    _refused("tea_plucking", "tea plucking workers")


def test_fish_pond_survived():
    out = _tool("fish_pond",
                "fish pond 5000 fingerlings, survived "
                "4000 fish, 0.8 kg a fish, "
                "sell ₹200 per kg, cost ₹500000")
    assert out["fish_kg"] == 3200.0
    assert out["sale_value"] == 640000.0
    assert out["margin"] == 140000.0
    plain = _tool("fish_pond",
                  "fish pond 1000 fingerlings, survived "
                  "900 fish, 0.75 kg a fish")
    assert plain["fish_kg"] == 675.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("fish_pond",
             "fish pond 1000 fingerlings, survived "
             "1001 fish, 0.8 kg a fish")
    _refused("fish_pond",
             "fish pond 0 fingerlings, survived "
             "0 fish, 0.8 kg a fish")
    _refused("fish_pond", "fish pond fingerlings")


def test_coir_rope_from_fibre():
    out = _tool("coir_rope",
                "coir rope 100 kg fibre, 12 metres "
                "rope a kg, sell ₹8 per metre, "
                "cost ₹6000")
    assert out["rope_metres"] == 1200.0
    assert out["sale_value"] == 9600.0
    assert out["margin"] == 3600.0
    plain = _tool("coir_rope",
                  "coir rope 33.3 kg fibre, 11.5 "
                  "metres rope a kg")
    assert plain["rope_metres"] == 382.95
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("coir_rope",
             "coir rope 0 kg fibre, 12 metres rope a kg")
    _refused("coir_rope",
             "coir rope 100 kg fibre, 9999 metres "
             "rope a kg")
    _refused("coir_rope", "coir rope fibre")


def test_turmeric_drying_down():
    out = _tool("turmeric_drying",
                "turmeric 20 quintal fresh, 18 kg dry "
                "per quintal, sell ₹150 per kg, "
                "cost ₹40000")
    assert out["dry_kg"] == 360.0
    assert out["sale_value"] == 54000.0
    assert out["margin"] == 14000.0
    plain = _tool("turmeric_drying",
                  "turmeric 10.5 quintal fresh, 17.5 "
                  "kg dry per quintal")
    assert plain["dry_kg"] == 183.75
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("turmeric_drying",
             "turmeric 0 quintal fresh, 18 kg dry "
             "per quintal")
    _refused("turmeric_drying",
             "turmeric 20 quintal fresh, 101 kg dry "
             "per quintal")
    _refused("turmeric_drying", "turmeric fresh")


def test_goat_milk_a_day():
    out = _tool("goat_milk",
                "goat milk 15 goats, 1.2 litre a goat "
                "a day, 30 days, sell ₹60 per litre, "
                "cost ₹20000")
    assert out["milk_litres"] == 540.0
    assert out["sale_value"] == 32400.0
    assert out["margin"] == 12400.0
    plain = _tool("goat_milk",
                  "goat milk 4 goats, 0.9 litre a goat "
                  "a day, 10 days")
    assert plain["milk_litres"] == 36.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("goat_milk",
             "goat milk 0 goats, 1.2 litre a goat "
             "a day, 30 days")
    _refused("goat_milk",
             "goat milk 15 goats, 99 litre a goat "
             "a day, 30 days")
    _refused("goat_milk", "goat milk goats")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("jaggery_making",
         "jaggery 10 tonne cane, 100 kg jaggery "
         "per tonne, sell ₹60 per kg"),
        ("cashew_kernels",
         "cashew 500 kg raw nuts, 24 kg kernel "
         "per 100 kg, sell ₹700 per kg"),
        ("rubber_tapping",
         "rubber 400 trees, 0.4 kg latex a tree "
         "a month, 10 months, sell ₹180 per kg"),
        ("tea_plucking",
         "tea plucking 20 workers, 25 kg green "
         "leaf a worker a day, 26 days, "
         "wage ₹350 a worker a day"),
        ("fish_pond",
         "fish pond 5000 fingerlings, survived "
         "4000 fish, 0.8 kg a fish, "
         "sell ₹200 per kg"),
        ("coir_rope",
         "coir rope 100 kg fibre, 12 metres rope "
         "a kg, sell ₹8 per metre"),
        ("turmeric_drying",
         "turmeric 20 quintal fresh, 18 kg dry "
         "per quintal, sell ₹150 per kg"),
        ("goat_milk",
         "goat milk 15 goats, 1.2 litre a goat "
         "a day, 30 days, sell ₹60 per litre"),
    ]
    for action, text in cases:
        resp = client.post("/api/everyday/text", headers=headers,
                           json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    resp = client.post("/api/everyday/text",
                       json={"action": "goat_milk",
                             "text": "goat milk 1 goats, "
                                     "1 litre a goat a day, "
                                     "1 days"})
    assert resp.status_code in (401, 403)
    from backend.tools.feature_tools import FEATURE_TOOLS
    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum, action
    desc = tools["everyday_tool"].description.lower()
    for word in ("jaggery", "cashew", "rubber tapping",
                 "tea plucking", "fish pond", "coir rope",
                 "turmeric", "goat milk"):
        assert word in desc, word
    assert "password" not in enum
    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Jaggery", "Cashew", "Rubber tapping",
                  "Tea plucking", "Fish pond", "Coir rope",
                  "Turmeric", "Goat milk"):
        assert label in life, label
