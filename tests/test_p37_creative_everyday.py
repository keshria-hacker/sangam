"""Phase 37 P37-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend everyday.py +
frontend life.js + feature_tools.py for tiffin/mess bill, coffee
brew ratio, resin mix, drip irrigation, library fine, excess
baggage, barcode/ISBN check digit and cron explanation; gradient
already lives in colour_tool and travel pace in travel, so those
were not rebuilt): tiffin bill with skipped meals and delivery,
coffee-to-water ratio both ways, resin/hardener split by entered
ratio with optional prices, drip emitter water per plant and in
all, library fine with grace days and cap, excess baggage exact
and whole-kg charges, EAN-13/ISBN check digits, and a read-only
cron explainer. All local, deterministic, stateless, no AI, no
new route/tool/table. Every rate/price is the user's own entered
number; Sangam refuses plainly instead of inventing one.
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


def _client(tmp_path, monkeypatch, name="p37cre.db"):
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


def _auth(client, username="p37cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_tiffin_bill_skipped_and_delivery():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "tiffin_bill",
        "tiffin 26 days, 2 meals a day at ₹70, "
        "skipped 3 meals, delivery ₹300")
    # 52 meals - 3 skipped = 49 x 70 = 3430; + 300 delivery.
    assert got["meals_total"] == 52
    assert got["meals_billed"] == 49
    assert got["meals_charge"] == 3430
    assert got["delivery"] == 300
    assert got["total"] == 3730
    plain = text_tool(
        "tiffin_bill", "tiffin 30 days, 1 meal a day at ₹60")
    assert plain["total"] == 1800
    assert plain["delivery"] is None
    with pytest.raises(EverydayError):
        text_tool("tiffin_bill",
                  "tiffin 10 days, 1 meal a day at ₹60, "
                  "skipped 11 meals")
    with pytest.raises(EverydayError):
        text_tool("tiffin_bill", "tiffin for the month please")


def test_coffee_brew_ratio_both_ways():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("coffee_brew",
                    "coffee 500 ml water, ratio 1:15")
    # 500 / 15 = 33.33 g coffee.
    assert got["water_ml"] == 500
    assert got["coffee_g"] == 33.33
    back = text_tool("coffee_brew", "coffee 30 g, ratio 1:15")
    assert back["coffee_g"] == 30
    assert back["water_ml"] == 450
    with pytest.raises(EverydayError):
        text_tool("coffee_brew", "coffee 500 ml water, ratio 1:0")
    with pytest.raises(EverydayError):
        text_tool("coffee_brew", "coffee strong please")


def test_resin_mix_ratio_and_prices():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "resin_mix",
        "resin 600 ml total, ratio 2:1, resin ₹900 per litre, "
        "hardener ₹1100 per litre")
    # 2:1 of 600 ml = 400 + 200; 0.4x900 + 0.2x1100 = 580.
    assert got["resin_amount"] == 400
    assert got["hardener_amount"] == 200
    assert got["resin_cost"] == 360
    assert got["hardener_cost"] == 220
    assert got["total"] == 580
    by_weight = text_tool("resin_mix",
                          "resin 300 g total, ratio 2:1")
    assert by_weight["resin_amount"] == 200
    assert by_weight["hardener_amount"] == 100
    assert by_weight["total"] is None
    # A per-kg price on a volume mix is refused, not converted
    # with an invented density.
    with pytest.raises(EverydayError):
        text_tool("resin_mix",
                  "resin 600 ml total, ratio 2:1, "
                  "resin ₹900 per kg")
    with pytest.raises(EverydayError):
        text_tool("resin_mix", "resin for a table top")


def test_drip_irrigation_per_plant_and_total():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "drip_irrigation",
        "drip 200 plants, 2 emitters each, "
        "4 litres an hour each, run 45 minutes, "
        "tank 1000 litres")
    # A plant: 2 x 4 x 0.75 = 6 litres; all: 1200 litres,
    # so a 1000-litre tank needs filling twice over.
    assert got["per_plant_litres"] == 6
    assert got["total_litres"] == 1200
    assert got["tank_fills"] == 2
    plain = text_tool(
        "drip_irrigation",
        "drip 50 plants, 1 emitter each, "
        "2 litres an hour each, run 30 minutes")
    assert plain["per_plant_litres"] == 1
    assert plain["total_litres"] == 50
    assert plain["tank_fills"] is None
    with pytest.raises(EverydayError):
        text_tool("drip_irrigation",
                  "drip 0 plants, 2 emitters each, "
                  "4 litres an hour each, run 45 minutes")
    with pytest.raises(EverydayError):
        text_tool("drip_irrigation", "drip for my farm")


def test_library_fine_grace_and_cap():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "library_fine",
        "library book 12 days late, ₹5 a day, "
        "grace 3 days, cap ₹200")
    # Billable 12 - 3 = 9 days x 5 = 45, under the cap.
    assert got["billable_days"] == 9
    assert got["fine"] == 45
    capped = text_tool(
        "library_fine",
        "library book 90 days late, ₹10 a day, cap ₹200")
    assert capped["fine"] == 200
    inside_grace = text_tool(
        "library_fine",
        "library book 2 days late, ₹5 a day, grace 3 days")
    assert inside_grace["billable_days"] == 0
    assert inside_grace["fine"] == 0
    with pytest.raises(EverydayError):
        text_tool("library_fine",
                  "library book 12 days late, ₹0 a day")
    with pytest.raises(EverydayError):
        text_tool("library_fine", "library fine please")


def test_excess_baggage_exact_and_whole_kg():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "excess_baggage",
        "baggage 23 kg allowed, bag 27.5 kg, "
        "₹400 per extra kg")
    # Extra 4.5 kg: exact 1800; part-kg-whole 5 kg = 2000.
    assert got["extra_kg"] == 4.5
    assert got["exact_charge"] == 1800
    assert got["whole_kg_charge"] == 2000
    under = text_tool(
        "excess_baggage",
        "baggage 23 kg allowed, bag 20 kg, ₹400 per extra kg")
    assert under["extra_kg"] == 0
    assert under["exact_charge"] == 0
    with pytest.raises(EverydayError):
        text_tool("excess_baggage",
                  "baggage 23 kg allowed, bag 0 kg, "
                  "₹400 per extra kg")
    with pytest.raises(EverydayError):
        text_tool("excess_baggage", "baggage for my flight")


def test_barcode_check_digit_ean_and_isbn():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("barcode_check", "barcode 9780306406157")
    assert got["kind"] == "EAN-13 / ISBN-13"
    assert got["valid"] is True
    assert got["check_digit"] == "7"
    # Twelve digits: the check digit is worked out.
    partial = text_tool("barcode_check", "barcode 978030640615")
    assert partial["valid"] is None
    assert partial["check_digit"] == "7"
    assert partial["complete"] == "9780306406157"
    # A wrong last digit is reported, with the right one.
    wrong = text_tool("barcode_check", "barcode 9780306406158")
    assert wrong["valid"] is False
    assert wrong["check_digit"] == "7"
    isbn10 = text_tool("barcode_check", "barcode 0-306-40615-2")
    assert isbn10["kind"] == "ISBN-10"
    assert isbn10["valid"] is True
    # ISBN-10 check can be the letter X.
    x_check = text_tool("barcode_check", "barcode 097522980")
    assert x_check["check_digit"] == "X"
    assert x_check["complete"] == "097522980X"
    with pytest.raises(EverydayError):
        text_tool("barcode_check", "barcode 12345")
    with pytest.raises(EverydayError):
        text_tool("barcode_check", "barcode of my book")


def test_cron_explain_fields():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("cron_explain", "cron 30 9 * * 1-5")
    assert got["minute"] == "at minute 30"
    assert got["hour"] == "at hour 9 (9 AM)"
    assert got["day_of_week"] == "Monday to Friday"
    assert "Monday to Friday" in got["output"]
    steps = text_tool("cron_explain", "cron */15 9-17 * jan mon")
    assert steps["minute"] == "every 15 minutes"
    assert steps["month"] == "in January"
    assert steps["day_of_week"] == "on Monday"
    with pytest.raises(EverydayError):
        text_tool("cron_explain", "cron 61 9 * * *")
    with pytest.raises(EverydayError):
        text_tool("cron_explain", "cron @daily")
    with pytest.raises(EverydayError):
        text_tool("cron_explain", "cron 30 9 * *")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("tiffin_bill", "tiffin 26 days, 2 meals a day at ₹70"),
        ("coffee_brew", "coffee 500 ml water, ratio 1:15"),
        ("resin_mix", "resin 600 ml total, ratio 2:1"),
        ("drip_irrigation",
         "drip 200 plants, 2 emitters each, "
         "4 litres an hour each, run 45 minutes"),
        ("library_fine", "library book 12 days late, ₹5 a day"),
        ("excess_baggage",
         "baggage 23 kg allowed, bag 27.5 kg, "
         "₹400 per extra kg"),
        ("barcode_check", "barcode 9780306406157"),
        ("cron_explain", "cron 30 9 * * 1-5"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "cron_explain",
              "text": "cron 30 9 * * 1-5"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("tiffin", "coffee", "resin", "drip",
                 "library", "baggage", "barcode", "cron"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Tiffin bill", "Coffee brew", "Resin mix",
                  "Drip irrigation", "Library fine",
                  "Excess baggage", "Barcode check",
                  "Explain a schedule code"):
        assert label in life
