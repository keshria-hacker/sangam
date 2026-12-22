"""FIX14-UI — premium reference-based placement repairs.

Static pins for the measured repairs (geometry proven by
tests/e2e/probe_fix14_ui.py, before/after in
docs/planning/fix14/FIX14-UI.md). The headline defect: the FIX13
seam left an unclosed @media block in each sheet, so the whole
FIX13-UIWELCOME block only applied at <=900px (desktop welcome/
login kept pre-FIX13 geometry) and FIX13-UIMEDIA only at <=640px.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
SURF = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("FIX14-UI: premium"):]
SBLOCK = SURF[SURF.index("FIX14-UI: settings"):]


def _depth_at(sheet: str, marker: str) -> int:
    """Brace depth (comments stripped) just before `marker`."""
    head = re.sub(r"/\*.*?\*/", "", sheet[: sheet.index(marker)], flags=re.S)
    return head.count("{") - head.count("}")


def test_sheets_brace_balanced_and_fix13_blocks_at_top_level():
    for sheet in (CSS, SURF):
        clean = re.sub(r"/\*.*?\*/", "", sheet, flags=re.S)
        assert clean.count("{") == clean.count("}")
    # The seam accident: these blocks sat inside an unclosed @media,
    # so desktop never received them. They must start at depth 0.
    assert _depth_at(CSS, "FIX13-UIWELCOME") == 0
    assert _depth_at(SURF, "FIX13-UIMEDIA") == 0
    assert _depth_at(CSS, "FIX14-UI: premium") == 0
    assert _depth_at(SURF, "FIX14-UI: settings") == 0


def test_profile_popup_one_rhythm():
    # UITABS column width + menu rows win over UIWELCOME 248/40;
    # coarse pointers keep the 44px floor.
    assert ".profile-popup,.profile-popup-card{width:min(260px" in BLOCK
    assert ".profile-popup-item{min-height:36px;}" in BLOCK
    assert "@media (pointer:coarse){.profile-popup-item{min-height:44px;}}" in BLOCK


def test_composer_control_type():
    assert ".composer-controls .model-selector-btn{font-size:var(--text-sm);}" in BLOCK


def test_slash_menu_and_attachment_chips():
    assert ".slash-menu,.trigger-menu{border-radius:var(--radius-md);" in BLOCK
    assert "max-height:min(320px,calc(100dvh - 180px))" in BLOCK
    assert ".slash-item{font-size:var(--text-sm)" in BLOCK
    assert ".file-chips{padding-inline:0;}" in BLOCK
    assert ".file-chip{border-radius:var(--radius-12);font-size:var(--text-sm);}" in BLOCK
    assert ".file-chip-remove{min-width:36px;min-height:36px;}" in BLOCK


def test_toast_on_grid():
    assert ".toast-container{top:var(--space-8);right:var(--space-8);" in BLOCK
    assert ".toast{border-radius:var(--radius-12)" in BLOCK
    assert ".toast-text span{font-size:var(--text-meta);}" in BLOCK


def test_tabs_and_column_grid_narrow_desktop():
    assert "@media (min-width:641px) and (max-width:760px)" in BLOCK
    assert ".tab{min-height:36px;font-size:var(--text-sm);}" in BLOCK
    assert "padding-inline-start:var(--space-8);" in BLOCK
    assert "padding-inline-end:var(--space-7);" in BLOCK


def test_settings_control_type():
    assert ".sp-setting-right select" in SBLOCK
    assert ".sp-multiselect select,.sp-reset-btn{font-size:var(--text-sm);}" in SBLOCK
    # Coarse pointers keep the 16px no-zoom size.
    assert "font-size:var(--text-input-mobile);" in SBLOCK
