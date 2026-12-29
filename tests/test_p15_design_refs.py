"""Design-reference batch: semantic DESIGN.md, calm loading, pixel art.

Ideas were evaluated from three public design references and rebuilt
in Sangam's own paper/chalk language; credits live in the adapted-code
register, not in the product UI.
"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

from tests.ui_styles import SURFACES

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from backend.image_ops import edit_by_instruction, parse_edit_instruction  # noqa: E402

pytest.importorskip("PIL")


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


def test_root_design_guide_is_semantic_and_agent_readable():
    guide = _read("DESIGN.md")
    for heading in (
        "## Visual theme and atmosphere",
        "## Colour roles",
        "## Typography",
        "## Layout and spacing",
        "## Components and states",
        "## Motion and loading",
        "## Responsive behaviour",
        "## Do and do not",
        "## Known gaps",
    ):
        assert heading in guide, heading
    for phrase in ("paper", "chalk", "plain language first",
                   "one primary action", "reduced motion",
                   "skeleton", "New chat"):
        assert phrase.lower() in guide.lower(), phrase
    # The guide describes Sangam itself; reference brands stay out.
    for brand in ("getdesign", "pixie.haus", "loading.io"):
        assert brand not in guide.lower(), brand
    assert "DESIGN.md" in _read("AGENTS.md")


def test_loading_states_are_calm_not_generic_spinners():
    css = _read("mainfiles/frontend/css/style.css")
    assert "chalkFlame" in css
    assert "animation:spin 1s linear infinite" not in css
    assert ".sg-skeleton-line:nth-child(2)" in SURFACES
    assert "animation-delay" in SURFACES
    js = "\n".join(
        p.read_text(encoding="utf-8")
        for p in (_ROOT / "mainfiles/frontend/js").rglob("*.js"))
    assert "fa-spinner" not in js
    assert "sg-inline-loader" in js
    assert ".sg-inline-loader" in SURFACES


def test_pixel_art_is_grid_snapped_palette_limited_and_local():
    assert parse_edit_instruction("pixel art") == (
        "pixel_art", {"grid": 64, "colours": 16})
    assert parse_edit_instruction("make it pixel art 32, 8 colours") == (
        "pixel_art", {"grid": 32, "colours": 8})

    from PIL import Image

    img = Image.new("RGBA", (80, 40), (0, 0, 0, 0))
    for x in range(80):
        for y in range(40):
            if x >= 40:
                img.putpixel((x, y), (x * 3 % 256, y * 6 % 256, 180, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    results, method = edit_by_instruction(buf.getvalue(), "pixel art 32, 8 colours")
    out = Image.open(io.BytesIO(results[0].data)).convert("RGBA")
    out.load()
    # 32-cell long side, nearest-neighbour enlarged x16 for viewing.
    assert out.size == (512, 256)
    assert out.getpixel((0, 0))[3] == 0  # transparency kept
    visible = {px[:3] for px in out.getdata() if px[3] > 0}
    assert 1 <= len(visible) <= 8
    assert "local pixel art" in method
    assert "32" in method and "8 colours" in method

    image_js = _read("mainfiles/frontend/js/features/image/image.js")
    assert "Pixel art" in image_js
