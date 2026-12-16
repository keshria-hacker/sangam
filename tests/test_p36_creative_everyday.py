"""Phase 36 P36-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend everyday.py +
frontend life.js + feature_tools.py and the wider backend/frontend
for newspaper bill, parking charge, cricket run rate, SMS
segments, candle batch, baker hydration, slow motion and subnet):
newspaper bill with Sunday price/missed days/delivery, parking
charge with part-hour and daily cap, cricket current/required run
rate from overs-and-balls notation, SMS segment count for plain
(GSM-7) and unicode (Hindi/emoji) messages, candle wax/fragrance
batch, baker's percentages both ways, slow-motion playback time,
and IPv4 subnet facts. All local, deterministic, stateless, no AI,
no new route/tool/table. Every rate/price is the user's own
entered number; Sangam refuses plainly instead of inventing one.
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


def _client(tmp_path, monkeypatch, name="p36cre.db"):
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


def _auth(client, username="p36cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_newspaper_bill_sunday_missed_delivery():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "newspaper_bill",
        "newspaper 26 regular days at ₹6, 4 sundays at ₹10, "
        "missed 2 regular days, delivery ₹50")
    # Billed regular 24 x 6 = 144; Sundays 4 x 10 = 40; + 50.
    assert got["billed_regular_days"] == 24
    assert got["regular_charge"] == 144
    assert got["sunday_charge"] == 40
    assert got["delivery"] == 50
    assert got["total"] == 234
    plain = text_tool(
        "newspaper_bill", "newspaper 30 regular days at ₹5.50")
    assert plain["total"] == 165
    assert plain["sunday_charge"] is None
    with pytest.raises(EverydayError):
        text_tool("newspaper_bill",
                  "newspaper 10 regular days at ₹6, "
                  "missed 12 regular days")
    with pytest.raises(EverydayError):
        text_tool("newspaper_bill", "newspaper bill please")


def test_parking_charge_part_hour_and_daily_cap():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "parking_charge",
        "parking 5 hours, ₹40 first 2 hours, "
        "₹20 each extra hour, daily cap ₹150")
    # 40 + 3 x 20 = 100, under the cap.
    assert got["extra_hours"] == 3
    assert got["uncapped"] == 100
    assert got["total"] == 100
    # A part extra hour counts as a whole extra hour.
    part = text_tool(
        "parking_charge",
        "parking 2.5 hours, ₹40 first 2 hours, "
        "₹20 each extra hour")
    assert part["extra_hours"] == 1
    assert part["total"] == 60
    # The daily cap bites; a stay inside the first hours is flat.
    capped = text_tool(
        "parking_charge",
        "parking 10 hours, ₹40 first 2 hours, "
        "₹20 each extra hour, daily cap ₹150")
    assert capped["uncapped"] == 200
    assert capped["total"] == 150
    short = text_tool(
        "parking_charge",
        "parking 1 hour, ₹40 first 2 hours, ₹20 each extra hour")
    assert short["extra_hours"] == 0
    assert short["total"] == 40
    with pytest.raises(EverydayError):
        text_tool("parking_charge",
                  "parking 0 hours, ₹40 first 2 hours, "
                  "₹20 each extra hour")
    with pytest.raises(EverydayError):
        text_tool("parking_charge", "parking near station")


def test_cricket_run_rate_overs_and_balls():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "cricket_run_rate",
        "cricket score 180 for 3, overs 32.3 of 50, target 287")
    # 32.3 overs = 195 balls; 105 left; need 107.
    # Current 180 / 32.5 = 5.54; required 107 / 17.5 = 6.11.
    assert got["balls_bowled"] == 195
    assert got["balls_left"] == 105
    assert got["runs_needed"] == 107
    assert got["wickets_left"] == 7
    assert got["current_run_rate"] == 5.54
    assert got["required_run_rate"] == 6.11
    first = text_tool(
        "cricket_run_rate", "cricket score 120 for 2, overs 20")
    assert first["current_run_rate"] == 6
    assert first["required_run_rate"] is None
    # 32.6 is not a real over: the ball digit runs 0 to 5.
    with pytest.raises(EverydayError):
        text_tool("cricket_run_rate",
                  "cricket score 180 for 3, overs 32.6 of 50")
    with pytest.raises(EverydayError):
        text_tool("cricket_run_rate",
                  "cricket score 300 for 3, overs 40 of 50, "
                  "target 287")
    with pytest.raises(EverydayError):
        text_tool("cricket_run_rate", "cricket score please")


def test_sms_segments_plain_and_unicode():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("sms_segments", "sms: " + "a" * 161)
    # Plain text: 160 in one, then 153 a segment -> 2.
    assert got["encoding"] == "plain"
    assert got["units"] == 161
    assert got["segments"] == 2
    assert got["cost"] is None
    priced = text_tool(
        "sms_segments", "sms ₹0.25 each: " + "a" * 161)
    assert priced["segments"] == 2
    assert priced["cost"] == 0.5
    # Hindi letters make it unicode: 70 in one segment.
    hindi = text_tool("sms_segments", "sms: नमस्ते")
    assert hindi["encoding"] == "unicode"
    assert hindi["segments"] == 1
    long_hindi = text_tool("sms_segments", "sms: " + "न" * 71)
    assert long_hindi["segments"] == 2
    # An emoji counts as two unicode units.
    emoji = text_tool("sms_segments", "sms: 😀")
    assert emoji["units"] == 2
    with pytest.raises(EverydayError):
        text_tool("sms_segments", "sms: ")
    with pytest.raises(EverydayError):
        text_tool("sms_segments", "hello there")


def test_candle_batch_wax_and_fragrance():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "candle_batch",
        "candles 12 jars, 200 g wax each, fragrance 8%, "
        "wax ₹450 per kg, fragrance ₹1200 per kg")
    # Wax 2.4 kg = 1080; fragrance 8% of wax = 192 g,
    # 0.192 kg x 1200 = 230.40; total 1310.40, each 109.20.
    assert got["wax_kg"] == 2.4
    assert got["fragrance_g"] == 192
    assert got["wax_cost"] == 1080
    assert got["fragrance_cost"] == 230.4
    assert got["total"] == 1310.4
    assert got["per_candle"] == 109.2
    plain = text_tool(
        "candle_batch", "candles 4 jars, 150 g wax each")
    assert plain["wax_kg"] == 0.6
    assert plain["fragrance_g"] is None
    assert plain["total"] is None
    with pytest.raises(EverydayError):
        text_tool("candle_batch",
                  "candles 12 jars, 200 g wax each, fragrance 80%")
    with pytest.raises(EverydayError):
        text_tool("candle_batch", "candles for Diwali")


def test_baker_hydration_both_ways():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "baker_hydration",
        "bread flour 500 g, water 350 g, salt 10 g, yeast 5 g")
    assert got["hydration_percent"] == 70
    assert got["salt_percent"] == 2
    assert got["yeast_percent"] == 1
    assert got["dough_g"] == 865
    # Reverse: split a wanted dough weight by the percentages.
    back = text_tool(
        "baker_hydration",
        "bread dough 1000 g, hydration 70%, salt 2%, yeast 1%")
    # Flour is 100 of 173 parts: 578.03 g; water 404.62 g.
    assert back["flour_g"] == 578.03
    assert back["water_g"] == 404.62
    assert back["salt_g"] == 11.56
    assert back["yeast_g"] == 5.78
    with pytest.raises(EverydayError):
        text_tool("baker_hydration",
                  "bread flour 0 g, water 350 g")
    with pytest.raises(EverydayError):
        text_tool("baker_hydration", "bread recipe please")


def test_slow_motion_playback_time():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "slow_motion",
        "slow motion 10 seconds at 240 fps, play at 24 fps")
    # 2400 frames played at 24 fps = 100 seconds, 10x slower.
    assert got["frames"] == 2400
    assert got["playback_seconds"] == 100
    assert got["shown"] == "1:40"
    assert got["slowdown"] == 10
    frames = text_tool(
        "slow_motion",
        "slow motion 960 frames at 120 fps, play at 30 fps")
    assert frames["recorded_seconds"] == 8
    assert frames["playback_seconds"] == 32
    with pytest.raises(EverydayError):
        text_tool("slow_motion",
                  "slow motion 10 seconds at 24 fps, "
                  "play at 240 fps")
    with pytest.raises(EverydayError):
        text_tool("slow_motion", "slow motion video")


def test_subnet_calc_ipv4():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("subnet_calc", "subnet 192.168.1.10/24")
    assert got["network"] == "192.168.1.0"
    assert got["broadcast"] == "192.168.1.255"
    assert got["netmask"] == "255.255.255.0"
    assert got["total_addresses"] == 256
    assert got["usable_addresses"] == 254
    assert got["first_usable"] == "192.168.1.1"
    assert got["last_usable"] == "192.168.1.254"
    mask = text_tool(
        "subnet_calc", "subnet 10.0.0.5 255.255.255.128")
    assert mask["prefix"] == 25
    assert mask["network"] == "10.0.0.0"
    assert mask["usable_addresses"] == 126
    host = text_tool("subnet_calc", "subnet 192.168.1.10/32")
    assert host["total_addresses"] == 1
    assert host["usable_addresses"] == 1
    with pytest.raises(EverydayError):
        text_tool("subnet_calc", "subnet 192.168.1.300/24")
    with pytest.raises(EverydayError):
        text_tool("subnet_calc", "subnet 192.168.1.10/33")
    with pytest.raises(EverydayError):
        text_tool("subnet_calc", "subnet of my wifi")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("newspaper_bill",
         "newspaper 26 regular days at ₹6, 4 sundays at ₹10"),
        ("parking_charge",
         "parking 5 hours, ₹40 first 2 hours, "
         "₹20 each extra hour"),
        ("cricket_run_rate",
         "cricket score 180 for 3, overs 32.3 of 50, "
         "target 287"),
        ("sms_segments", "sms: hello"),
        ("candle_batch", "candles 12 jars, 200 g wax each"),
        ("baker_hydration",
         "bread flour 500 g, water 350 g"),
        ("slow_motion",
         "slow motion 10 seconds at 240 fps, play at 24 fps"),
        ("subnet_calc", "subnet 192.168.1.10/24"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "subnet_calc",
              "text": "subnet 192.168.1.10/24"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("newspaper", "parking", "cricket", "sms",
                 "candle", "baker", "slow motion", "subnet"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Newspaper bill", "Parking charge",
                  "Cricket run rate", "SMS segments",
                  "Candle batch", "Bread hydration",
                  "Slow motion", "Subnet"):
        assert label in life
