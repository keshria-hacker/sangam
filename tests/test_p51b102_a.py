"""P51B102-A: REQ-B E1-G6 re-audit + image-edit vocabulary defect.

Probe at base 80409d213: natural forms for existing local image
ops were rejected as "needs a generation provider" while the
terse forms worked locally -- "rotate it/the photo 90 degrees",
"rotate by 90", "turn it 90 degrees right", "rotate -90
degrees", "rotate 90 degrees anticlockwise" (Indian English),
"crop it to 800x600", "resize to 800 by 600", "flip the photo
horizontally". Same class as the SWARM-E vocabulary fixes.
"""
import io
import re
from pathlib import Path

import pytest

from backend.image_ops import edit_by_instruction, parse_edit_instruction

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield real_pil


@pytest.mark.parametrize("text,expected", [
    ("rotate it 90 degrees", ("rotate", {"degrees": 90.0})),
    ("rotate the photo 90 degrees", ("rotate", {"degrees": 90.0})),
    ("rotate by 90 degrees", ("rotate", {"degrees": 90.0})),
    ("turn 90 degrees", ("rotate", {"degrees": 90.0})),
    ("turn it 90 degrees right", ("rotate", {"degrees": 90.0})),
    ("rotate -90 degrees", ("rotate", {"degrees": 270.0})),
    ("rotate 90 degrees anticlockwise", ("rotate", {"degrees": 270.0})),
    ("rotate 90 degrees anti-clockwise", ("rotate", {"degrees": 270.0})),
    ("rotate -90 degrees anticlockwise", ("rotate", {"degrees": 90.0})),
    ("crop it to 800x600", ("crop", {"width": 800, "height": 600})),
    ("crop the photo to 800 by 600", ("crop", {"width": 800, "height": 600})),
    ("resize it to 800x600", ("resize", {"width": 800, "height": 600})),
    ("resize to 800 by 600", ("resize", {"width": 800, "height": 600})),
    ("resize the image to 800x600", ("resize", {"width": 800, "height": 600})),
    ("flip the photo horizontally", ("flip", {"direction": "horizontal"})),
    ("flip it vertically", ("flip", {"direction": "vertical"})),
    ("flip horizontally please", ("flip", {"direction": "horizontal"})),
    # Pre-existing forms unchanged (no regression / no capture).
    ("rotate 90 degrees", ("rotate", {"degrees": 90.0})),
    ("rotate left", ("rotate", {"degrees": 270.0})),
    ("mirror it", ("flip", {"direction": "horizontal"})),
    ("mirror art", ("mirror_half", {"side": "left"})),
    ("crop to 16:9", ("crop_aspect", {"ratio_w": 16, "ratio_h": 9})),
])
def test_natural_edit_forms_parse_locally(text, expected):
    assert parse_edit_instruction(text) == expected


def _png(w=40, h=20):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


def test_rotate_it_90_actually_swaps_dimensions():
    from PIL import Image
    images, method = edit_by_instruction(_png(), "rotate it 90 degrees")
    out = Image.open(io.BytesIO(images[0].data))
    assert out.size == (20, 40)
    assert "90" in method


def test_req_b_e_to_g_rows_reaudited_b102():
    doc = (ROOT / "docs/planning/requirements/REQ-B-BIG-APPS.md").read_text(
        encoding="utf-8")
    for row in ("E1", "E2", "E3", "E4", "F1", "F2", "F3", "F4",
                "G1", "G2", "G3", "G4", "G5", "G6"):
        line = next(ln for ln in doc.splitlines()
                    if ln.startswith(f"| {row} |"))
        assert "Re-audited 2026-12-22 (B102)" in line, row
        assert "partial stands" in line, row
    assert "Rows H–J (18 rows)" in doc
    # H-J not yet claimed re-audited.
    for row in ("H1", "I1", "J1"):
        line = next(ln for ln in doc.splitlines()
                    if ln.startswith(f"| {row} |"))
        assert "B102" not in line, row
