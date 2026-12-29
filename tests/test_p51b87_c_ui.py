"""P51B87-C: design tokens / slop checker / reduced-motion pins.

P51B86-G triage: design-token + slop + reduced-motion cluster (8)
plus settings-blob singles. The checker scanned only style.css, so
create-frame waivers went stale when those rules moved to
surfaces.css; it now scans both shipped sheets. The second
reduced-motion block lost on specificity to the Thinking shimmer
rule (transparent gradient text survived reduced motion); the
rules now live in the one merged block with !important.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STYLE = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
SURFACES = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")
CHECKER = (ROOT / "scripts/design-slop-check.py").read_text(encoding="utf-8")


def test_checker_scans_both_shipped_sheets():
    assert 'Path("mainfiles/frontend/css/style.css")' in CHECKER
    assert 'Path("mainfiles/frontend/css/surfaces.css")' in CHECKER
    waivers = json.loads(
        (ROOT / "scripts/design-slop-waivers.json").read_text(encoding="utf-8")
    )["waivers"]
    frames = [w for w in waivers if "create-" in w["match"]]
    assert frames and all(w["file"].endswith("surfaces.css") for w in frames)
    assert ".create-html-frame" in SURFACES and ".create-react-frame" in SURFACES


def test_reduced_motion_thinking_is_solid_in_merged_block():
    blocks = re.findall(
        r"@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)", STYLE)
    assert len(blocks) == 2  # Global motion policy and the toast countdown.
    assert "@media (prefers-reduced-motion:reduce){.toast-progress{display:none}}" in STYLE
    block = STYLE[STYLE.index("@media (prefers-reduced-motion: reduce)"):]
    block = block[:block.index("/* High contrast mode support */")]
    assert ".thinking-label" in block
    assert "background:none!important" in block
    assert "color:var(--text-secondary)!important" in block


def test_no_raw_z_index_or_mask_hex_literals():
    assert not re.search(r"z-index:\s*\d", STYLE)
    assert "z-index:var(--z-raised-2)" in STYLE
    for css in (STYLE, SURFACES):
        # Mask fades are alpha-only: named black, never a hex colour.
        assert "#000 calc(100%" not in css
        assert "black calc(100%" in css
