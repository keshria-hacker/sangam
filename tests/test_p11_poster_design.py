"""P11-DESIGN: poster depth — real vendored fonts in raster export,
wrap/alignment/line-height controls, more starter layouts, 3x + JPG
export, agent parity for the new options. Provider-free."""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402


def text_design(**layer_overrides):
    layer = {
        "id": "t", "type": "text", "name": "Words", "x": 20, "y": 20,
        "w": 560, "h": 260, "text": "Spring fair", "font": "display",
        "font_size": 72, "bold": False, "italic": False,
        "align": "left", "color": "#262019", "line_height": 1.2,
    }
    layer.update(layer_overrides)
    return {"version": 1, "width": 600, "height": 320,
            "background": "#F3EDE0", "layers": [layer]}


def _render(real_pil, design, **kw):
    from backend.poster_design import render_poster_png, validate_poster_design

    png = render_poster_png(validate_poster_design(design), **kw)
    return real_pil.open(io.BytesIO(png)).convert("RGB")


def _ink_box(img, paper=(0xF3, 0xED, 0xE0)):
    """Bounding box of non-paper pixels, or None."""
    mask = img.convert("L").point(lambda v: 255 if v < 200 else 0)
    return mask.getbbox()


# ------------------------------------------------------------------ fonts

def test_vendored_ttf_fonts_exist_for_raster_export():
    fonts = _ROOT / "mainfiles/frontend/assets/fonts"
    for name in ("Inter-latin.ttf", "Sora-latin.ttf",
                 "JetBrainsMono-latin.ttf"):
        path = fonts / name
        assert path.is_file() and path.stat().st_size > 10_000, name
    katex = _ROOT / "mainfiles/frontend/js/vendor/katex/fonts"
    for name in ("KaTeX_Main-Regular.ttf", "KaTeX_Main-Bold.ttf",
                 "KaTeX_Main-Italic.ttf", "KaTeX_Main-BoldItalic.ttf"):
        assert (katex / name).is_file(), name


def test_png_text_uses_the_chosen_font_role(real_pil):
    renders = {}
    for role in ("display", "body", "serif", "mono"):
        img = _render(real_pil, text_design(font=role))
        assert _ink_box(img) is not None, role
        renders[role] = img.tobytes()
    # Every role draws a visibly different face (not one built-in font).
    assert len(set(renders.values())) == 4


def test_png_bold_and_italic_change_the_ink(real_pil):
    plain = _render(real_pil, text_design(font="body"))
    bold = _render(real_pil, text_design(font="body", bold=True))
    italic = _render(real_pil, text_design(font="body", italic=True))
    serif_italic = _render(
        real_pil, text_design(font="serif", italic=True, bold=True))
    serif_plain = _render(real_pil, text_design(font="serif"))
    assert bold.tobytes() != plain.tobytes()
    assert italic.tobytes() != plain.tobytes()
    assert serif_italic.tobytes() != serif_plain.tobytes()
    # Bold carries more ink than regular at the same size.
    def ink(img):
        return sum(1 for v in img.convert("L").getdata() if v < 200)
    assert ink(bold) > ink(plain)


def test_png_uncovered_characters_do_not_crash(real_pil):
    # Vendored faces are latin subsets: rupee / Devanagari must degrade
    # honestly (fallback face), never crash or drop the whole layer.
    img = _render(real_pil, text_design(text="Price ₹500 — शुभकामनाएँ",
                                        font_size=44))
    assert _ink_box(img) is not None


# ------------------------------------------------------- text controls

def test_align_and_line_height_move_ink(real_pil):
    left = _ink_box(_render(real_pil, text_design(align="left")))
    right = _ink_box(_render(real_pil, text_design(align="right")))
    centre = _ink_box(_render(real_pil, text_design(align="center")))
    assert left[0] < centre[0] < right[0]
    assert right[2] > centre[2] > left[2]

    two_lines = {"text": "First line\nSecond line", "font_size": 48}
    tight = _ink_box(_render(real_pil, text_design(
        line_height=1.0, **two_lines)))
    loose = _ink_box(_render(real_pil, text_design(
        line_height=2.0, **two_lines)))
    assert loose[3] > tight[3] + 30


