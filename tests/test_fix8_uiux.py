"""FIX8-UIUX pins: 320px/CLS/filled/error/menu/forced-colours hunt.

Black-box evidence: tests/e2e/probe_fix8_uiux.py (36 screens at 320px
touch + 1280, CLS per open, filled long-title chats, menu keyboard
journeys, 500/abort/slow API states, forced-colors, text-200%).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_skip_link_follows_visible_pane():
    # Was: href=#messages on tool screens -> Enter dropped focus to body.
    tabs = read("js/features/tabs/tabs.js")
    assert "chatShowing ? '#messages' : '#toolViewTitle'" in tabs
    assert "'Skip to main content'" in tabs
    assert 'id="messages" tabindex="-1"' in HTML


def test_confirm_dialog_message_describedby():
    confirm = read("js/shared/confirm_dialog.js")  # P51B89-C: lazy split
    assert 'aria-describedby="confirmMessage-${id}"' in confirm
    assert '<p id="confirmMessage-${id}"></p>' in confirm


def test_colour_input_target_every_width():
    # Desktop measured 6x44; the FIX2 rule only applied under 760px.
    assert '.tool-tab-body input[type="color"]{min-width:44px;min-height:44px;flex:none;}' in CSS


def test_email_accounts_failure_does_not_strand_drafts():
    email = read("js/features/email/email.js")
    assert "Your mail account could not be loaded" in email
    assert "const drafts = loadDrafts();" in email  # concurrent, not last


def test_exact_value_fields_opt_out_of_autocapitalise():
    surface = read("js/shared/surface.js")
    assert "function fixFieldSemantics(root)" in surface
    assert "['autocapitalize', 'none']" in surface  # FIX8 seam: attr loop, same opt-out
    assert "enterkeyhint', 'search'" in surface
    life = read("js/features/calendar/life.js")
    assert '<input type="password" name="qr_password"' in life


def test_repeated_row_actions_are_named_by_their_row():
    assert "More actions for ' + escapeHtml(chat.title)" in read(
        "js/features/sidebar/sidebar.js")
    assert 'aria-label="Copy definition of ${escapeHtml(t.label)}"' in read(
        "js/features/work/devqa.js")
    assert "`Show details: ${lead" in read("js/shared/surface.js")
    assert "no conversations to filter yet" in read(
        "js/features/sidebar/sidebar.js")


def test_clamped_card_text_carries_full_title():
    library = read("js/features/library/library.js")
    assert library.count('class="lib-desc" title=') == 3
    assert library.count('class="sg-card-text" title=') == 3
    assert '<input type="search" enterkeyhint="search" class="provider-key-input flex-1" data-catalog-q' in library


def test_main_scrollers_keyboard_focusable():
    assert 'id="toolViewBody" tabindex="0" role="region" aria-label="Main content"' in HTML
    assert 'id="chatScroll" tabindex="0" role="region" aria-label="Conversation"' in HTML
    assert 'id="chatHistory" tabindex="0"' in HTML
    assert ".tool-view-body:focus-visible" in CSS


def test_no_9px_badge_text():
    surfaces = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(
        encoding="utf-8")
    # P51B108-G: shared badge rule now lives in surfaces.css.
    assert ".inv-auto,.inv-user,.inv-both{font-size:var(--text-label);" in surfaces
    # --text-micro (9px) remains for decorative icon glyphs only
    # (chevrons, checkmark, type dot): 9 uses across shipped CSS
    # (FIX13 seam moved 3 to surfaces.css), none of them text.
    assert (CSS + surfaces).count("font-size:var(--text-micro)") == 8  # P51B89-C: one badge retired


def test_search_fields_use_search_type():
    assert '<input type="search" id="modelSearch"' in HTML
    assert 'id="paletteInput" type="search"' in read("js/features/palette/palette.js")
    assert '<input type="search" enterkeyhint="search" class="provider-key-input flex-1" data-mem-search' in read(
        "js/features/settings/memory-ui.js")
