"""Phase 35 P35-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend everyday.py +
frontend life.js and the wider backend/frontend for auto fare,
parcel/courier slabs, catering plates, fees instalments, frame
moulding, timelapse, voiceover timing and chmod): auto fare from
an entered fare chart, parcel charge by weight slab, catering
plates with extra plates and advance, fees in exact-paise
instalments, picture-frame moulding length and cost, timelapse
frames/clip/storage, voiceover speaking time, and chmod
octal/symbolic explanation. All local, deterministic, stateless,
no AI, no new route/tool/table. Every rate/price is the user's
own entered number; Sangam refuses plainly instead of inventing
one. Password maker stays out of the agent tool. Counts 729/4/0.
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


def _client(tmp_path, monkeypatch, name="p35cre.db"):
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


def _auth(client, username="p35cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_auto_fare_from_entered_chart():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "auto_fare",
        "auto ₹30 first 1.5 km, ₹15 per km, trip 7 km, "
        "waiting 10 minutes at ₹2 a minute")
    # Extra 5.5 km x 15 = 82.50; waiting 10 x 2 = 20.
    assert got["base_fare"] == 30
    assert got["extra_km"] == 5.5
    assert got["distance_charge"] == 82.5
    assert got["waiting_charge"] == 20
    assert got["total"] == 132.5
    assert "132.5" in got["output"]
    # Trip inside the first distance: base fare only.
    short = text_tool(
        "auto_fare", "auto ₹30 first 1.5 km, ₹15 per km, trip 1 km")
    assert short["extra_km"] == 0
    assert short["total"] == 30
    assert short["waiting_charge"] is None
    with pytest.raises(EverydayError):
        text_tool("auto_fare",
                  "auto ₹30 first 1.5 km, ₹15 per km, trip 0 km")
    with pytest.raises(EverydayError):
        text_tool("auto_fare", "auto fare please")


def test_parcel_charge_by_weight_slab():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "parcel_charge",
        "parcel 2.5 kg, ₹80 first 500 g, ₹40 each extra 500 g")
    # 2500 g = 5 slabs; 80 + 4 x 40 = 240.
    assert got["slabs"] == 5
    assert got["extra_slabs"] == 4
    assert got["total"] == 240
    # Part slab counts as a whole slab; gram weight form works.
    part = text_tool(
        "parcel_charge",
        "parcel 750 g, ₹80 first 500 g, ₹40 each extra 500 g")
    assert part["slabs"] == 2
    assert part["total"] == 120
    # Differing slab sizes are refused, not guessed.
    with pytest.raises(EverydayError):
        text_tool("parcel_charge",
                  "parcel 2 kg, ₹80 first 500 g, "
                  "₹40 each extra 1 kg")
    with pytest.raises(EverydayError):
        text_tool("parcel_charge", "parcel 0 kg, ₹80 first 500 g, "
                  "₹40 each extra 500 g")


def test_catering_plates_extra_and_advance():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "catering_plates",
        "catering 200 plates, ₹350 a plate, extra 10%, "
        "advance ₹20000")
    # Extra 20 whole plates; 220 x 350 = 77,000; balance 57,000.
    assert got["extra_plates"] == 20
    assert got["total_plates"] == 220
    assert got["total"] == 77000
    assert got["balance"] == 57000
    # Extra plates round up to whole plates.
    odd = text_tool(
        "catering_plates",
        "catering 95 plates, ₹300 a plate, extra 10%")
    assert odd["extra_plates"] == 10
    assert odd["total"] == 31500
    assert odd["balance"] is None
    with pytest.raises(EverydayError):
        text_tool("catering_plates",
                  "catering 10 plates, ₹300 a plate, "
                  "advance ₹5000")
    with pytest.raises(EverydayError):
        text_tool("catering_plates", "catering for a wedding")


def test_fees_instalments_exact_paise():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "fees_instalments",
        "fees ₹48000, 4 instalments, admission ₹5000")
    assert got["instalments"] == [12000, 12000, 12000, 12000]
    assert got["first_payment"] == 17000
    assert got["total"] == 53000
    # Paise remainder lands on the first instalments; sum exact.
    odd = text_tool("fees_instalments",
                    "fees ₹10000, 3 instalments")
    assert odd["instalments"] == [3333.34, 3333.33, 3333.33]
    assert round(sum(odd["instalments"]), 2) == 10000
    assert odd["first_payment"] == 3333.34
    with pytest.raises(EverydayError):
        text_tool("fees_instalments", "fees ₹10000, 0 instalments")
    with pytest.raises(EverydayError):
        text_tool("fees_instalments", "school fees")


def test_frame_moulding_length_and_cost():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "frame_moulding",
        "frame picture 12 inch x 18 inch, border 2 inch, "
        "₹150 per foot, waste 10%")
    # Outer 16 x 22 inch; perimeter 76 inch = 6.333 ft;
    # with 10% waste 6.9667 ft; x 150 = 1,045 exactly.
    assert got["outer_width_inch"] == 16
    assert got["outer_height_inch"] == 22
    assert got["perimeter_feet"] == 6.33
    assert got["moulding_feet"] == 6.97
    assert got["cost"] == 1045
    # No border, no waste: perimeter only.
    plain = text_tool(
        "frame_moulding",
        "frame picture 12 inch x 12 inch, ₹100 per foot")
    assert plain["perimeter_feet"] == 4
    assert plain["cost"] == 400
    with pytest.raises(EverydayError):
        text_tool("frame_moulding",
                  "frame picture 0 inch x 12 inch, ₹100 per foot")
    with pytest.raises(EverydayError):
        text_tool("frame_moulding", "frame my photo")


def test_timelapse_frames_clip_and_storage():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "timelapse",
        "timelapse 2 hours, photo every 5 seconds, "
        "each photo 8 MB, video 24 fps")
    # First frame at the start: 7200/5 + 1 = 1,441 frames;
    # clip 1441/24 = 60.04 s; storage 1441 x 8 = 11,528 MB.
    assert got["frames"] == 1441
    assert got["clip_seconds"] == 60.04
    assert got["storage_mb"] == 11528
    assert got["storage_gb"] == 11.53
    minutes = text_tool(
        "timelapse", "timelapse 90 minutes, photo every 10 seconds")
    assert minutes["frames"] == 541
    assert minutes["clip_seconds"] is None
    assert minutes["storage_mb"] is None
    with pytest.raises(EverydayError):
        text_tool("timelapse",
                  "timelapse 1 minutes, photo every 90 seconds")
    with pytest.raises(EverydayError):
        text_tool("timelapse", "timelapse of sunset")


def test_voiceover_time_from_entered_pace():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "voiceover_time",
        "voiceover 900 words, 140 words a minute, "
        "6 pauses of 2 seconds")
    # Speaking 900/140 min = 385.71 s; pauses 12 s;
    # total 397.71 s = 6:38 rounded.
    assert got["speaking_seconds"] == 385.71
    assert got["pause_seconds"] == 12
    assert got["total_seconds"] == 397.71
    assert got["shown"] == "6:38"
    plain = text_tool(
        "voiceover_time", "voiceover 300 words, 150 words a minute")
    assert plain["shown"] == "2:00"
    assert plain["pause_seconds"] is None
    with pytest.raises(EverydayError):
        text_tool("voiceover_time",
                  "voiceover 900 words, 20 words a minute")
    with pytest.raises(EverydayError):
        text_tool("voiceover_time", "voiceover for my video")


def test_chmod_octal_and_symbolic():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("chmod_calc", "chmod 750")
    assert got["octal"] == "750"
    assert got["symbolic"] == "rwxr-x---"
    assert "read" in got["owner"]
    assert got["others"] == "no access"
    back = text_tool("chmod_calc", "chmod rwxr-x---")
    assert back["octal"] == "750"
    # Special bits both ways.
    suid = text_tool("chmod_calc", "chmod 4755")
    assert suid["symbolic"] == "rwsr-xr-x"
    sticky = text_tool("chmod_calc", "chmod rwxrwxrwt")
    assert sticky["octal"] == "1777"
    assert "does not change" in got["note"]
    with pytest.raises(EverydayError):
        text_tool("chmod_calc", "chmod 789")
    with pytest.raises(EverydayError):
        text_tool("chmod_calc", "chmod rwx")
    with pytest.raises(EverydayError):
        text_tool("chmod_calc", "chmod everything")


def test_routes_agent_and_ui_labels(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("auto_fare",
         "auto ₹30 first 1.5 km, ₹15 per km, trip 7 km"),
        ("parcel_charge",
         "parcel 2.5 kg, ₹80 first 500 g, ₹40 each extra 500 g"),
        ("catering_plates", "catering 200 plates, ₹350 a plate"),
        ("fees_instalments", "fees ₹48000, 4 instalments"),
        ("frame_moulding",
         "frame picture 12 inch x 18 inch, ₹150 per foot"),
        ("timelapse",
         "timelapse 2 hours, photo every 5 seconds"),
        ("voiceover_time",
         "voiceover 900 words, 140 words a minute"),
        ("chmod_calc", "chmod 750"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "auto_fare",
              "text": "auto ₹30 first 1.5 km, ₹15 per km, trip 7 km"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description.lower()
    for word in ("auto fare", "parcel", "catering", "instalment",
                 "frame", "timelapse", "voiceover", "chmod"):
        assert word in desc
    # Password maker must never become an agent tool.
    assert "password" not in enum

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Auto fare", "Parcel charge", "Catering plates",
                  "Fees instalments", "Frame moulding",
                  "Timelapse", "Voiceover time", "Chmod"):
        assert label in life
