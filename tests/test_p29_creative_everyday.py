"""Phase 29 P29-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Verified absent before adding (searched backend + frontend):
print size / DPI maths, curtain fabric, knitting gauge, garden
bed spacing/soil, music tempo, water-tank litres, mirror-half
photo art. (Recipe/paint/travel/pay/tip/subtitle/passport and
earlier tools already exist and are not rebuilt.) All local,
deterministic, stateless, no AI, no new route/tool/table. Voice
cloning / FaceSwap untouched (flagged). Counts 729/4/0.
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield


_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="p29cre.db"):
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


def _auth(client, username="p29cre_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_print_size_pixels_inches_and_paper():
    from backend.everyday import EverydayError, text_tool

    photo = text_tool("print_size", "3000x2000 pixels at 300 dpi")
    assert photo["width_in"] == 10
    assert photo["height_in"] == 6.67
    assert "25.4" in photo["output"] and "16.93" in photo["output"]
    assert "margin" in photo["note"].lower()

    want = text_tool("print_size", "6x4 inch at 300 dpi")
    assert (want["width_px"], want["height_px"]) == (1800, 1200)

    a4 = text_tool("print_size", "a4 at 300 dpi")
    assert (a4["width_px"], a4["height_px"]) == (2480, 3508)
    assert "210" in a4["output"] and "297" in a4["output"]

    cm = text_tool("print_size", "15x10 cm at 300 dpi")
    assert (cm["width_px"], cm["height_px"]) == (1772, 1181)

    for bad in ("3000x2000 pixels", "0x2000 pixels at 300 dpi",
                "3000x2000 pixels at 0 dpi", "a4 at 99999 dpi",
                "poster at 300 dpi"):
        with pytest.raises(EverydayError):
            text_tool("print_size", bad)


def test_curtain_fabric_panels_and_length():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "fabric",
        "window 6 ft wide, 7 ft drop, fabric 54 inch wide, "
        "fullness 2, hem 6 inch")
    # Need 12 ft of width; 54-inch fabric -> 3 panels; each
    # panel 7 ft 6 in -> 22.5 ft = 6.86 m of fabric in total.
    assert got["panels"] == 3
    assert got["fabric_metres"] == 6.86
    assert "3 panel" in got["output"]
    assert "pattern" in got["note"].lower()

    plain = text_tool(
        "fabric", "window 2 m wide, 2.4 m drop, fabric 1.4 m wide")
    # Fullness 2 assumed and named; no hem added unless entered.
    assert plain["panels"] == 3
    assert "fullness 2" in plain["output"]
    assert "hem" in plain["note"].lower()

    for bad in ("window 6 ft wide, fabric 54 inch wide",
                "window 0 ft wide, 7 ft drop, fabric 54 inch wide",
                "window 6 ft wide, 7 ft drop, fabric 54 inch wide, "
                "fullness 9",
                "window 6 ft wide, 7 ft drop, fabric 54 inch wide, "
                "pattern repeat 12 inch"):
        with pytest.raises(EverydayError):
            text_tool("fabric", bad)


def test_knitting_gauge_stitches_and_rows():
    from backend.everyday import EverydayError, text_tool

    got = text_tool(
        "knitting",
        "20 stitches and 28 rows per 10 cm, want 50 cm wide "
        "and 60 cm long")
    assert got["stitches"] == 100
    assert got["rows"] == 168
    assert "repeat" in got["note"].lower()

    width_only = text_tool(
        "knitting", "20 stitches per 4 inch, want 20 inch wide")
    assert width_only["stitches"] == 100
    assert "rows" not in width_only

    rounded = text_tool(
        "knitting", "21 stitches per 10 cm, want 45 cm wide")
    assert rounded["stitches"] == 95  # 94.5 rounded, and named
    assert "94.5" in rounded["output"]

    for bad in ("20 stitches per 10 cm",
                "0 stitches per 10 cm, want 50 cm wide",
                "20 stitches per 10 cm, want 0 cm wide",
                "20 stitches and 28 rows per 10 cm, want 50 cm wide"):
        with pytest.raises(EverydayError):
            text_tool("knitting", bad)


def test_garden_bed_plants_and_soil():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("garden", "bed 10 ft x 4 ft, spacing 12 inch")
    assert (got["along"], got["across"], got["plants"]) == (10, 4, 40)
    assert "soil_litres" not in got

    soil = text_tool(
        "garden",
        "bed 10 ft x 4 ft, spacing 12 inch, soil depth 6 inch")
    assert soil["soil_litres"] == 566.34
    assert "20" in soil["output"]  # cubic feet beside litres
    assert "settle" in soil["note"].lower()

    metric = text_tool("garden", "bed 3 m x 1.2 m, spacing 30 cm")
    assert (metric["along"], metric["across"]) == (10, 4)

    for bad in ("bed 10 ft x 4 ft",
                "bed 10 ft x 4 ft, spacing 0 inch",
                "bed 1 ft x 1 ft, spacing 24 inch",
                "bed 10 ft x 4 ft, spacing 12 inch, "
                "soil depth 0 inch"):
        with pytest.raises(EverydayError):
            text_tool("garden", bad)


def test_music_tempo_bars_and_reverse():
    from backend.everyday import EverydayError, text_tool

    got = text_tool("tempo", "120 bpm, 32 bars, 4 beats per bar")
    assert got["beats"] == 128
    assert got["seconds"] == 64
    assert got["beat_ms"] == 500
    assert "1 minute 4 seconds" in got["output"]

    plain = text_tool("tempo", "120 bpm")
    assert plain["beat_ms"] == 500
    assert "250" in plain["output"]  # eighth-note delay

    back = text_tool("tempo", "420 beats in 3 minutes 30 seconds")
    assert back["bpm"] == 120

    for bad in ("0 bpm", "9999 bpm", "120 bpm, 32 bars",
                "0 beats in 60 seconds", "fast tempo"):
        with pytest.raises(EverydayError):
            text_tool("tempo", bad)


def test_water_tank_litres_and_fill_time():
    from backend.everyday import EverydayError, text_tool

    box = text_tool("tank", "tank 4 ft x 3 ft x 3 ft")
    assert box["litres"] == 1019.41
    assert "inside" in box["note"].lower()

    round_tank = text_tool(
        "tank", "round tank diameter 4 ft, height 3 ft")
    assert round_tank["litres"] == 1067.52
    assert "about" in round_tank["output"].lower()

    fill = text_tool(
        "tank",
        "tank 4 ft x 3 ft x 3 ft, fills at 20 litres per minute")
    assert fill["fill_minutes"] == 50.97

    metric = text_tool("tank", "tank 1 m x 1 m x 1 m")
    assert metric["litres"] == 1000

    for bad in ("tank 4 ft x 3 ft", "tank 0 ft x 3 ft x 3 ft",
                "round tank diameter 4 ft",
                "tank 4 ft x 3 ft x 3 ft, fills at 0 litres "
                "per minute"):
        with pytest.raises(EverydayError):
            text_tool("tank", bad)


def test_mirror_half_photo_art():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    img = Image.new("RGB", (4, 2))
    img.putdata([(255, 0, 0), (0, 255, 0), (0, 0, 255),
                 (255, 255, 0)] * 2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    out, method = edit_by_instruction(buf.getvalue(), "mirror art")
    result = Image.open(io.BytesIO(out[0].data))
    assert result.size == (4, 2)
    # Left half (red, green) mirrored onto the right: green, red.
    assert [result.getpixel((x, 0)) for x in range(4)] == [
        (255, 0, 0), (0, 255, 0), (0, 255, 0), (255, 0, 0)]
    assert "mirror" in method.lower()

    out, _ = edit_by_instruction(buf.getvalue(), "mirror right half")
    result = Image.open(io.BytesIO(out[0].data))
    # Right half (blue, yellow) mirrored onto the left.
    assert [result.getpixel((x, 0)) for x in range(4)] == [
        (255, 255, 0), (0, 0, 255), (0, 0, 255), (255, 255, 0)]

    # Odd width: the centre column stays where it was.
    odd = Image.new("RGB", (5, 1))
    odd.putdata([(10, 0, 0), (20, 0, 0), (30, 0, 0),
                 (40, 0, 0), (50, 0, 0)])
    buf = io.BytesIO()
    odd.save(buf, format="PNG")
    out, _ = edit_by_instruction(buf.getvalue(), "mirror left half")
    result = Image.open(io.BytesIO(out[0].data))
    assert [result.getpixel((x, 0))[0] for x in range(5)] == [
        10, 20, 30, 20, 10]

    with pytest.raises(UnsupportedOp):
        edit_by_instruction(buf.getvalue(), "mirror art with sparkles")


def test_routes_agent_and_ui_wiring(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    cases = [
        ("print_size", "a4 at 300 dpi"),
        ("fabric", "window 6 ft wide, 7 ft drop, "
                   "fabric 54 inch wide"),
        ("knitting", "20 stitches per 10 cm, want 50 cm wide"),
        ("garden", "bed 10 ft x 4 ft, spacing 12 inch"),
        ("tempo", "120 bpm"),
        ("tank", "tank 4 ft x 3 ft x 3 ft"),
    ]
    for action, text in cases:
        resp = client.post(
            "/api/everyday/text", headers=headers,
            json={"action": action, "text": text})
        assert resp.status_code == 200, (action, resp.text)
        assert resp.json()["ok"] is True
    unauth = client.post(
        "/api/everyday/text",
        json={"action": "tempo", "text": "120 bpm"})
    assert unauth.status_code in (401, 403)

    from backend.tools.feature_tools import FEATURE_TOOLS

    tools = {tool.name: tool for tool in FEATURE_TOOLS}
    enum = tools["everyday_tool"].parameters["properties"][
        "text_action"]["enum"]
    for action, _text in cases:
        assert action in enum
    desc = tools["everyday_tool"].description
    for word in ("print size", "curtain", "knitting", "garden",
                 "tempo", "tank"):
        assert word in desc.lower()
    assert "mirror" in tools["edit_photo"].description.lower()

    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    for label in ("Print size", "Curtain fabric", "Knitting",
                  "Garden bed", "Music tempo", "Water tank"):
        assert label in life
    image_js = (_ROOT / "mainfiles/frontend/js/features/image"
                / "image.js").read_text(encoding="utf-8")
    assert "Mirror art" in image_js
