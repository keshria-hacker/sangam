"""FIX21-UI pins: screens premium placement, nothing random.

Geometry proven by tests/e2e/probe_fix21_ui.py (real backend +
Chromium, 1440/1024/390, internal shots only). Measured before:
Create section tabs y81 vs Work y61 (20px jump switching tabs);
at 1024 Create tabs wrapped More alone onto row two; Settings
header wrapped Reset alone and sub-nav wrapped Backups alone;
Media prompt 16px sunken tan beside 13px raised fields; checkbox
label rows 32px beside 40px buttons; template cards 101px with
Saved heading tight under the grid; New blank menu rows 36px;
tab-picker two-line page rows squeezed into 40px. Phone composer
374x134 unchanged (all rules >=641px).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
STYLE = (FE / "css" / "style.css").read_text(encoding="utf-8")
SURF = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")
# P51B86-G: FIX21-UI marker stripped from style.css; its rules
# survive in the FIX21-CHAT block, bounded by FIX23-UI.
SBLOCK = STYLE[STYLE.index("FIX21-CHAT:"):STYLE.index("FIX23-UI:")]
FBLOCK = SURF[SURF.index("FIX21-UI: screens"):]


def test_blocks_desktop_only_and_brace_balanced():
    for css in (STYLE, SURF):
        clean = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        assert clean.count("{") == clean.count("}")
    assert "@media (min-width:641px){" in SBLOCK
    assert "@media (min-width:641px){" in FBLOCK
    # The settings container rules are also desktop-guarded so the
    # phone header keeps wrapping instead of overflowing.
    assert FBLOCK.index("@media (min-width:641px){\n@container") > 0


def test_section_tabs_share_one_top_edge_and_never_wrap():
    assert ".tool-tab-body .create-page,.tool-tab-body .agents-page," \
        in FBLOCK
    assert ".tool-tab-body .code-page{padding-top:0;}" in FBLOCK
    assert ".library-tabs.sg-tabs-grouped{flex-wrap:nowrap;" in FBLOCK
    assert "@media (min-width:641px) and (max-width:1150px){" in FBLOCK
    assert ".tool-tab-body .library-tab{padding-inline:var(--space-5);}" \
        in FBLOCK


def test_settings_header_and_subnav_one_row_at_laptop_width():
    assert ".sp-actions{flex-wrap:nowrap;}" in FBLOCK
    assert ".sp-actions .btn-sm{padding-inline:var(--space-5);" \
        "white-space:nowrap;}" in FBLOCK
    assert ".sp-subnav{flex-wrap:nowrap;overflow-x:auto;" in FBLOCK
    assert ".sp-subnav-chip{padding-inline:var(--space-5);}" in FBLOCK


def test_media_prompt_and_checkbox_rows_join_control_rhythm():
    assert ".tool-tab-body .sg-prompt-box{font-size:var(--text-base);" \
        in FBLOCK
    assert "background:var(--surface-raised);}" in FBLOCK
    assert 'label:has(> input[type="checkbox"])' in FBLOCK
    assert "min-height:40px;}" in FBLOCK


def test_template_cards_compact_and_saved_heading_has_air():
    assert ".tool-tab-body .create-tpl{padding-block:var(--space-6);" \
        in FBLOCK
    assert "#createListWrap > .hub-section-title" \
        "{margin-top:var(--space-10);}" in FBLOCK
    assert ".create-new-menu button{min-height:40px;}" in FBLOCK


def test_tab_picker_two_line_rows_and_sidebar_hint_edge():
    assert "button:has(.tab-picker-page-text small){" in SBLOCK
    assert "min-height:52px;}" in SBLOCK
    assert ".sidebar-empty-hint-link{padding-inline:0;margin-inline:0;}" \
        in SBLOCK