def test_wrap_control_and_long_word_breaking(real_pil):
    from backend.poster_design import validate_poster_design

    assert validate_poster_design(text_design())["layers"][0]["wrap"] is True
    sentence = " ".join(["welcome"] * 8)
    wrapped = _render(real_pil, text_design(
        text=sentence, font_size=44, w=300, wrap=True))
    unwrapped = _render(real_pil, text_design(
        text=sentence, font_size=44, w=300, wrap=False))
    # Wrapped text flows onto lower lines; unwrapped stays on one line.
    assert _ink_box(wrapped)[3] > _ink_box(unwrapped)[3] + 40

    long_word = _render(real_pil, text_design(
        text="Extraordinarycelebrations", font_size=44, w=260))
    box = _ink_box(long_word)
    assert box[3] > 20 + 44  # broke onto a second line instead of clipping

    # Unwrapped lines run past the box instead of being clipped by it.
    wide = _render(real_pil, text_design(
        text="welcome welcome welcome", font_size=44, w=200, wrap=False))
    assert _ink_box(wide)[2] > 20 + 200 + 40


def test_svg_wrap_toggle_and_serif_stack():
    from backend.poster_design import export_poster_svg, validate_poster_design

    wrapped = export_poster_svg(validate_poster_design(text_design(
        text="one two three four five six seven", font_size=60, w=220)))
    unwrapped = export_poster_svg(validate_poster_design(text_design(
        text="one two three four five six seven", font_size=60, w=220,
        wrap=False)))
    assert wrapped.count("<tspan") > unwrapped.count("<tspan") == 1
    serif = export_poster_svg(validate_poster_design(
        text_design(font="serif")))
    assert "Sangam Serif" in serif


# ------------------------------------------------------------- layouts

def test_starter_layouts_cover_the_asked_kinds():
    from backend.poster_design import STARTER_LAYOUTS, starter_layout_design

    kinds = {entry["id"] for entry in STARTER_LAYOUTS}
    assert {"festival", "quote", "announcement", "birthday", "sale",
            "minimal", "event"} <= kinds
    for kind in kinds:
        design = starter_layout_design(kind, "instagram-portrait")
        assert (design["width"], design["height"]) == (1080, 1350)
        assert any(layer["type"] == "text" and layer["text"].strip()
                   for layer in design["layers"]), kind
        for layer in design["layers"]:
            assert -design["width"] <= layer["x"] <= design["width"]
    # Festival + birthday greetings carry chalk artwork.
    for kind in ("festival", "birthday"):
        design = starter_layout_design(kind, "instagram-square")
        assert any(layer["type"] == "image"
                   and layer["source"]["kind"] == "artwork"
                   for layer in design["layers"]), kind
    # Layouts adapt to a wide preset too.
    wide = starter_layout_design("sale", "facebook-post")
    assert (wide["width"], wide["height"]) == (1200, 630)


def test_starter_layout_text_overrides_and_errors():
    from backend.poster_design import (
        PosterDesignError,
        canonical_poster_content,
        parse_poster_content,
        starter_layout_design,
    )

    design = starter_layout_design(
        "birthday", "instagram-square",
        texts={"Title": "Happy birthday, Asha!"})
    titles = [layer["text"] for layer in design["layers"] if layer["name"] == "Title"]
    assert titles == ["Happy birthday, Asha!"]
    with pytest.raises(PosterDesignError):
        starter_layout_design("nope", "instagram-square")
    with pytest.raises(PosterDesignError):
        starter_layout_design("birthday", "no-such-preset")
    with pytest.raises(PosterDesignError):
        starter_layout_design("birthday", "instagram-square",
                              texts={"No such layer": "x"})

    # Agent shortcut: a layout spec canonicalises to a full design.
    content = canonical_poster_content(json.dumps({
        "layout": "festival", "preset": "story",
        "texts": {"Title": "Happy Diwali"}}))
    parsed = parse_poster_content(content)
    assert (parsed["width"], parsed["height"]) == (1080, 1920)
    assert any(layer.get("text") == "Happy Diwali" for layer in parsed["layers"])
    assert canonical_poster_content(content) == content


