"""Phase 47 P47-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched everyday.py, life.js and
feature_tools.py for mustard/ghani, vermicompost, beehive/honey,
silk/cocoon, cold storage, paan, rice milling/paddy and gym — all
zero hits in all three files). Nearest neighbours kept distinct:
flour_mill mills flour by weight (not paddy to rice at an entered
out-turn), nursery_trays are seedling trays (not silk cocoon trays
at an entered harvest), flower_garland strings flowers (not paan
leaves sold a leaf less spoilt), biogas_yield is gas from dung
(not vermicompost beds), sugarcane_juice is juice glasses (not
oil pressed from seed), tuition_classes is class fees (not gym
members against a monthly cost), room_rent_split splits a room
(not cold-storage bags by the month), mushroom_bags is a harvest
a bag (not honey a hive box) — none rebuilt: mustard oil,
vermicompost, beehive honey, silk cocoons, cold storage, paan
leaves, rice milling and gym members. All local, deterministic,
stateless, no AI, no new route/tool/table. Every yield, price,
rate and count is the user's own entered number; Sangam has no
live oil, compost, honey, cocoon, storage, paan, rice or gym rate
and refuses plainly instead of inventing one, and a missing price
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


def _client(tmp_path, monkeypatch, name="p47cre.db"):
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


def _auth(client, username="p47cre_user"):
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


def test_mustard_oil_from_seed():
    out = _tool("mustard_oil",
                "mustard oil 100 kg seed, 0.35 litre a kg, "
                "sell ₹180 per litre, cost ₹8000")
    assert out["oil_litres"] == 35.0
    assert out["sale_value"] == 6300.0
    assert out["margin"] == -1700.0
    assert "short" in out["output"]
    plain = _tool("mustard_oil",
                  "mustard oil 40 kg seed, 0.333 litre a kg")
    assert plain["oil_litres"] == 13.32
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("mustard_oil",
             "mustard oil 0 kg seed, 0.35 litre a kg")
    _refused("mustard_oil",
             "mustard oil 100 kg seed, 1.5 litre a kg")
    _refused("mustard_oil", "mustard oil seed")


def test_vermicompost_beds():
    out = _tool("vermicompost",
                "vermicompost 10 beds, 200 kg a bed, "
                "sell ₹8 per kg, cost ₹5000")
    assert out["total_kg"] == 2000.0
    assert out["sale_value"] == 16000.0
    assert out["margin"] == 11000.0
    plain = _tool("vermicompost",
                  "vermicompost 3 beds, 150.5 kg a bed")
    assert plain["total_kg"] == 451.5
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("vermicompost", "vermicompost 0 beds, 200 kg a bed")
    _refused("vermicompost",
             "vermicompost 10 beds, 99999 kg a bed")
    _refused("vermicompost", "vermicompost beds")


def test_beehive_honey_boxes():
    out = _tool("beehive_honey",
                "beehives 20 boxes, 12 kg honey a box, "
                "sell ₹400 per kg, cost ₹30000")
    assert out["total_kg"] == 240.0
    assert out["sale_value"] == 96000.0
    assert out["margin"] == 66000.0
    plain = _tool("beehive_honey",
                  "beehives 5 boxes, 9.5 kg honey a box")
    assert plain["total_kg"] == 47.5
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("beehive_honey",
             "beehives 0 boxes, 12 kg honey a box")
    _refused("beehive_honey",
             "beehives 20 boxes, 999 kg honey a box")
    _refused("beehive_honey", "beehives boxes")


def test_silk_cocoons_trays():
    out = _tool("silk_cocoons",
                "silk cocoons 50 trays, 8 kg a tray, "
                "sell ₹450 per kg, cost ₹60000")
    assert out["total_kg"] == 400.0
    assert out["sale_value"] == 180000.0
    assert out["margin"] == 120000.0
    plain = _tool("silk_cocoons",
                  "silk cocoons 12 trays, 7.25 kg a tray")
    assert plain["total_kg"] == 87.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("silk_cocoons", "silk cocoons 0 trays, 8 kg a tray")
    _refused("silk_cocoons",
             "silk cocoons 50 trays, 999 kg a tray")
    _refused("silk_cocoons", "silk cocoons trays")


def test_cold_storage_bags():
    out = _tool("cold_storage",
                "cold storage 200 bags, 6 months, "
                "rent ₹120 a bag a month, handling ₹30 a bag")
    assert out["rent_total"] == 144000.0
    assert out["handling_total"] == 6000.0
    assert out["total_cost"] == 150000.0
    assert out["per_month"] == 25000.0
    plain = _tool("cold_storage",
                  "cold storage 50 bags, 4 months, "
                  "rent ₹100.50 a bag a month")
    assert plain["total_cost"] == 20100.0
    assert plain["handling_total"] is None
    assert plain["per_month"] == 5025.0
    _refused("cold_storage",
             "cold storage 0 bags, 6 months, "
             "rent ₹120 a bag a month")
    _refused("cold_storage",
             "cold storage 200 bags, 999 months, "
             "rent ₹120 a bag a month")
    _refused("cold_storage", "cold storage bags")


def test_paan_leaves_bundles():
    out = _tool("paan_leaves",
                "paan 40 bundles, 100 leaves a bundle, "
                "sell ₹2 a leaf, spoilt 200 leaves, "
                "cost ₹3000")
    assert out["leaves"] == 4000
    assert out["sellable"] == 3800
    assert out["sale_value"] == 7600.0
    assert out["margin"] == 4600.0
    plain = _tool("paan_leaves",
                  "paan 10 bundles, 100 leaves a bundle, "
                  "sell ₹1.50 a leaf")
    assert plain["sellable"] == 1000
    assert plain["sale_value"] == 1500.0
    assert plain["spoilt"] is None
    assert plain["margin"] is None
    _refused("paan_leaves",
             "paan 10 bundles, 100 leaves a bundle, "
             "sell ₹2 a leaf, spoilt 1000 leaves")
    _refused("paan_leaves",
             "paan 0 bundles, 100 leaves a bundle, "
             "sell ₹2 a leaf")
    _refused("paan_leaves", "paan bundles")


def test_rice_milling_paddy():
    out = _tool("rice_milling",
                "rice milling 100 quintal paddy, "
                "67 kg rice per quintal, "
                "sell ₹2200 per quintal, cost ₹150000")
    assert out["rice_kg"] == 6700.0
    assert out["rice_quintal"] == 67.0
    assert out["sale_value"] == 147400.0
    assert out["margin"] == -2600.0
    assert "short" in out["output"]
    plain = _tool("rice_milling",
                  "rice milling 10.5 quintal paddy, "
                  "66.5 kg rice per quintal")
    assert plain["rice_kg"] == 698.25
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("rice_milling",
             "rice milling 0 quintal paddy, "
             "67 kg rice per quintal")
    _refused("rice_milling",
             "rice milling 100 quintal paddy, "
             "101 kg rice per quintal")
    _refused("rice_milling", "rice milling paddy")


def test_gym_members_month():
    out = _tool("gym_members",
                "gym 120 members, fee ₹800 a month, "
                "cost ₹60000 a month")
    assert out["income"] == 96000.0
    assert out["margin"] == 36000.0
    assert out["cost_per_member"] == 500.0
    plain = _tool("gym_members",
                  "gym 45 members, fee ₹999.50 a month")
    assert plain["income"] == 44977.5
    assert plain["margin"] is None
    assert plain["cost_per_member"] is None
    _refused("gym_members", "gym 0 members, fee ₹800 a month")
    _refused("gym_members",
             "gym 9999999 members, fee ₹800 a month")
    _refused("gym_members", "gym members")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("mustard_oil",
         "mustard oil 100 kg seed, 0.35 litre a kg, "
         "sell ₹180 per litre"),
        ("vermicompost",
         "vermicompost 10 beds, 200 kg a bed, sell ₹8 per kg"),
        ("beehive_honey",
         "beehives 20 boxes, 12 kg honey a box, "
         "sell ₹400 per kg"),
        ("silk_cocoons",
         "silk cocoons 50 trays, 8 kg a tray, sell ₹450 per kg"),
        ("cold_storage",
         "cold storage 200 bags, 6 months, "
         "rent ₹120 a bag a month"),
        ("paan_leaves",
         "paan 40 bundles, 100 leaves a bundle, sell ₹2 a leaf"),
        ("rice_milling",
         "rice milling 100 quintal paddy, "
         "67 kg rice per quintal, sell ₹2200 per quintal"),
        ("gym_members", "gym 120 members, fee ₹800 a month"),
    ]
    for action, text in cases:
        resp = client.post("/api/everyday/text", headers=headers,
                           json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    resp = client.post("/api/everyday/text",
                       json={"action": "gym_members",
                             "text": "gym 1 members, fee ₹1 a month"})
    assert resp.status_code in (401, 403)
    from backend.tools.feature_tools import FEATURE_TOOLS
    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum, action
    desc = tools["everyday_tool"].description.lower()
    for word in ("mustard oil", "vermicompost", "beehive honey",
                 "silk cocoons", "cold storage", "paan leaves",
                 "rice milling", "gym members"):
        assert word in desc, word
    assert "password" not in enum
    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Mustard oil", "Vermicompost", "Beehive honey",
                  "Silk cocoons", "Cold storage", "Paan leaves",
                  "Rice milling", "Gym members"):
        assert label in life, label
