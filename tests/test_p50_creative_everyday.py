"""Phase 50 P50-OFFICE-EVERYDAY — everyday depth, no AI.

Verified absent before adding (searched everyday.py,
life.js and feature_tools.py for pepper, sesame,
raisin, tamarind, wool, prawn, drumstick and tendu —
all zero hits in all three files). Nearest neighbours
kept distinct: masala_packets pack bought spice (not
pepper a vine), mustard_oil/groundnut_oil press other
seed (not sesame), turmeric_drying/cardamom_drying dry
other produce (not grapes to raisins), pickle_jars jar
pickle (not tamarind pulp from pods), goat_milk/
buffalo_milk milk animals (not wool a sheep),
fish_pond grows fish from fingerlings (not prawns a
pond), arecanut_harvest picks nut a tree (not
drumstick pods a tree), paan_leaves sell leaves a
bundle (not tendu bundles a collector a day) — none
rebuilt. All local, deterministic, stateless, no AI,
no new route/tool/table. Every yield, price, rate and
count is the user's own entered number; Sangam has no
live rate for any of these and refuses plainly instead
of inventing one, and a missing price never fakes a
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


def _client(tmp_path, monkeypatch, name="p50cre.db"):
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


def _auth(client, username="p50cre_user"):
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


def test_black_pepper_vines():
    out = _tool("black_pepper",
                "black pepper 500 vines, 2.5 kg dry "
                "pepper a vine, sell ₹600 per kg, "
                "cost ₹400000")
    assert out["pepper_kg"] == 1250.0
    assert out["sale_value"] == 750000.0
    assert out["margin"] == 350000.0
    plain = _tool("black_pepper",
                  "black pepper 120 vines, 1.75 kg dry "
                  "pepper a vine")
    assert plain["pepper_kg"] == 210.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("black_pepper",
             "black pepper 0 vines, 2.5 kg dry pepper "
             "a vine")
    _refused("black_pepper",
             "black pepper 500 vines, 999 kg dry "
             "pepper a vine")
    _refused("black_pepper", "black pepper vines")


def test_sesame_oil_from_seed():
    out = _tool("sesame_oil",
                "sesame oil 10 quintal seed, 42 litre "
                "oil per quintal, sell ₹280 per litre, "
                "cost ₹90000")
    assert out["oil_litres"] == 420.0
    assert out["sale_value"] == 117600.0
    assert out["margin"] == 27600.0
    plain = _tool("sesame_oil",
                  "sesame oil 6.5 quintal seed, 41.5 "
                  "litre oil per quintal")
    assert plain["oil_litres"] == 269.75
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("sesame_oil",
             "sesame oil 0 quintal seed, 42 litre oil "
             "per quintal")
    _refused("sesame_oil",
             "sesame oil 10 quintal seed, 999 litre "
             "oil per quintal")
    _refused("sesame_oil", "sesame oil seed")


def test_raisin_drying_down():
    out = _tool("raisin_drying",
                "raisins 1000 kg fresh grapes, 25 kg "
                "raisin per 100 kg, sell ₹220 per kg, "
                "cost ₹30000")
    assert out["raisin_kg"] == 250.0
    assert out["sale_value"] == 55000.0
    assert out["margin"] == 25000.0
    plain = _tool("raisin_drying",
                  "raisins 777 kg fresh grapes, 24.5 kg "
                  "raisin per 100 kg")
    assert plain["raisin_kg"] == 190.37
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("raisin_drying",
             "raisins 0 kg fresh grapes, 25 kg raisin "
             "per 100 kg")
    _refused("raisin_drying",
             "raisins 1000 kg fresh grapes, 101 kg "
             "raisin per 100 kg")
    _refused("raisin_drying", "raisins grapes")


def test_tamarind_pulp_from_pods():
    out = _tool("tamarind_pulp",
                "tamarind 800 kg pods, 55 kg pulp per "
                "100 kg pods, sell ₹180 per kg, "
                "cost ₹50000")
    assert out["pulp_kg"] == 440.0
    assert out["sale_value"] == 79200.0
    assert out["margin"] == 29200.0
    plain = _tool("tamarind_pulp",
                  "tamarind 333 kg pods, 52.5 kg pulp "
                  "per 100 kg pods")
    assert plain["pulp_kg"] == 174.83
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("tamarind_pulp",
             "tamarind 0 kg pods, 55 kg pulp per "
             "100 kg pods")
    _refused("tamarind_pulp",
             "tamarind 800 kg pods, 101 kg pulp per "
             "100 kg pods")
    _refused("tamarind_pulp", "tamarind pods")


def test_wool_shearing_sheep():
    out = _tool("wool_shearing",
                "wool 200 sheep, 1.8 kg wool a sheep, "
                "sell ₹90 per kg, cost ₹20000")
    assert out["wool_kg"] == 360.0
    assert out["sale_value"] == 32400.0
    assert out["margin"] == 12400.0
    plain = _tool("wool_shearing",
                  "wool 75 sheep, 1.6 kg wool a sheep")
    assert plain["wool_kg"] == 120.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("wool_shearing",
             "wool 0 sheep, 1.8 kg wool a sheep")
    _refused("wool_shearing",
             "wool 200 sheep, 999 kg wool a sheep")
    _refused("wool_shearing", "wool sheep")


def test_prawn_pond_harvest():
    out = _tool("prawn_pond",
                "prawn pond 3 ponds, 800 kg prawns a "
                "pond, sell ₹450 per kg, cost ₹700000")
    assert out["prawn_kg"] == 2400.0
    assert out["sale_value"] == 1080000.0
    assert out["margin"] == 380000.0
    plain = _tool("prawn_pond",
                  "prawn pond 2 ponds, 650.5 kg prawns "
                  "a pond")
    assert plain["prawn_kg"] == 1301.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("prawn_pond",
             "prawn pond 0 ponds, 800 kg prawns a pond")
    _refused("prawn_pond",
             "prawn pond 3 ponds, 999999 kg prawns "
             "a pond")
    _refused("prawn_pond", "prawn pond ponds")


def test_drumstick_trees():
    out = _tool("drumstick",
                "drumstick 300 trees, 18 kg pods a "
                "tree, sell ₹60 per kg, cost ₹200000")
    assert out["pod_kg"] == 5400.0
    assert out["sale_value"] == 324000.0
    assert out["margin"] == 124000.0
    plain = _tool("drumstick",
                  "drumstick 90 trees, 15.5 kg pods "
                  "a tree")
    assert plain["pod_kg"] == 1395.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("drumstick",
             "drumstick 0 trees, 18 kg pods a tree")
    _refused("drumstick",
             "drumstick 300 trees, 9999 kg pods a tree")
    _refused("drumstick", "drumstick trees")


def test_tendu_leaves_collectors():
    out = _tool("tendu_leaves",
                "tendu leaves 40 collectors, 25 bundles "
                "a collector a day, 20 days, sell ₹8 "
                "per bundle, cost ₹100000")
    assert out["bundles"] == 20000.0
    assert out["sale_value"] == 160000.0
    assert out["margin"] == 60000.0
    plain = _tool("tendu_leaves",
                  "tendu leaves 12 collectors, 22.5 "
                  "bundles a collector a day, 15 days")
    assert plain["bundles"] == 4050.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("tendu_leaves",
             "tendu leaves 0 collectors, 25 bundles a "
             "collector a day, 20 days")
    _refused("tendu_leaves",
             "tendu leaves 40 collectors, 9999 bundles "
             "a collector a day, 20 days")
    _refused("tendu_leaves", "tendu leaves collectors")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("black_pepper",
         "black pepper 500 vines, 2.5 kg dry pepper "
         "a vine, sell ₹600 per kg"),
        ("sesame_oil",
         "sesame oil 10 quintal seed, 42 litre oil "
         "per quintal, sell ₹280 per litre"),
        ("raisin_drying",
         "raisins 1000 kg fresh grapes, 25 kg raisin "
         "per 100 kg, sell ₹220 per kg"),
        ("tamarind_pulp",
         "tamarind 800 kg pods, 55 kg pulp per 100 kg "
         "pods, sell ₹180 per kg"),
        ("wool_shearing",
         "wool 200 sheep, 1.8 kg wool a sheep, sell "
         "₹90 per kg"),
        ("prawn_pond",
         "prawn pond 3 ponds, 800 kg prawns a pond, "
         "sell ₹450 per kg"),
        ("drumstick",
         "drumstick 300 trees, 18 kg pods a tree, "
         "sell ₹60 per kg"),
        ("tendu_leaves",
         "tendu leaves 40 collectors, 25 bundles a "
         "collector a day, 20 days, sell ₹8 per bundle"),
    ]
    for action, text in cases:
        resp = client.post("/api/everyday/text", headers=headers,
                           json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    resp = client.post("/api/everyday/text",
                       json={"action": "wool_shearing",
                             "text": "wool 1 sheep, 1 kg "
                                     "wool a sheep"})
    assert resp.status_code in (401, 403)
    from backend.tools.feature_tools import FEATURE_TOOLS
    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum, action
    desc = tools["everyday_tool"].description.lower()
    for word in ("black pepper", "sesame oil", "raisin",
                 "tamarind", "wool", "prawn", "drumstick",
                 "tendu"):
        assert word in desc, word
    assert "password" not in enum
    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Black pepper", "Sesame oil", "Raisin",
                  "Tamarind", "Wool", "Prawn", "Drumstick",
                  "Tendu"):
        assert label in life, label
