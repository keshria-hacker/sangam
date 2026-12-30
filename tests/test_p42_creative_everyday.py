"""Phase 42 P42-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched everyday.py, life.js and
feature_tools.py for banana, papad, idli, panipuri, masala, rakhi,
bangle and mango — all zero hits in all three. Nearest neighbours
kept distinct: egg_tray is trays, coconut_sale is nuts by count,
agarbatti_packs/pickle_jars pack sticks/jars, catering_plates is
plate counts, sugarcane_juice is glasses, diya_batch is clay,
grain_sale/mandi_sale are crop sale values — none rebuilt): banana
dozen with spoilt fruit, papad packs, idli plates from batter,
panipuri plates, masala packets, a rakhi batch, bangle sets, and
mango crates by weight. All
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


def _client(tmp_path, monkeypatch, name="p42cre.db"):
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


def _auth(client, username="p42cre_user"):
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



def test_banana_dozen_with_spoilt():
    out = _tool("banana_bunch",
                "banana 20 dozen, ₹60 a dozen, spoilt 15 bananas")
    assert out["bananas_total"] == 240
    assert out["good_bananas"] == 225
    assert out["total_cost"] == 1200.0
    assert out["cost_per_good_banana"] == 5.33
    plain = _tool("banana_bunch", "banana 5 dozen, ₹48 a dozen")
    assert plain["total_cost"] == 240.0
    assert plain["cost_per_good_banana"] == 4.0
    assert plain["spoilt"] is None
    _refused("banana_bunch",
             "banana 1 dozen, ₹60 a dozen, spoilt 12 bananas")
    _refused("banana_bunch", "banana dozen")


def test_papad_packs():
    out = _tool("papad_packs",
                "papad 500 papads, 10 papads a pack, "
                "sell ₹60 a pack, cost ₹1800")
    assert out["packs"] == 50
    assert out["leftover_papads"] == 0
    assert out["sale_value"] == 3000.0
    assert out["margin"] == 1200.0
    plain = _tool("papad_packs", "papad 105 papads, 10 papads a pack")
    assert plain["packs"] == 10
    assert plain["leftover_papads"] == 5
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("papad_packs", "papad 5 papads, 10 papads a pack")
    _refused("papad_packs", "papad packs")


def test_idli_plates_from_batter():
    out = _tool("idli_plates",
                "idli 5 litres batter, 50 ml an idli, "
                "4 idlis a plate, sell ₹40 a plate")
    assert out["idlis"] == 100
    assert out["plates"] == 25
    assert out["leftover_idlis"] == 0
    assert out["sale_value"] == 1000.0
    plain = _tool("idli_plates",
                  "idli 1 litres batter, 60 ml an idli, "
                  "4 idlis a plate")
    assert plain["idlis"] == 16
    assert plain["plates"] == 4
    assert plain["leftover_batter_ml"] == 40.0
    assert plain["sale_value"] is None
    _refused("idli_plates",
             "idli 0.1 litres batter, 50 ml an idli, 4 idlis a plate")
    _refused("idli_plates",
             "idli 5 litres batter, 5000 ml an idli, 4 idlis a plate")
    _refused("idli_plates", "idli batter")


def test_panipuri_plates():
    out = _tool("panipuri_plates",
                "panipuri 600 puris, broken 24 puris, "
                "6 puris a plate, ₹30 a plate")
    assert out["good_puris"] == 576
    assert out["plates"] == 96
    assert out["leftover_puris"] == 0
    assert out["sale"] == 2880.0
    plain = _tool("panipuri_plates",
                  "panipuri 100 puris, 6 puris a plate, ₹30 a plate")
    assert plain["plates"] == 16
    assert plain["leftover_puris"] == 4
    assert plain["broken"] is None
    _refused("panipuri_plates",
             "panipuri 60 puris, broken 60 puris, "
             "6 puris a plate, ₹30 a plate")
    _refused("panipuri_plates", "panipuri plates")


def test_masala_packets():
    out = _tool("masala_packets",
                "masala 5 kg, 100 g a packet, "
                "sell ₹45 a packet, cost ₹1200")
    assert out["packets"] == 50
    assert out["leftover_g"] == 0.0
    assert out["sale_value"] == 2250.0
    assert out["margin"] == 1050.0
    plain = _tool("masala_packets", "masala 1 kg, 90 g a packet")
    assert plain["packets"] == 11
    assert plain["leftover_g"] == 10.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("masala_packets", "masala 0.05 kg, 100 g a packet")
    _refused("masala_packets", "masala packets")


def test_rakhi_batch_thread():
    out = _tool("rakhi_batch",
                "rakhi 200 rakhis, thread 30 cm each, "
                "thread ₹2 per metre, sell ₹20 each")
    assert out["thread_metres"] == 60.0
    assert out["thread_cost"] == 120.0
    assert out["sale_value"] == 4000.0
    assert out["margin"] == 3880.0
    plain = _tool("rakhi_batch", "rakhi 50 rakhis, thread 25 cm each")
    assert plain["thread_metres"] == 12.5
    assert plain["thread_cost"] is None
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("rakhi_batch", "rakhi 200 rakhis, thread 900 cm each")
    _refused("rakhi_batch", "rakhi thread")


def test_bangle_sets():
    out = _tool("bangle_sets",
                "bangles 576 bangles, broken 12 bangles, "
                "12 bangles a set, sell ₹120 a set")
    assert out["good_bangles"] == 564
    assert out["sets"] == 47
    assert out["leftover_bangles"] == 0
    assert out["sale_value"] == 5640.0
    plain = _tool("bangle_sets",
                  "bangles 100 bangles, 12 bangles a set")
    assert plain["sets"] == 8
    assert plain["leftover_bangles"] == 4
    assert plain["broken"] is None
    assert plain["sale_value"] is None
    _refused("bangle_sets",
             "bangles 24 bangles, broken 24 bangles, "
             "12 bangles a set")
    _refused("bangle_sets", "bangles sets")


def test_mango_crates_by_weight():
    out = _tool("mango_crate",
                "mango 10 crates, 10 kg a crate, "
                "₹80 per kg, spoilt 5 kg")
    assert out["total_kg"] == 100.0
    assert out["sellable_kg"] == 95.0
    assert out["sale"] == 7600.0
    plain = _tool("mango_crate",
                  "mango 4 crates, 9.5 kg a crate, ₹90 per kg")
    assert plain["total_kg"] == 38.0
    assert plain["sale"] == 3420.0
    assert plain["spoilt_kg"] is None
    _refused("mango_crate",
             "mango 1 crates, 10 kg a crate, ₹80 per kg, spoilt 10 kg")
    _refused("mango_crate",
             "mango 10 crates, 500 kg a crate, ₹80 per kg")
    _refused("mango_crate", "mango crates")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("banana_bunch", "banana 20 dozen, ₹60 a dozen"),
        ("papad_packs", "papad 500 papads, 10 papads a pack"),
        ("idli_plates",
         "idli 5 litres batter, 50 ml an idli, 4 idlis a plate"),
        ("panipuri_plates",
         "panipuri 600 puris, 6 puris a plate, ₹30 a plate"),
        ("masala_packets", "masala 5 kg, 100 g a packet"),
        ("rakhi_batch", "rakhi 200 rakhis, thread 30 cm each"),
        ("bangle_sets", "bangles 576 bangles, 12 bangles a set"),
        ("mango_crate",
         "mango 10 crates, 10 kg a crate, ₹80 per kg"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "banana_bunch",
              "text": "banana 20 dozen, ₹60 a dozen"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("banana", "papad", "idli", "panipuri",
                 "masala", "rakhi", "bangle", "mango"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Banana dozen", "Papad packs", "Idli plates",
                  "Panipuri plates", "Masala packets",
                  "Rakhi batch", "Bangle sets", "Mango crate"):
        assert label in life
