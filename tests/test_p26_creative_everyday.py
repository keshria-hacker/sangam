"""Phase 26 P26-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Audit vs P25 (Indian/binary units+height, ratio, Roman, fix-dull/
trim), P24 (amount in words, percent, subtitle check, sketch/
posterize), P23/P22/P21/P20 tools — none repeated. Verified absent:
a monthly-saving (SIP) estimate, clock/time maths, fraction maths,
and warmer/cooler photo finishing. All local, deterministic,
stateless, no AI, no new route/tool/table. Voice cloning untouched
(flagged). Counts 729/4/0; language held.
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


def _client(tmp_path, monkeypatch, name="p26cre.db"):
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


def _auth(client, username="p26cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_monthly_saving_estimate_exact_decimal():
    from backend.everyday import EverydayError, money_tool

    out = money_tool("sip", amount=5000, rate_percent=12, months=120)
    # Independent Decimal annuity-due check (deposit at month start).
    monthly_rate = Decimal(12) / 1200
    expected = (Decimal(5000)
                * ((1 + monthly_rate) ** 120 - 1) / monthly_rate
                * (1 + monthly_rate))
    assert out["invested"] == 600000.0
    assert out["total"] == float(expected.quantize(Decimal("0.01")))
    assert out["gain"] == round(out["total"] - 600000.0, 2)
    assert out["monthly"] == 5000.0 and out["months"] == 120
    assert "not guaranteed" in out["note"]
    assert "start of each month" in out["note"]

    # Zero return is just the deposits added up, no invented growth.
    flat = money_tool("sip", amount=1000, rate_percent=0, months=12)
    assert flat["total"] == 12000.0 and flat["gain"] == 0.0
    # One month at 12% a year: deposit grows one month.
    one = money_tool("sip", amount=10000, rate_percent=12, months=1)
    assert one["total"] == 10100.0
    for bad in ({"amount": 0, "rate_percent": 12, "months": 12},
                {"amount": 1000, "rate_percent": 101, "months": 12},
                {"amount": 1000, "rate_percent": 12, "months": 0},
                {"amount": 1000, "rate_percent": 12, "months": 601}):
        with pytest.raises(EverydayError):
            money_tool("sip", **bad)


def test_clock_time_maths_plain_words():
    from backend.everyday import EverydayError, text_tool

    span = text_tool("time_calc", "9:30 to 17:45")
    assert span["minutes"] == 495
    assert "8 hours 15 minutes" in span["output"]
    assert span["overnight"] is False

    ampm = text_tool("time_calc", "9:30 am to 5:45 pm")
    assert ampm["minutes"] == 495
    # 12-hour edges: 12 am is midnight, 12 pm is noon.
    assert text_tool("time_calc", "12:00 am to 12:00 pm")["minutes"] == 720

    night = text_tool("time_calc", "22:00 to 06:00")
    assert night["minutes"] == 480 and night["overnight"] is True
    assert "next day" in night["output"] + night["note"]

    same = text_tool("time_calc", "9:00 to 9:00")
    assert same["minutes"] == 0

    added = text_tool("time_calc", "9:30 + 2h 15m")
    assert "11:45" in added["output"] and added["day_offset"] == 0
    late = text_tool("time_calc", "23:30 + 1h")
    assert "00:30" in late["output"] and late["day_offset"] == 1
    assert "next day" in late["output"]
    early = text_tool("time_calc", "00:15 - 45 minutes")
    assert "23:30" in early["output"] and early["day_offset"] == -1
    assert "previous day" in early["output"]

    for bad in ("25:00 to 26:00", "9:75 to 10:00", "13:00 pm to 2:00 pm",
                "9:30 + 9999h", "half past nine", "9:30"):
        with pytest.raises(EverydayError):
            text_tool("time_calc", bad)


def test_fraction_maths_exact():
    from backend.everyday import EverydayError, text_tool

    simple = text_tool("fraction", "12/18")
    assert simple["output"].startswith("12/18 = 2/3")
    assert "≈" in simple["output"]  # 0.666... is not fake-exact

    added = text_tool("fraction", "3/4 + 1/6")
    assert "11/12" in added["output"]
    mixed = text_tool("fraction", "1 1/2 + 2 3/4")
    assert "4 1/4" in mixed["output"]
    assert "1/2" in text_tool("fraction", "2/3 * 3/4")["output"]
    whole = text_tool("fraction", "1/2 / 1/4")
    assert whole["output"].endswith("= 2") or "= 2 " in whole["output"]
    assert "1/4" in text_tool("fraction", "3/4 - 1/2")["output"]

    decimal = text_tool("fraction", "0.75 to fraction")
    assert "3/4" in decimal["output"] and "≈" not in decimal["output"]
    percent = text_tool("fraction", "12.5% to fraction")
    assert "1/8" in percent["output"]

    for bad in ("1/0", "1/2 / 0/4", "1/2 +", "three quarters",
                "99999999999999/2"):
        with pytest.raises(EverydayError):
            text_tool("fraction", bad)


def test_warmer_cooler_photo_keeps_transparency():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    img = Image.new("RGBA", (40, 30), (100, 120, 140, 128))
    data = _png_bytes(img)

    results, method = edit_by_instruction(data, "warmer")
    warm = Image.open(io.BytesIO(results[0].data)).convert("RGBA")
    r, g, b, a = warm.getpixel((20, 15))
    assert r > 100 and b < 140 and a == 128
    assert "warm" in method

    results, method = edit_by_instruction(data, "make it cooler")
    cool = Image.open(io.BytesIO(results[0].data)).convert("RGBA")
    r, g, b, a = cool.getpixel((20, 15))
    assert b > 140 and r < 100 and a == 128
    assert "cool" in method

    with pytest.raises(UnsupportedOp):
        edit_by_instruction(data, "warmer and cooler and warmer still")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    sip = client.post("/api/everyday/money", headers=headers, json={
        "action": "sip", "amount": 5000, "rate_percent": 12,
        "months": 120})
    assert sip.status_code == 200, sip.text
    assert sip.json()["invested"] == 600000.0

    clock = client.post("/api/everyday/text", headers=headers, json={
        "action": "time_calc", "text": "9:30 to 17:45"})
    assert clock.status_code == 200, clock.text
    assert clock.json()["minutes"] == 495

    frac = client.post("/api/everyday/text", headers=headers, json={
        "action": "fraction", "text": "3/4 + 1/6"})
    assert frac.status_code == 200, frac.text
    assert "11/12" in frac.json()["output"]

    unauth = client.post("/api/everyday/text", json={
        "action": "fraction", "text": "1/2"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import (
        edit_photo_tool,
        everyday_tool_tool,
    )
    props = everyday_tool_tool.parameters["properties"]
    assert "sip" in props["money_action"]["enum"]
    assert "time_calc" in props["text_action"]["enum"]
    assert "fraction" in props["text_action"]["enum"]
    assert "monthly saving" in everyday_tool_tool.description
    assert "warmer" in edit_photo_tool.description

    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    assert "Monthly saving estimate (SIP)" in life
    assert "Time between / add time (9:30 to 17:45)" in life
    assert "Fractions (3/4 + 1/6)" in life
    image_js = (_ROOT / "mainfiles/frontend/js/features/image/image.js"
                ).read_text(encoding="utf-8")
    assert "Warmer" in image_js and "Cooler" in image_js
