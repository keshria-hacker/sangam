"""Phase 25 P25-CREATIVE-EVERYDAY — creative/everyday depth, no AI.

Audit vs P24 (amount in words, percent, subtitle check, pencil
sketch/posterize), P23 (units, duotone/vignette, WebVTT + subtitle
shift, working days, readability), P22/P21/P20 tools — none
repeated. Verified absent: Indian/binary/spoon units and feet+inches
height in the unit converter (and an honest bigha refusal, since its
size changes by state), a ratio / picture-size helper, Roman
numerals, and fix-dull-photo / trim-plain-edges photo finishing.
All local, deterministic, stateless, no AI, no new route/tool/table.
Voice cloning untouched (flagged). Counts 729/4/0; language held.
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


def _client(tmp_path, monkeypatch, name="p25cre.db"):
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


def _auth(client, username="p25cre_user"):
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


def test_units_indian_binary_spoons_and_height():
    from backend.everyday import EverydayError, text_tool

    # Indian daily units, exact definitions.
    assert text_tool("units", "2 quintal to kg")["value"] == 200
    assert text_tool("units", "1 cent to sqft")["value"] == \
        pytest.approx(435.6)
    assert text_tool("units", "1 guntha to sqft")["value"] == \
        pytest.approx(1089)
    assert text_tool("units", "1 tola to gram")["value"] == \
        pytest.approx(11.6638038)
    # Binary data is exact 1024-based and says so; decimal stays.
    gib = text_tool("units", "1 gib to mib")
    assert gib["value"] == 1024 and "1024" in gib["note"]
    assert text_tool("units", "1 gb to mb")["value"] == 1000
    assert text_tool("units", "8 bit to byte")["value"] == 1
    # Metric spoons for recipes.
    assert text_tool("units", "3 tablespoon to ml")["value"] == 45
    assert text_tool("units", "2 teaspoon to ml")["value"] == 10
    # Height the way people say it.
    height = text_tool("units", "5 ft 6 in to cm")
    assert height["value"] == pytest.approx(167.64)
    assert text_tool("units", "5 feet 6 inches to cm")["value"] == \
        pytest.approx(167.64)
    # Bigha changes size by state: refused plainly, never guessed.
    with pytest.raises(EverydayError, match="bigha"):
        text_tool("units", "1 bigha to sqft")
    with pytest.raises(EverydayError):
        text_tool("units", "5 ft 6 in to kg")   # height is length


def test_ratio_and_picture_size_exact():
    from backend.everyday import EverydayError, text_tool

    pic = text_tool("ratio", "1920x1080")
    assert pic["ratio"] == "16:9" and "16:9" in pic["output"]
    assert pic["megapixels"] == pytest.approx(2.0736)
    resized = text_tool("ratio", "1920x1080 to width 1280")
    assert resized["width"] == 1280 and resized["height"] == 720
    # A resize that cannot be exact says it was rounded.
    odd = text_tool("ratio", "1000x333 to width 500")
    assert odd["height"] == 167 and "round" in odd["note"].lower()
    poster = text_tool("ratio", "3:2 to height 800")
    assert poster["width"] == 1200 and poster["height"] == 800
    marks = text_tool("ratio", "450/600")
    assert marks["ratio"] == "3:4" and marks["percent"] == 75
    third = text_tool("ratio", "1/3")
    assert "≈" in third["output"]      # repeating, never fake-exact
    eighth = text_tool("ratio", "1/8")
    assert "12.5%" in eighth["output"] and "≈" not in eighth["output"]
    with pytest.raises(EverydayError):
        text_tool("ratio", "0x1080")
    with pytest.raises(EverydayError):
        text_tool("ratio", "1920x1080 to width 0")
    with pytest.raises(EverydayError):
        text_tool("ratio", "just words")


def test_roman_numerals_both_ways_strict():
    from backend.everyday import EverydayError, text_tool

    assert text_tool("roman", "2026")["output"] == "MMXXVI"
    assert text_tool("roman", "MMXXVI")["value"] == 2026
    assert text_tool("roman", "49")["output"] == "XLIX"
    assert text_tool("roman", "3999")["output"] == "MMMCMXCIX"
    with pytest.raises(EverydayError):
        text_tool("roman", "0")          # no Roman zero, said plainly
    with pytest.raises(EverydayError):
        text_tool("roman", "4000")       # past the standard range
    with pytest.raises(EverydayError):
        text_tool("roman", "IIII")       # not the standard writing
    with pytest.raises(EverydayError):
        text_tool("roman", "hello")


def test_fix_dull_and_trim_plain_edges_photo():
    from backend.image_ops import UnsupportedOp, edit_by_instruction
    from PIL import Image

    # A washed-out photo: only mid greys. Fixing spreads them out.
    dull = Image.new("RGB", (100, 50))
    for x in range(100):
        for y in range(50):
            dull.putpixel((x, y), (100 + x // 2, 110, 120))
    results, method = edit_by_instruction(
        _png_bytes(dull), "fix dull photo")
    assert "dull" in method or "contrast" in method
    out = Image.open(io.BytesIO(results[0].data)).convert("RGB")
    reds = [out.getpixel((x, 25))[0] for x in range(100)]
    assert min(reds) < 40 and max(reds) > 200

    # Transparency is kept, not stretched or flattened away.
    rgba = Image.new("RGBA", (60, 40), (100, 110, 120, 128))
    for x in range(30, 60):
        for y in range(40):
            rgba.putpixel((x, y), (150, 140, 130, 128))
    results, _ = edit_by_instruction(_png_bytes(rgba), "auto contrast")
    out = Image.open(io.BytesIO(results[0].data)).convert("RGBA")
    assert out.getpixel((5, 5))[3] == 128

    # A screenshot with plain white margins trims to the content.
    shot = Image.new("RGB", (200, 160), (255, 255, 255))
    for x in range(40, 160):
        for y in range(30, 130):
            shot.putpixel((x, y), (20, 40, 90))
    results, method = edit_by_instruction(
        _png_bytes(shot), "trim plain edges")
    assert "trim" in method
    out = Image.open(io.BytesIO(results[0].data))
    assert out.size == (120, 100)

    # Clear margins trim by transparency.
    clear = Image.new("RGBA", (100, 80), (0, 0, 0, 0))
    for x in range(25, 75):
        for y in range(20, 60):
            clear.putpixel((x, y), (200, 30, 30, 255))
    results, _ = edit_by_instruction(_png_bytes(clear), "trim border")
    out = Image.open(io.BytesIO(results[0].data))
    assert out.size == (50, 40)

    # Nothing to trim: same size back, said plainly in the method.
    plain = Image.new("RGB", (50, 50), (255, 255, 255))
    results, method = edit_by_instruction(
        _png_bytes(plain), "trim plain edges")
    out = Image.open(io.BytesIO(results[0].data))
    assert out.size == (50, 50) and "nothing" in method.lower()
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png_bytes(plain),
                            "trim the edges nicely please")


def test_routes_agent_and_ui(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "ratio", "text": "1920x1080 to width 1280"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["height"] == 720

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "roman", "text": "2026"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["output"] == "MMXXVI"

    resp = client.post("/api/everyday/text", headers=headers, json={
        "action": "units", "text": "5 ft 6 in to cm"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["value"] == pytest.approx(167.64)

    assert client.post("/api/everyday/text", json={
        "action": "roman", "text": "2026"}
    ).status_code in (401, 403)

    from backend.tools.feature_tools import edit_photo_tool, everyday_tool_tool
    props = everyday_tool_tool.parameters["properties"]
    for action in ("ratio", "roman"):
        assert action in props["text_action"]["enum"]
    assert "dull" in edit_photo_tool.description
    assert "trim" in edit_photo_tool.description

    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    assert "Ratio / picture size" in life
    assert "Roman numerals" in life
    image_js = (_ROOT / "mainfiles/frontend/js/features/image/image.js"
                ).read_text(encoding="utf-8")
    assert "Fix dull photo" in image_js
    assert "Trim plain edges" in image_js
