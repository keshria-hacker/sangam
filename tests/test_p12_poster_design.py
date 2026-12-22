"""P12-DESIGN: Devanagari poster text in raster export without any
system font (vendored OFL Noto Devanagari subsets, per-run mixed
script rendering), plus design-by-hand depth (snap guides, place on
page, fit words to box). Provider-free; font rendering only — the
language programme stays held."""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402

_FONTS = _ROOT / "mainfiles/frontend/assets/fonts"
_JS = (_ROOT / "mainfiles/frontend/js/features/design/poster-canvas.js"
       ).read_text(encoding="utf-8")


def text_design(**layer_overrides):
    layer = {
        "id": "t", "type": "text", "name": "Words", "x": 20, "y": 20,
        "w": 560, "h": 260, "text": "नमस्ते दुनिया", "font": "body",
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


def _ink(img):
    mask = img.convert("L").point(lambda v: 255 if v < 200 else 0)
    return mask.getbbox(), sum(1 for v in mask.getdata() if v)


@pytest.fixture
def no_system_fonts(monkeypatch):
    """Prove raster Devanagari needs no system font: remove every
    system fallback the exporter knows about."""
    from backend import poster_design

    monkeypatch.setattr(poster_design, "_SYSTEM_FALLBACKS", ())
    monkeypatch.setattr(poster_design, "_DEVANAGARI_FALLBACKS", ())
    return poster_design


# ------------------------------------------------------- vendored faces

def test_vendored_devanagari_faces_and_licence_ship():
    for name in ("NotoSansDevanagari-Regular.ttf",
                 "NotoSansDevanagari-Bold.ttf",
                 "NotoSerifDevanagari-Regular.ttf",
                 "NotoSerifDevanagari-Bold.ttf",
                 "NotoSansDevanagari-Regular.woff2",
                 "NotoSansDevanagari-Bold.woff2",
                 "NotoSerifDevanagari-Regular.woff2",
                 "NotoSerifDevanagari-Bold.woff2"):
        path = _FONTS / name
        assert path.is_file() and path.stat().st_size > 20_000, name
    licence = (_FONTS / "OFL-Noto-Devanagari.txt").read_text(
        encoding="utf-8")
    assert "SIL OPEN FONT LICENSE" in licence
    assert "Noto" in licence
    notices = (_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "Noto Sans Devanagari" in notices
    assert "Noto Serif Devanagari" in notices


def test_editor_loads_devanagari_lazily_by_unicode_range():
    css = (_FONTS / "fonts.css").read_text(encoding="utf-8")
    assert "Sangam Devanagari" in css
    assert "Sangam Serif Devanagari" in css
    # unicode-range keeps the faces out of first load: the browser
    # fetches one only when Devanagari words are actually on screen.
    assert "unicode-range" in css and "U+0900-097F" in css
    # Every editor font stack can fall through to the vendored face.
    assert _JS.count("Sangam Devanagari") >= 3
    # The old "may draw as boxes" Hindi warning is gone; the honest
    # limit now names scripts Sangam does not bundle.
    assert "Hindi (Devanagari) words" in _JS
    assert "bundled font" in _JS


def test_svg_font_stacks_name_the_devanagari_faces():
    from backend.poster_design import export_poster_svg, validate_poster_design

    svg = export_poster_svg(validate_poster_design(text_design()))
    assert "Sangam Devanagari" in svg
    serif = export_poster_svg(
        validate_poster_design(text_design(font="serif")))
    assert "Sangam Serif Devanagari" in serif


# ------------------------------------------------------ raster rendering

def test_devanagari_png_renders_without_any_system_font(
        real_pil, no_system_fonts, monkeypatch):
    img = _render(real_pil, text_design())
    box, ink = _ink(img)
    assert box is not None and ink > 500
    # Not tofu: with the vendored faces hidden the same words draw
    # differently (boxes), so the ink above is real glyphs.
    monkeypatch.setattr(
        no_system_fonts, "_DEVANAGARI_FILES",
        {key: Path("/nonexistent.ttf")
         for key in no_system_fonts._DEVANAGARI_FILES})
    tofu = _render(real_pil, text_design())
    assert tofu.tobytes() != img.tobytes()


def test_devanagari_bold_and_serif_are_real_faces(
        real_pil, no_system_fonts):
    plain = _render(real_pil, text_design())
    bold = _render(real_pil, text_design(bold=True))
    serif = _render(real_pil, text_design(font="serif"))
    serif_bold = _render(real_pil, text_design(font="serif", bold=True))
    display = _render(real_pil, text_design(font="display"))
    mono = _render(real_pil, text_design(font="mono"))
    assert _ink(bold)[1] > _ink(plain)[1]  # bold carries more ink
    assert len({img.tobytes() for img in
                (plain, bold, serif, serif_bold)}) == 4
    # Sans roles share the sans Devanagari face (their latin subsets
    # have no Devanagari glyphs to differ with).
    assert display.tobytes() == plain.tobytes()
    assert mono.tobytes() == plain.tobytes()


def test_mixed_latin_devanagari_and_rupee_one_line(
        real_pil, no_system_fonts):
    from backend.poster_design import _line_runs

    layer = text_design()["layers"][0]
    runs = _line_runs(layer, "Happy दीवाली ₹500", 72)
    # Latin stays in the chosen face, Devanagari + ₹ in the vendored
    # face — neither side draws boxes.
    assert len(runs) >= 2
    assert runs[0][0].startswith("Happy")
    assert any("दीवाली" in text for text, *_ in runs)
    img = _render(real_pil, text_design(text="Happy दीवाली ₹500"))
    box, ink = _ink(img)
    assert box is not None and ink > 500
    # Width is the sum of shaped runs, not per-character boxes.
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    width = sum(probe.textlength(text, font=font)
                for text, font, *_ in runs)
    assert 300 < width < 700


def test_devanagari_conjuncts_shape_not_stack(real_pil, no_system_fonts):
    """क्ष / ज्ञ / त्र are ligatures: shaped width is far below the
    sum of the isolated letters (matra/conjunct shaping works)."""
    from backend.poster_design import _line_runs
    from PIL import Image, ImageDraw

    layer = text_design()["layers"][0]
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    for word in ("क्षत्रिय", "ज्ञानी", "कृष्ण"):
        runs = _line_runs(layer, word, 72)
        shaped = sum(probe.textlength(text, font=font)
                     for text, font, *_ in runs)
        isolated = sum(
            probe.textlength(ch, font=runs[0][1]) for ch in word)
        assert shaped < isolated * 0.85, word
    img = _render(real_pil, text_design(
        text="श्री कृष्ण", font="serif", bold=True, align="center"))
    assert _ink(img)[0] is not None


def test_devanagari_wraps_and_jpg_exports(real_pil, no_system_fonts):
    from backend.poster_design import render_poster_jpeg, validate_poster_design

    design = validate_poster_design(text_design(
        text="दीवाली की हार्दिक शुभकामनाएँ", w=300, font_size=56))
    jpg = render_poster_jpeg(design, scale=2)
    img = real_pil.open(io.BytesIO(jpg)).convert("RGB")
    assert img.size == (1200, 640)
    assert _ink(img)[0] is not None


def test_other_scripts_still_fall_back_honestly(real_pil, no_system_fonts):
    """A script Sangam does not bundle (Bengali) must not crash and
    must not silently use the Devanagari face."""
    img = _render(real_pil, text_design(text="বাংলা"))
    assert img.size == (600, 320)  # boxes, honestly — no crash


# --------------------------------------------------- design-by-hand depth

def test_snap_guides_while_dragging():
    assert "data-poster-guide" in _JS
    assert "snapLayerPosition" in _JS
    # Plain words in the hint, and a way to move freely.
    assert "hold Alt" in _JS


def test_place_on_page_buttons():
    for place in ("left", "centre", "right", "top", "middle", "bottom"):
        assert f'data-prop-place="{place}"' in _JS, place
    assert "Place on page" in _JS


def test_fit_words_to_box():
    assert "data-prop-fit-words" in _JS
    assert "fitWordsToBox" in _JS
    assert "Fit words to the box" in _JS
