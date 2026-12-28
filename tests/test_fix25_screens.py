"""FIX25-SCREENS pins: non-chat screens measured defects.

Probes: probe_fix25_screens.py (welcome/login/forgot, tab picker,
all 30 tools, 19 settings categories, profile/palette at 1440;
phone tools at 390 — overflow 0 everywhere), probe_fix25b (section
tabs/forms; stopped after Work/Create sections — its tab
enumeration also matched hidden tabs of other groups and ground
on scroll timeouts), probe_fix25c_screens.py (after-geometry).
Measured before -> after (1440 / 390):
- Voice reading-voice select 122x222 -> 576x40 / 272x44; phone
  Speed select 87x160 -> 87x44 (flex basis inside a column label
  became height). Checkbox labels stacked box-over-words
  (Voice save-note, Night caps) -> row.
- Code editor textarea ~192px wide -> 1080px (full row) / 310px.
- Email account select 176px clipped "No account connecte" ->
  208px whole + title; reader said "Select a message" with no
  account -> truthful connect/drafts words.
- Poster actions wrapped Download SVG alone -> one row y275,
  right edge 1395; phone wrap unchanged.
- Phone Calendar active tab x454 (offscreen, More x607) ->
  active x134 visible; strip scrolls sideways only.
- Theme-studio muted preview text 4.03:1 (disabled token) ->
  tertiary muted-text role.
- Night scheduler line named an env var -> plain words.
Clean as measured, unchanged: welcome/login/forgot, all tool
empty states (no unnamed/unlabelled controls, no dup ids, no
sideways page overflow), settings categories, palette; poster
swatch "low contrast" is aria-label text on colour discs, not
visible text; sidebar search input 28px sits in a 40px row;
tab-close 28px is deliberate tab chrome.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SURF = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(
    encoding="utf-8")
STYLE = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
TABS = (ROOT / "mainfiles/frontend/js/shared/section_tabs.js"
        ).read_text(encoding="utf-8")
EMAIL = (ROOT / "mainfiles/frontend/js/features/email/email.js"
         ).read_text(encoding="utf-8")
NIGHT = (ROOT / "mainfiles/frontend/js/features/night/night.js"
         ).read_text(encoding="utf-8")


def test_brace_balanced():
    for css in (SURF, STYLE):
        clean = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        assert clean.count("{") == clean.count("}")


def test_voice_select_basis_is_width_not_height():
    assert ".vs-controls label:has(> #vsVoice)" \
        "{flex:1 1 14rem;min-width:0;}" in SURF
    assert ".tool-tab-body .vs-controls label > " \
        "select.provider-key-input," in SURF
    assert ".vs-controls #vsVoice{flex:none;width:100%;}" in SURF


def test_checkbox_labels_row_in_column_forms():
    assert ":is(.hub-form,.lib-form,.vs-controls)" in SURF
    assert 'label:has(> input[type="checkbox"])' in SURF
    assert "flex-direction:row;align-items:center;" \
        "gap:var(--space-4);}" in SURF


def test_code_editor_full_width_mono():
    assert "#caHumanCode{width:100%;box-sizing:border-box;" in SURF
    assert "font-family:var(--font-mono);" in SURF


def test_email_account_select_and_reader_truth():
    assert ".email-nav select{width:min(13rem,100%);}" in SURF
    assert "accountSel.title = " \
        "accountSel.selectedOptions[0]?.textContent" in EMAIL
    assert "Connect an account to read mail here. " in EMAIL
    assert "Drafts below work without one." in EMAIL


def test_poster_actions_one_row_desktop():
    assert ".poster-top-actions{flex-wrap:nowrap;}" in SURF
    assert ".poster-top-actions [data-poster-png-scale]" \
        "{width:9.5rem;}" in SURF


def test_strip_reveals_active_and_more():
    assert "function revealInStrip(tabList, tab)" in TABS
    assert "revealInStrip(tabList, next);" in TABS
    assert "revealInStrip(tabList, moreBtn)" in TABS
    assert "revealInStrip(tabList, secondary[0])" in TABS
    # sideways only: the page itself is never scrolled by this
    assert "scrollIntoView" not in TABS


def test_muted_preview_uses_text_role_not_disabled():
    # FIX48-D: the preview no longer renders a muted element, so
    # the dead .studio-preview-muted rule was trimmed; the live
    # preview text roles stay token-driven (never disabled text).
    assert ".studio-preview-muted" not in STYLE
    assert ".studio-preview-reply{background:transparent" in SURF  # RAM-F deferred


def test_night_scheduler_plain_words():
    assert "SANGAM_RUN_TRIGGERS is not 1" not in NIGHT
    # Round L: off is no longer a dead end — the screen says how
    # to turn scheduled runs on, in plain words.
    assert "Scheduled runs are off" in NIGHT
    assert "top of the Automations page" in NIGHT
