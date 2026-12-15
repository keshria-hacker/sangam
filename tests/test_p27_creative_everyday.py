"""Phase 27 P27-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Probe-first: money maths used float + banker's rounding, so parts
did not add to totals (GST on 10.15 at 10% showed tax 1.01 and
total 11.17; 10.15+1.01 != 11.17; EMI x months != total paid).
Fixed to exact Decimal paise, half-up, parts summing to totals.
Verified absent before adding: fuel/mileage + trip cost,
electricity use/cost, marks/attendance, scan-look photo.
All local, deterministic, stateless, no AI, no new route/tool/
table. Voice cloning untouched (flagged). Counts 729/4/0.
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
from decimal import Decimal
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield


_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="p27cre.db"):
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


def _auth(client, username="p27cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _d(value):
    return Decimal(str(value))


def test_money_parts_sum_exactly_half_up_paise():
    from backend.everyday import money_tool

    gst = money_tool("gst_add", amount=10.15, rate_percent=10)
    assert gst["tax"] == 1.02 and gst["total"] == 11.17
    assert _d(gst["base"]) + _d(gst["tax"]) == _d(gst["total"])

    removed = money_tool("gst_remove", amount=11.17, rate_percent=10)
    assert _d(removed["base"]) + _d(removed["tax"]) == _d(removed["total"])

    disc = money_tool("discount", amount=10.15, rate_percent=10)
    assert disc["saved"] == 1.02 and disc["total"] == 9.13
    assert _d(disc["saved"]) + _d(disc["total"]) == Decimal("10.15")

    # Half a paise rounds up, never banker's/float-down.
    half = money_tool("gst_add", amount=2.675, rate_percent=100)
    assert half["base"] == 2.68 and half["tax"] == 2.68
    assert half["total"] == 5.36

    loan = money_tool("loan", amount=100000, rate_percent=10, months=12)
    assert _d(loan["monthly_payment"]) * 12 == _d(loan["total_paid"])
    assert _d(loan["total_paid"]) - Decimal(100000) == \
        _d(loan["total_interest"])
    assert loan["yearly"][-1]["still_owed"] == 0.0
    assert _d(loan["yearly"][-1]["paid_so_far"]) == _d(loan["total_paid"])

    zero = money_tool("loan", amount=1000, rate_percent=0, months=3)
    assert _d(zero["monthly_payment"]) * 3 == _d(zero["total_paid"])

    interest = money_tool("interest", amount=10000, rate_percent=10,
                          months=12)
    assert interest["total"] == 11000.0
    assert _d(interest["total"]) - Decimal(10000) == _d(interest["interest"])

    cur = money_tool("currency", amount=10.15, rate=83.255,
                     from_currency="USD", to_currency="INR")
    assert cur["total"] == 845.04  # 845.03825 half-up paise


def test_fuel_mileage_trip_cost_and_budget():
    from backend.everyday import EverydayError, text_tool

    mileage = text_tool("fuel", "450 km in 15 litres")
    assert mileage["km_per_litre"] == 30.0
    assert "30" in mileage["output"] and "km" in mileage["output"]

    trip = text_tool("fuel", "450 km at 15 km/l, petrol ₹105/litre")
    assert trip["litres"] == 30.0 and trip["cost"] == 3150.0

    budget = text_tool("fuel", "₹2000 at ₹105/litre, 15 km/l")
    assert budget["litres"] == 19.05
    assert abs(budget["distance_km"] - 285.71) < 0.01

    plain = text_tool("fuel", "300 km at 20 km per litre")
    assert plain["litres"] == 15.0 and "cost" not in plain

    for bad in ("450 km in 0 litres", "0 km in 15 litres",
                "450 km at 0 km/l", "petrol price today",
                "450 km", "₹2000 at ₹0/litre, 15 km/l"):
        with pytest.raises(EverydayError):
            text_tool("fuel", bad)


def test_electricity_units_and_appliance_cost():
    from backend.everyday import EverydayError, text_tool

    bill = text_tool("electricity", "250 units at ₹7.50 per unit")
    assert bill["units_kwh"] == 250.0 and bill["cost"] == 1875.0
    assert "slab" in bill["note"].lower()

    fan = text_tool("electricity",
                    "75 W for 10 hours a day for 30 days at ₹7.50/unit")
    assert fan["units_kwh"] == 22.5 and fan["cost"] == 168.75

    ac = text_tool("electricity", "1.5 kW for 8 hours")
    assert ac["units_kwh"] == 12.0 and "cost" not in ac
    assert "nameplate" in ac["note"].lower() or \
        "label" in ac["note"].lower()

    for bad in ("0 units at ₹7", "250 units at ₹0",
                "1500 W for 0 hours", "electricity bill please",
                "999999999 W for 99999 hours"):
        with pytest.raises(EverydayError):
            text_tool("electricity", bad)


def test_marks_average_percent_and_attendance():
    from backend.everyday import EverydayError, text_tool

    scores = text_tool("marks", "85/100, 42/50, 78/100")
    assert scores["total"] == 205.0 and scores["maximum"] == 250.0
    assert scores["percent"] == 82.0

    plain = text_tool("marks", "85, 90, 78, 92")
    assert plain["total"] == 345.0 and plain["average"] == 86.25
    assert "percent" not in plain  # no maximum given, none invented

    single = text_tool("marks", "450/500")
    assert single["percent"] == 90.0

    safe = text_tool("marks", "attended 68 of 80, need 75%")
    assert safe["percent"] == 85.0 and safe["can_miss"] == 10

    behind = text_tool("marks", "attended 50 of 80, need 75%")
    assert behind["must_attend_next"] == 40

    exact = text_tool("marks", "attended 60 of 80, need 75%")
    assert exact["can_miss"] == 0

    impossible = text_tool("marks", "attended 79 of 80, need 100%")
    assert impossible["must_attend_next"] is None
    assert "cannot" in impossible["output"].lower() or \
        "not possible" in impossible["output"].lower()

    for bad in ("110/100", "85/0", "attended 90 of 80, need 75%",
                "attended 68 of 80, need 101%", "marks please", ""):
        with pytest.raises(EverydayError):
            text_tool("marks", bad)


def test_scan_look_photo_black_on_white():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    img = Image.new("RGB", (60, 40), (210, 205, 190))  # dull paper
    for x in range(10, 50):  # dark writing line
        for y in range(18, 22):
            img.putpixel((x, y), (40, 40, 45))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    results, method = edit_by_instruction(buf.getvalue(), "scan look")
    out = Image.open(io.BytesIO(results[0].data)).convert("RGB")
    assert out.getpixel((2, 2)) == (255, 255, 255)
    assert out.getpixel((30, 20)) == (0, 0, 0)
    assert "scan" in method

    results, _ = edit_by_instruction(buf.getvalue(),
                                     "make it look like a document scan")
    assert results

    with pytest.raises(UnsupportedOp):
        edit_by_instruction(buf.getvalue(), "scan look and sepia both")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    gst = client.post("/api/everyday/money", headers=headers, json={
        "action": "gst_add", "amount": 10.15, "rate_percent": 10})
    assert gst.status_code == 200, gst.text
    assert gst.json()["tax"] == 1.02

    for action, text in (("fuel", "450 km in 15 litres"),
                         ("electricity", "250 units at ₹7.50 per unit"),
                         ("marks", "450/500")):
        resp = client.post("/api/everyday/text", headers=headers,
                           json={"action": action, "text": text})
        assert resp.status_code == 200, resp.text
        assert resp.json()["ok"] is True

    unauth = client.post("/api/everyday/text", json={
        "action": "fuel", "text": "450 km in 15 litres"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import (
        edit_photo_tool,
        everyday_tool_tool,
    )
    props = everyday_tool_tool.parameters["properties"]
    for action in ("fuel", "electricity", "marks"):
        assert action in props["text_action"]["enum"]
    assert "fuel" in everyday_tool_tool.description
    assert "attendance" in everyday_tool_tool.description
    assert "scan look" in edit_photo_tool.description

    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    assert "Fuel &amp; mileage (450 km in 15 litres)" in life
    assert "Electricity (250 units at ₹7.50)" in life
    assert "Marks &amp; attendance (450/500)" in life
    image_js = (_ROOT / "mainfiles/frontend/js/features/image/image.js"
                ).read_text(encoding="utf-8")
    assert "Scan look" in image_js