# -------------------------------------------------------------- export

def test_export_scale_3x_and_jpg(real_pil):
    from backend.poster_design import (
        PosterDesignError,
        render_poster_jpeg,
        render_poster_png,
        validate_poster_design,
    )

    design = validate_poster_design(text_design())
    img3 = real_pil.open(io.BytesIO(render_poster_png(design, scale=3)))
    assert img3.size == (1800, 960)
    with pytest.raises(PosterDesignError):
        render_poster_png(design, scale=4)

    jpg = render_poster_jpeg(design, scale=2)
    assert jpg[:2] == b"\xff\xd8"  # JPEG magic
    img = real_pil.open(io.BytesIO(jpg))
    assert img.format == "JPEG" and img.size == (1200, 640)

    # Transparent page flattens onto paper white for JPG (no alpha).
    clear = validate_poster_design(text_design())
    clear["background"] = None
    flat = real_pil.open(io.BytesIO(
        render_poster_jpeg(clear))).convert("RGB")
    corner = flat.getpixel((2, 2))
    assert all(channel > 240 for channel in corner)


def test_preset_dimensions_exact_at_scale(real_pil):
    from backend.poster_design import (
        POSTER_PRESETS,
        render_poster_png,
        validate_poster_design,
    )

    for preset in POSTER_PRESETS:
        design = validate_poster_design({
            "version": 1, "width": preset["width"],
            "height": preset["height"], "background": "#F3EDE0",
            "layers": []})
        img = real_pil.open(io.BytesIO(
            render_poster_png(design, scale=2)))
        assert img.size == (preset["width"] * 2, preset["height"] * 2), \
            preset["id"]


def test_export_route_jpg_and_3x(tmp_path, monkeypatch, real_pil):
    # Same isolated-API pattern as tests/test_p10_poster_design.py.
    import asyncio

    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path / 'poster.db'}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "poster_jpg", "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    design = text_design()
    design["width"], design["height"] = 400, 300

    jpg = client.post("/api/posters/export-png", headers=headers, json={
        "design": design, "scale": 3, "format": "jpg"})
    assert jpg.status_code == 200, jpg.text
    assert jpg.headers["content-type"].startswith("image/jpeg")
    assert "poster.jpg" in jpg.headers["content-disposition"]
    assert real_pil.open(io.BytesIO(jpg.content)).size == (1200, 900)

    png = client.post("/api/posters/export-png", headers=headers, json={
        "design": design, "scale": 3})
    assert png.status_code == 200, png.text
    assert real_pil.open(io.BytesIO(png.content)).size == (1200, 900)

    assert client.post("/api/posters/export-png", headers=headers, json={
        "design": design, "scale": 4}).status_code == 422
    assert client.post("/api/posters/export-png", headers=headers, json={
        "design": design, "format": "gif"}).status_code == 422


# ------------------------------------------------------- agent + UI

def test_agent_tool_describes_fonts_layouts_and_wrap():
    from backend.tools import feature_tools as ft

    text = (ft.create_artifact_tool.description + " " + json.dumps(
        ft.create_artifact_tool.parameters)).lower()
    for needle in ("poster", "layout", "festival", "serif", "mono",
                   "line_height", "wrap", "align"):
        assert needle in text, needle


def test_frontend_poster_depth_is_wired():
    js = (_ROOT / "mainfiles/frontend/js/features/design"
          / "poster-canvas.js").read_text(encoding="utf-8")
    for kind in ("festival", "quote", "announcement", "birthday",
                 "sale", "minimal", "event", "blank"):
        assert f'data-poster-template="{kind}"' in js, kind
    for label in ("Download JPG", "Three times as big", "Line spacing",
                  "Wrap words to fit"):
        assert label in js, label
    # The built-in-font disclaimer is gone now that PNG/JPG use the
    # same vendored faces as the editor.
    assert "built-in font" not in js
    assert "Serif (Georgia)" not in js
    fonts_css = (_ROOT / "mainfiles/frontend/assets/fonts"
                 / "fonts.css").read_text(encoding="utf-8")
    assert "Sangam Serif" in fonts_css
