"""Phase 43 P43-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched everyday.py, life.js and
feature_tools.py for samosa, kite, leaf plate/pattal, broom/jhadu,
jute, metro and filter candle — all zero hits in all three; wick
appears once only inside the candle_batch note, no wick tool.
Nearest neighbours kept distinct: idli_plates is batter, masala/
papad pack by weight/count, tailor_cloth is garments plus
stitching, bus_pass is pass-vs-tickets, recharge is cost a day,
water_can is refills a month — none rebuilt): a samosa batch from
dough, kites from paper sheets, leaf plates (pattal) from leaves,
brooms from grass, cotton wicks into packs, jute bags from cloth,
a metro card balance into trips, and filter-candle cost over
years. All local, deterministic, stateless, no AI, no new
route/tool/table. Every rate/price/count is the user's own entered
number; Sangam has no live fare or price and refuses plainly
instead of inventing one, and a missing price never fakes a total.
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


def _client(tmp_path, monkeypatch, name="p43cre.db"):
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


def _auth(client, username="p43cre_user"):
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


def test_samosa_batch_from_dough():
    out = _tool("samosa_batch",
                "samosa 10 kg dough, 50 g dough a samosa, "
                "sell ₹15 each, cost ₹1200")
    assert out["samosas"] == 200
    assert out["leftover_dough_g"] == 0.0
    assert out["sale_value"] == 3000.0
    assert out["margin"] == 1800.0
    plain = _tool("samosa_batch",
                  "samosa 1 kg dough, 60 g dough a samosa")
    assert plain["samosas"] == 16
    assert plain["leftover_dough_g"] == 40.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("samosa_batch",
             "samosa 0.04 kg dough, 50 g dough a samosa")
    _refused("samosa_batch",
             "samosa 10 kg dough, 5000 g dough a samosa")
    _refused("samosa_batch", "samosa dough")


def test_kite_batch_from_sheets():
    out = _tool("kite_batch",
                "kite 50 sheets, 4 kites a sheet, "
                "sell ₹15 each, cost ₹400")
    assert out["kites"] == 200
    assert out["sale_value"] == 3000.0
    assert out["margin"] == 2600.0
    plain = _tool("kite_batch", "kite 30 sheets, 3 kites a sheet")
    assert plain["kites"] == 90
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("kite_batch", "kite 0 sheets, 4 kites a sheet")
    _refused("kite_batch", "kite 50 sheets, 500 kites a sheet")
    _refused("kite_batch", "kite sheets")


def test_leaf_plates_from_leaves():
    out = _tool("leaf_plates",
                "leaf plates 1000 leaves, 5 leaves a plate, "
                "sell ₹3 a plate")
    assert out["plates"] == 200
    assert out["leftover_leaves"] == 0
    assert out["sale_value"] == 600.0
    plain = _tool("leaf_plates",
                  "leaf plates 103 leaves, 5 leaves a plate")
    assert plain["plates"] == 20
    assert plain["leftover_leaves"] == 3
    assert plain["sale_value"] is None
    _refused("leaf_plates", "leaf plates 4 leaves, 5 leaves a plate")
    _refused("leaf_plates", "leaf plates leaves")


def test_broom_batch_from_grass():
    out = _tool("broom_batch",
                "broom 20 kg grass, 250 g a broom, "
                "sell ₹60 each, cost ₹700")
    assert out["brooms"] == 80
    assert out["leftover_grass_g"] == 0.0
    assert out["sale_value"] == 4800.0
    assert out["margin"] == 4100.0
    plain = _tool("broom_batch", "broom 1 kg grass, 300 g a broom")
    assert plain["brooms"] == 3
    assert plain["leftover_grass_g"] == 100.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("broom_batch", "broom 0.2 kg grass, 250 g a broom")
    _refused("broom_batch", "broom grass")


def test_cotton_wicks_into_packs():
    out = _tool("cotton_wicks",
                "wicks 500 g cotton, 2 g a wick, "
                "100 wicks a pack, sell ₹20 a pack")
    assert out["wicks"] == 250
    assert out["packs"] == 2
    assert out["leftover_wicks"] == 50
    assert out["leftover_cotton_g"] == 0.0
    assert out["sale_value"] == 40.0
    plain = _tool("cotton_wicks",
                  "wicks 105 g cotton, 2 g a wick, 25 wicks a pack")
    assert plain["wicks"] == 52
    assert plain["packs"] == 2
    assert plain["leftover_wicks"] == 2
    assert plain["leftover_cotton_g"] == 1.0
    assert plain["sale_value"] is None
    _refused("cotton_wicks",
             "wicks 10 g cotton, 2 g a wick, 100 wicks a pack")
    _refused("cotton_wicks", "wicks cotton")


def test_jute_bags_from_cloth():
    out = _tool("jute_bags",
                "jute bags 30 metres cloth, 0.5 metres a bag, "
                "sell ₹120 each, cost ₹1800")
    assert out["bags"] == 60
    assert out["leftover_cloth_metres"] == 0.0
    assert out["sale_value"] == 7200.0
    assert out["margin"] == 5400.0
    plain = _tool("jute_bags",
                  "jute bags 10 metres cloth, 0.6 metres a bag")
    assert plain["bags"] == 16
    assert plain["leftover_cloth_metres"] == 0.4
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("jute_bags",
             "jute bags 0.4 metres cloth, 0.5 metres a bag")
    _refused("jute_bags",
             "jute bags 30 metres cloth, 50 metres a bag")
    _refused("jute_bags", "jute bags cloth")


def test_metro_card_trips():
    out = _tool("metro_card",
                "metro card ₹500, ₹30 a trip, 2 trips a day")
    assert out["trips"] == 16
    assert out["leftover"] == 20.0
    assert out["full_days"] == 8
    plain = _tool("metro_card", "metro card ₹200, ₹25.50 a trip")
    assert plain["trips"] == 7
    assert plain["leftover"] == 21.5
    assert plain["full_days"] is None
    _refused("metro_card", "metro card ₹20, ₹30 a trip")
    _refused("metro_card", "metro card trips")


def test_filter_candle_cost():
    out = _tool("filter_candle",
                "filter candle ₹450, lasts 6 months, 3 years")
    assert out["candles_needed"] == 6
    assert out["total_cost"] == 2700.0
    assert out["cost_a_month"] == 75.0
    assert out["cost_a_year"] == 900.0
    plain = _tool("filter_candle",
                  "filter candle ₹600, lasts 4 months")
    assert plain["candles_needed"] is None
    assert plain["total_cost"] is None
    assert plain["cost_a_month"] == 150.0
    assert plain["cost_a_year"] == 1800.0
    odd = _tool("filter_candle",
                "filter candle ₹450, lasts 5 months, 2 years")
    assert odd["candles_needed"] == 5
    assert odd["total_cost"] == 2250.0
    _refused("filter_candle", "filter candle ₹450, lasts 0 months")
    _refused("filter_candle", "filter candle ₹450, lasts 90 months")
    _refused("filter_candle", "filter candle months")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("samosa_batch", "samosa 10 kg dough, 50 g dough a samosa"),
        ("kite_batch", "kite 50 sheets, 4 kites a sheet"),
        ("leaf_plates", "leaf plates 1000 leaves, 5 leaves a plate"),
        ("broom_batch", "broom 20 kg grass, 250 g a broom"),
        ("cotton_wicks",
         "wicks 500 g cotton, 2 g a wick, 100 wicks a pack"),
        ("jute_bags", "jute bags 30 metres cloth, 0.5 metres a bag"),
        ("metro_card", "metro card ₹500, ₹30 a trip"),
        ("filter_candle", "filter candle ₹450, lasts 6 months"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "samosa_batch",
              "text": "samosa 10 kg dough, 50 g dough a samosa"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("samosa", "kite", "leaf plate", "broom",
                 "wick", "jute", "metro", "filter candle"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Samosa batch", "Kite batch", "Leaf plates",
                  "Broom batch", "Cotton wicks", "Jute bags",
                  "Metro card", "Filter candle"):
        assert label in life
