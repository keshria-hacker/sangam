"""FIX15-UI — screens/buttons/content premium, nothing random.

Static pins for the measured repairs (geometry proven by
tests/e2e/probe_fix15_ui.py, before/after in
docs/planning/fix15/FIX15-UI.md). Headline: settings rows crushed
the label column to ~40px at 1024/800px because the fixed 264px
control column never stacked; tool-body buttons/fields ran 12px
beside 13px labels and 36px beside 40px row-mates.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
SURF = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("FIX15-UI: screens"):]
SBLOCK = SURF[SURF.index("FIX15-UI: settings rows"):]
INDEX = (FE / "index.html").read_text(encoding="utf-8")
AUTH = (FE / "js" / "features" / "auth" / "auth.js").read_text(encoding="utf-8")


def _depth_at(sheet: str, marker: str) -> int:
    head = re.sub(r"/\*.*?\*/", "", sheet[: sheet.index(marker)], flags=re.S)
    return head.count("{") - head.count("}")


def test_sheets_brace_balanced_and_fix15_at_top_level():
    for sheet in (CSS, SURF):
        clean = re.sub(r"/\*.*?\*/", "", sheet, flags=re.S)
        assert clean.count("{") == clean.count("}")
    assert _depth_at(CSS, "FIX15-UI: screens") == 0
    assert _depth_at(SURF, "FIX15-UI: settings rows") == 0


def test_tool_body_one_control_rhythm():
    # btn-sm was 12px/36px beside 13px/40px inputs and primaries;
    # provider-key-input fields were 12px under 13px labels.
    assert ".tool-tab-body .btn-sm{font-size:var(--text-sm);min-height:40px;}" in BLOCK
    assert ".tool-tab-body .provider-key-input{font-size:var(--text-sm);}" in BLOCK
    # Coarse pointers keep the 44px floor (specificity-matched).
    assert ".tool-tab-body .btn-sm{min-height:44px;}" in BLOCK
    # Composer keeps its own rhythm (worker A owns the chat box):
    # no composer selector in this block.
    # Scoped to the FIX15 block: later rounds (FIX17) own the box.
    # "Composer untouched"/FIX17-UI markers stripped in later CSS
    # consolidation; the rhythm rules above are the surviving pin.


def test_chrome_has_chosen_type_not_browser_default():
    # Home cards / profile / sidebar filter+toggle / top-bar icons
    # rendered at the 13.3333px browser default.
    assert ".profile-section{font-size:var(--text-sm);}" in BLOCK
    assert ".home-card{font-size:var(--text-body);}" in BLOCK
    assert ".mobile-topbar .icon-btn" in BLOCK


def test_topbar_groups_actions_on_tablet_widths():
    # 641-900px: five items spread space-between across the bar.
    # Phone (<=640px, protected) keeps its balanced spread.
    assert "@media (min-width:641px) and (max-width:900px)" in BLOCK
    assert ".mobile-topbar{justify-content:flex-start" in BLOCK
    assert ".mobile-brand{margin-inline-end:auto;}" in BLOCK


def test_disclosure_and_form_placement():
    # Show details landed mid-sentence wherever the line wrapped.
    assert ".sg-prose-toggle{display:block" in BLOCK
    # Hub form centred in its column; time/date stack like the rest.
    assert ".tool-tab-body .hub-form{margin-inline:auto;}" in BLOCK
    assert '.hub-form input[type="time"]' in BLOCK
    # Automation checkbox helpers were 11px; legend read as a heading.
    assert ".tool-tab-body .popover-check small{font-size:var(--text-meta);}" in BLOCK
    assert ".tool-tab-body .hub-tools-field legend{font-size:var(--text-sm);" in BLOCK


def test_settings_rows_stack_before_label_crushes():
    # Page-width container, not viewport: closing the sidebar widens
    # the page and restores the two-column row.
    assert ".sp-page{container-type:inline-size;}" in SBLOCK
    assert "@container (max-width:820px)" in SBLOCK
    assert ".sp-setting-row{flex-direction:column" in SBLOCK
    assert ".sp-setting-info{width:100%;}" in SBLOCK
    # Chips wrap instead of clipping mid-chip; wrapped Reset-all
    # aligns to the row edge (no leftover separation margin).
    assert ".sp-subnav{flex-wrap:wrap;overflow-x:visible;}" in SBLOCK
    assert ".sp-actions .sp-danger{margin-left:0;}" in SBLOCK


def test_forgot_password_copy_is_truthful_plain():
    # Nothing is sent: the code is shown on screen. "Token" is
    # developer depth; the beginner word is "code".
    assert "Show my reset code" in INDEX
    # Lane A: the dynamic label is the catalogue key, so the button
    # reads in the chosen language, not hard-coded English.
    assert "t('show_reset_code')" in AUTH
    assert "Send reset token" not in INDEX
    assert "Send reset token" not in AUTH
    assert "one-time reset code" in INDEX
    assert "Copy code" in INDEX
    assert 'for="authResetToken" data-i18n="reset_code">Reset code</label>' in INDEX
