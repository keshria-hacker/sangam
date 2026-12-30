"""PPT defect re-verification lane C (slides 11-15) pins.

Owner said the earlier fixes were not fixed on the exact screens:
13 Chat tabs overflowing with a visible scrollbar, + at the far
right, busy chat box (Format row, Mode select, Tune, More
checkboxes, black tooltip over Send), no delete account visible in
Settings General, no colour-blind mode visible in Appearance.

Geometry proven in Chromium against the real backend (13 tabs):
1920 tab 96px labels whole, + follows at x1601; 1280 (1920 laptop
at 150% scaling) tab 65px/active 88px, no overflow, labels whole;
1024 no overflow; 390 tabs scroll with hidden scrollbar, + pinned
inside the viewport. Composer row is model | Format | More (Mode
and Tune inside More, Tune panel opens there, checkboxes 18x18
aligned); textarea carries no native title. Delete-account jump
link sits under Profile & password (y288) and lands on the section.
Colour vision (colour-blind) sits in the Mode group right under
Accent (y1646, was y4366 at the page bottom) and applying
deuteranopia sets the document dataset.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")
TABS = (FE / "js/features/tabs/tabs.js").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
PROFILE = (FE / "js/features/settings/preferences_section.js").read_text(
    encoding="utf-8")
DESIGN = (FE / "js/features/settings/theme_tokens.js").read_text(
    encoding="utf-8")


def test_many_tabs_shrink_no_scrollbar():
    # Slides 11-12: shrink Chrome-like, icon/close yield to label,
    # no horizontal or vertical scrollbar on the strip.
    assert "min-width:96px; max-width:200px" in CSS
    assert ".td-tight .tab{min-width:96px}" in CSS
    assert ".td-tight .tab-active{min-width:124px}" in CSS  # lane-shell: 88px read "Se…" at 390px
    assert ":is(.td-tight,.td-compact) .tab>i{display:none}" in CSS
    assert "overflow-x:auto; overflow-y:hidden; scrollbar-width:none" in CSS
    assert ".tab-list::-webkit-scrollbar{display:none}" in CSS
    assert "td-tight" in TABS
    # Close overlays instead of eating label width.
    assert "position:absolute; right:4px; top:50%" in CSS


def test_composer_calm_no_black_tooltip():
    # Slide 13: no native title tooltip on the message box (the
    # black box over Send); the hint stays as aria-description.
    assert "Enter to send. Shift+Enter makes a new line.\"\"\"" not in HTML
    assert 'title="Enter to send' not in HTML
    assert "input.removeAttribute('title')" in CHAT
    assert "input.setAttribute('aria-description', hint)" in CHAT
    # Mode + Tune live inside More in chat-tab composers, like the
    # main composer; the visible row is model | Format | More.
    more = HTML.split('data-chat-field="composerMore"', 1)[1]
    assert 'data-chat-field="chatWorkspaceMode"' in more
    assert 'data-chat-field="chatWorkspaceTune"' in more
    controls = HTML.split('data-chat-field="composerMore"', 1)[0]
    assert 'data-chat-field="chatWorkspaceMode"' not in controls.rsplit(
        'class="composer-controls"', 1)[1]
    surfaces = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")
    assert ".composer-more>[data-chat-field=chatWorkspaceTune]{display:contents}" in surfaces


def test_delete_account_findable_from_general():
    # Slide 14: jump link at the top of Profile & password in
    # Settings General, landing on the delete section.
    assert 'data-profile-jump="sp-delete-account" aria-label="Go to Delete account">Delete account</button>' in PROFILE  # lane-shell: jump name distinct from action
    assert 'id="sp-delete-account" tabindex="-1">Delete account</h3>' in PROFILE
    assert "data-profile-jump" in PROFILE and "scrollIntoView" in PROFILE
    # Jump links come before the change-password form.
    assert PROFILE.index("data-profile-jump") < PROFILE.index(
        'id="sp-change-password"')


def test_colour_blind_findable_from_appearance():
    # Slide 15: colour vision is in the Mode group (right under
    # Accent in Appearance), named in the owner's words, not in
    # Motion & comfort at the bottom of the page.
    mode = DESIGN.split("['Mode', [", 1)[1].split("['Text', [", 1)[0]
    assert "'colourVision', 'Colour vision (colour-blind)'" in mode
    motion = DESIGN.split("['Motion & comfort', [", 1)[1]
    assert "colourVision" not in motion.split("]],", 1)[0]
    assert "label === 'Mode'" in DESIGN  # status-colour preview follows
