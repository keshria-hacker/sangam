"""Phase 45 P45-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched everyday.py, life.js and
feature_tools.py for clay pot/matka, notebook, cycle repair/
bicycle, milk packet, invitation, seed packet, vegetable crate
and soap — all zero hits in all three files). Nearest neighbours
kept distinct: diya_batch is small lamps (not clay pots from a
weight of clay), fees_instalments is a fee split (not notebooks
and pens a student), tailor_cloth is garments (not a repair
bill), milk_bill is litres at a per-litre rate (not packets a
day), printing_cost is pages and binding (not invitation cards
with envelopes), field is seed/fertiliser kg per acre (not
seeds in packets at an entered sprout rate), mango_crate is a
sale less spoilt kg (not vegetable crates bought a crate and
sold a kilo), masala_packets/dry_fruit_boxes pack food by
weight (not soap bars from base) — none rebuilt: a clay-pot
batch, a school notebook bundle, a cycle repair estimate, a
milk-packet subscription, wedding invitation cards, seed
packets, vegetable crates and soap bars. All local,
deterministic, stateless, no AI, no new route/tool/table.
Every rate/price/count is the user's own entered number;
Sangam has no live price, sprout rate or fair repair charge
and refuses plainly instead of inventing one, and a missing
price never fakes a total. Password maker stays out of the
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


def _client(tmp_path, monkeypatch, name="p45cre.db"):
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


def _auth(client, username="p45cre_user"):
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


def test_clay_pot_batch_from_clay():
    out = _tool("clay_pot_batch",
                "clay pots 100 kg clay, 4 kg clay a pot, "
                "sell ₹250 each, cost ₹8000")
    assert out["pots"] == 25
    assert out["leftover_clay_kg"] == 0.0
    assert out["sale_value"] == 6250.0
    assert out["margin"] == -1750.0
    assert "short of" in out["output"]
    plain = _tool("clay_pot_batch",
                  "clay pots 50 kg clay, 3 kg clay a pot")
    assert plain["pots"] == 16
    assert plain["leftover_clay_kg"] == 2.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("clay_pot_batch", "clay pots 2 kg clay, 4 kg clay a pot")
    _refused("clay_pot_batch",
             "clay pots 100 kg clay, 400 kg clay a pot")
    _refused("clay_pot_batch", "clay pots clay")


def test_notebook_bundle_for_students():
    out = _tool("notebook_bundle",
                "notebooks 40 students, 6 notebooks a student "
                "at ₹45 each, pens 2 a student at ₹10 each")
    assert out["notebooks"] == 240
    assert out["notebook_cost"] == 10800.0
    assert out["pens"] == 80
    assert out["pen_cost"] == 800.0
    assert out["total_cost"] == 11600.0
    assert out["cost_a_student"] == 290.0
    plain = _tool("notebook_bundle",
                  "notebooks 3 students, 5 notebooks a student "
                  "at ₹33.33 each")
    assert plain["notebooks"] == 15
    assert plain["total_cost"] == 499.95
    assert plain["pens"] is None
    assert plain["pen_cost"] is None
    _refused("notebook_bundle",
             "notebooks 0 students, 6 notebooks a student "
             "at ₹45 each")
    _refused("notebook_bundle",
             "notebooks 40 students, 99 notebooks a student "
             "at ₹45 each, pens 99 a student at ₹10 each")
    _refused("notebook_bundle", "notebooks students")


def test_cycle_repair_estimate():
    out = _tool("cycle_repair",
                "cycle repair parts ₹450, labour ₹200, "
                "discount 10 percent")
    assert out["subtotal"] == 650.0
    assert out["discount_amount"] == 65.0
    assert out["total"] == 585.0
    plain = _tool("cycle_repair",
                  "cycle repair parts ₹333.33, labour ₹100")
    assert plain["subtotal"] == 433.33
    assert plain["discount_amount"] is None
    assert plain["total"] == 433.33
    _refused("cycle_repair",
             "cycle repair parts ₹450, labour ₹200, "
             "discount 110 percent")
    _refused("cycle_repair",
             "cycle repair parts ₹0, labour ₹200")
    _refused("cycle_repair", "cycle repair")


def test_milk_packet_subscription():
    out = _tool("milk_packets",
                "milk packets 2 a day, 500 ml a packet, "
                "₹30 a packet, 30 days, missed 2 days")
    assert out["days_taken"] == 28
    assert out["packets"] == 56
    assert out["total_litres"] == 28.0
    assert out["total_cost"] == 1680.0
    assert out["cost_a_day"] == 60.0
    plain = _tool("milk_packets",
                  "milk packets 1 a day, 450 ml a packet, "
                  "₹27.50 a packet, 10 days")
    assert plain["packets"] == 10
    assert plain["total_litres"] == 4.5
    assert plain["total_cost"] == 275.0
    assert plain["missed_days"] is None
    _refused("milk_packets",
             "milk packets 2 a day, 500 ml a packet, "
             "₹30 a packet, 30 days, missed 30 days")
    _refused("milk_packets",
             "milk packets 2 a day, 9000 ml a packet, "
             "₹30 a packet, 30 days")
    _refused("milk_packets", "milk packets")


def test_invitation_cards_print():
    out = _tool("invitation_cards",
                "invitations 500 cards at ₹25 a card, "
                "envelopes ₹5 each, delivery ₹400")
    assert out["card_cost"] == 12500.0
    assert out["envelope_cost"] == 2500.0
    assert out["delivery"] == 400.0
    assert out["total_cost"] == 15400.0
    assert out["cost_a_card"] == 30.8
    plain = _tool("invitation_cards",
                  "invitations 100 cards at ₹12.50 a card")
    assert plain["total_cost"] == 1250.0
    assert plain["envelope_cost"] is None
    assert plain["delivery"] is None
    _refused("invitation_cards",
             "invitations 0 cards at ₹25 a card")
    _refused("invitation_cards", "invitations cards")


def test_seed_packets_sprout_rate():
    out = _tool("seed_packets",
                "seed packets 20 packets, 400 seeds a packet, "
                "sprout 75 percent, cost ₹60 a packet")
    assert out["seeds"] == 8000
    assert out["expected_sprouted"] == 6000.0
    assert out["total_cost"] == 1200.0
    assert out["cost_per_1000_sprouted"] == 200.0
    plain = _tool("seed_packets",
                  "seed packets 3 packets, 250 seeds a packet, "
                  "sprout 80 percent")
    assert plain["seeds"] == 750
    assert plain["expected_sprouted"] == 600.0
    assert plain["total_cost"] is None
    assert plain["cost_per_1000_sprouted"] is None
    _refused("seed_packets",
             "seed packets 20 packets, 400 seeds a packet, "
             "sprout 120 percent")
    _refused("seed_packets",
             "seed packets 1 packets, 10 seeds a packet, "
             "sprout 5 percent")
    _refused("seed_packets", "seed packets")


def test_vegetable_crates_buy_and_sell():
    out = _tool("vegetable_crates",
                "vegetables 20 crates, 15 kg a crate, "
                "cost ₹600 a crate, sell ₹60 per kg, "
                "spoilt 10 kg")
    assert out["total_kg"] == 300.0
    assert out["sellable_kg"] == 290.0
    assert out["sale_value"] == 17400.0
    assert out["total_cost"] == 12000.0
    assert out["margin"] == 5400.0
    plain = _tool("vegetable_crates",
                  "vegetables 5 crates, 10 kg a crate, "
                  "cost ₹900 a crate, sell ₹50 per kg")
    assert plain["sellable_kg"] == 50.0
    assert plain["sale_value"] == 2500.0
    assert plain["margin"] == -2000.0
    assert plain["spoilt_kg"] is None
    _refused("vegetable_crates",
             "vegetables 5 crates, 10 kg a crate, "
             "cost ₹900 a crate, sell ₹50 per kg, spoilt 50 kg")
    _refused("vegetable_crates",
             "vegetables 0 crates, 10 kg a crate, "
             "cost ₹900 a crate, sell ₹50 per kg")
    _refused("vegetable_crates", "vegetables crates")


def test_soap_bars_from_base():
    out = _tool("soap_bars",
                "soap 5 kg base, 100 g a bar, "
                "sell ₹60 a bar, cost ₹1200")
    assert out["bars"] == 50
    assert out["leftover_base_g"] == 0.0
    assert out["sale_value"] == 3000.0
    assert out["margin"] == 1800.0
    plain = _tool("soap_bars", "soap 1 kg base, 120 g a bar")
    assert plain["bars"] == 8
    assert plain["leftover_base_g"] == 40.0
    assert plain["sale_value"] is None
    assert plain["margin"] is None
    _refused("soap_bars", "soap 0.05 kg base, 100 g a bar")
    _refused("soap_bars", "soap 5 kg base, 5000 g a bar")
    _refused("soap_bars", "soap base")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("clay_pot_batch", "clay pots 100 kg clay, 4 kg clay a pot"),
        ("notebook_bundle",
         "notebooks 40 students, 6 notebooks a student "
         "at ₹45 each"),
        ("cycle_repair", "cycle repair parts ₹450, labour ₹200"),
        ("milk_packets",
         "milk packets 2 a day, 500 ml a packet, "
         "₹30 a packet, 30 days"),
        ("invitation_cards", "invitations 500 cards at ₹25 a card"),
        ("seed_packets",
         "seed packets 20 packets, 400 seeds a packet, "
         "sprout 75 percent"),
        ("vegetable_crates",
         "vegetables 20 crates, 15 kg a crate, "
         "cost ₹600 a crate, sell ₹60 per kg"),
        ("soap_bars", "soap 5 kg base, 100 g a bar"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "clay_pot_batch",
              "text": "clay pots 100 kg clay, 4 kg clay a pot"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("clay pot", "notebook", "cycle repair",
                 "milk packet", "invitation", "seed packet",
                 "vegetable crate", "soap bar"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Clay pots", "Notebook bundle", "Cycle repair",
                  "Milk packets", "Invitation cards",
                  "Seed packets", "Vegetable crates", "Soap bars"):
        assert label in life
