"""Phase 51 P51-OFFICE-EVERYDAY — everyday depth, no AI.

Verified absent before adding (searched everyday.py,
life.js and feature_tools.py for clove, cocoa, mahua,
duck, spirulina, moringa, chironji and camel — all
zero hits in all three files). Nearest neighbours kept
distinct: cardamom_drying/black_pepper dry or pick
other spice (not clove a tree), cashew_kernels shell
cashew (not cocoa pods to dry beans), tendu_leaves
gather leaf bundles (not mahua flowers by weight),
egg_tray packs bought eggs (not ducks laying),
mushroom_bags grow mushrooms (not spirulina tanks),
turmeric_drying dries turmeric (not moringa leaf to
powder), arecanut_harvest picks nut a tree (not
chironji kernels from fruit), goat_milk/buffalo_milk
milk other animals (not camels) — none rebuilt. All
local, deterministic, stateless, no AI, no new
route/tool/table. Every yield, price, rate and count
is the user's own entered number; Sangam has no live
rate for any of these and refuses plainly instead of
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


def _client(tmp_path, monkeypatch, name="p51cre.db"):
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


def _auth(client, username="p51cre_user"):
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


def test_clove_harvest_trees():
    out = _tool("clove_harvest",
                "clove 200 trees, 4 kg dry clove a tree, "
                "sell ₹900 per kg, cost ₹300000")
    assert out["clove_kg"] == 800.0
    assert out["sale_value"] == 720000.0
    assert out["margin"] == 420000.0
    plain = _tool("clove_harvest",
                  "clove 90 trees, 3.25 kg dry clove a tree")
    assert plain["clove_kg"] == 292.5
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("clove_harvest",
             "clove 0 trees, 4 kg dry clove a tree")
    _refused("clove_harvest",
             "clove 200 trees, 999 kg dry clove a tree")
    _refused("clove_harvest", "clove trees")


def test_cocoa_beans_from_pods():
    out = _tool("cocoa_beans",
                "cocoa 300 trees, 40 pods a tree, 35 gram "
                "dry beans a pod, sell ₹250 per kg, "
                "cost ₹80000")
    assert out["bean_kg"] == 420.0
    assert out["sale_value"] == 105000.0
    assert out["margin"] == 25000.0
    plain = _tool("cocoa_beans",
                  "cocoa 120 trees, 32 pods a tree, "
                  "31.5 gram dry beans a pod")
    assert plain["bean_kg"] == 120.96
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("cocoa_beans",
             "cocoa 0 trees, 40 pods a tree, 35 gram "
             "dry beans a pod")
    _refused("cocoa_beans",
             "cocoa 300 trees, 40 pods a tree, 9999 gram "
             "dry beans a pod")
    _refused("cocoa_beans", "cocoa trees")


def test_mahua_flowers_collectors():
    out = _tool("mahua_flowers",
                "mahua 30 collectors, 12 kg flowers a "
                "collector a day, 25 days, sell ₹40 per "
                "kg, cost ₹150000")
    assert out["flower_kg"] == 9000.0
    assert out["sale_value"] == 360000.0
    assert out["margin"] == 210000.0
    plain = _tool("mahua_flowers",
                  "mahua 14 collectors, 10.5 kg flowers "
                  "a collector a day, 20 days")
    assert plain["flower_kg"] == 2940.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("mahua_flowers",
             "mahua 0 collectors, 12 kg flowers a "
             "collector a day, 25 days")
    _refused("mahua_flowers",
             "mahua 30 collectors, 9999 kg flowers a "
             "collector a day, 25 days")
    _refused("mahua_flowers", "mahua collectors")


def test_duck_eggs_laying():
    out = _tool("duck_eggs",
                "duck eggs 200 ducks, 0.8 eggs a duck a "
                "day, 90 days, sell ₹7 per egg, "
                "cost ₹60000")
    assert out["eggs"] == 14400.0
    assert out["sale_value"] == 100800.0
    assert out["margin"] == 40800.0
    plain = _tool("duck_eggs",
                  "duck eggs 75 ducks, 0.7 eggs a duck "
                  "a day, 60 days")
    assert plain["eggs"] == 3150.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("duck_eggs",
             "duck eggs 0 ducks, 0.8 eggs a duck a day, "
             "90 days")
    _refused("duck_eggs",
             "duck eggs 200 ducks, 99 eggs a duck a "
             "day, 90 days")
    _refused("duck_eggs", "duck eggs ducks")


def test_spirulina_tanks():
    out = _tool("spirulina",
                "spirulina 10 tanks, 80 gram a tank a "
                "day, 60 days, sell ₹1200 per kg, "
                "cost ₹30000")
    assert out["spirulina_kg"] == 48.0
    assert out["sale_value"] == 57600.0
    assert out["margin"] == 27600.0
    plain = _tool("spirulina",
                  "spirulina 6 tanks, 65 gram a tank a "
                  "day, 45 days")
    assert plain["spirulina_kg"] == 17.55
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("spirulina",
             "spirulina 0 tanks, 80 gram a tank a day, "
             "60 days")
    _refused("spirulina",
             "spirulina 10 tanks, 999999 gram a tank a "
             "day, 60 days")
    _refused("spirulina", "spirulina tanks")


def test_moringa_powder_from_leaf():
    out = _tool("moringa_powder",
                "moringa 500 kg fresh leaves, 18 kg "
                "powder per 100 kg, sell ₹400 per kg, "
                "cost ₹20000")
    assert out["powder_kg"] == 90.0
    assert out["sale_value"] == 36000.0
    assert out["margin"] == 16000.0
    plain = _tool("moringa_powder",
                  "moringa 333 kg fresh leaves, 17.5 kg "
                  "powder per 100 kg")
    assert plain["powder_kg"] == 58.28
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("moringa_powder",
             "moringa 0 kg fresh leaves, 18 kg powder "
             "per 100 kg")
    _refused("moringa_powder",
             "moringa 500 kg fresh leaves, 101 kg "
             "powder per 100 kg")
    _refused("moringa_powder", "moringa leaves")


def test_chironji_kernels_from_fruit():
    out = _tool("chironji",
                "chironji 1000 kg fruit, 8 kg kernels "
                "per 100 kg fruit, sell ₹900 per kg, "
                "cost ₹40000")
    assert out["kernel_kg"] == 80.0
    assert out["sale_value"] == 72000.0
    assert out["margin"] == 32000.0
    plain = _tool("chironji",
                  "chironji 777 kg fruit, 7.5 kg kernels "
                  "per 100 kg fruit")
    assert plain["kernel_kg"] == 58.28
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("chironji",
             "chironji 0 kg fruit, 8 kg kernels per "
             "100 kg fruit")
    _refused("chironji",
             "chironji 1000 kg fruit, 101 kg kernels "
             "per 100 kg fruit")
    _refused("chironji", "chironji fruit")


def test_camel_milk_days():
    out = _tool("camel_milk",
                "camel milk 20 camels, 5 litre a camel "
                "a day, 60 days, sell ₹80 per litre, "
                "cost ₹200000")
    assert out["milk_litres"] == 6000.0
    assert out["sale_value"] == 480000.0
    assert out["margin"] == 280000.0
    plain = _tool("camel_milk",
                  "camel milk 9 camels, 4.5 litre a "
                  "camel a day, 45 days")
    assert plain["milk_litres"] == 1822.5
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("camel_milk",
             "camel milk 0 camels, 5 litre a camel a "
             "day, 60 days")
    _refused("camel_milk",
             "camel milk 20 camels, 999 litre a camel "
             "a day, 60 days")
    _refused("camel_milk", "camel milk camels")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("clove_harvest",
         "clove 200 trees, 4 kg dry clove a tree, "
         "sell ₹900 per kg"),
        ("cocoa_beans",
         "cocoa 300 trees, 40 pods a tree, 35 gram "
         "dry beans a pod, sell ₹250 per kg"),
        ("mahua_flowers",
         "mahua 30 collectors, 12 kg flowers a "
         "collector a day, 25 days, sell ₹40 per kg"),
        ("duck_eggs",
         "duck eggs 200 ducks, 0.8 eggs a duck a day, "
         "90 days, sell ₹7 per egg"),
        ("spirulina",
         "spirulina 10 tanks, 80 gram a tank a day, "
         "60 days, sell ₹1200 per kg"),
        ("moringa_powder",
         "moringa 500 kg fresh leaves, 18 kg powder "
         "per 100 kg, sell ₹400 per kg"),
        ("chironji",
         "chironji 1000 kg fruit, 8 kg kernels per "
         "100 kg fruit, sell ₹900 per kg"),
        ("camel_milk",
         "camel milk 20 camels, 5 litre a camel a "
         "day, 60 days, sell ₹80 per litre"),
    ]
    for action, text in cases:
        resp = client.post("/api/everyday/text", headers=headers,
                           json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    resp = client.post("/api/everyday/text",
                       json={"action": "duck_eggs",
                             "text": "duck eggs 1 ducks, "
                                     "1 eggs a duck a day, "
                                     "1 days"})
    assert resp.status_code in (401, 403)
    from backend.tools.feature_tools import FEATURE_TOOLS
    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum, action
    desc = tools["everyday_tool"].description.lower()
    for word in ("clove", "cocoa", "mahua", "duck",
                 "spirulina", "moringa", "chironji",
                 "camel"):
        assert word in desc, word
    assert "password" not in enum
    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Clove", "Cocoa", "Mahua", "Duck eggs",
                  "Spirulina", "Moringa", "Chironji",
                  "Camel milk"):
        assert label in life, label
