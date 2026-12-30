"""FIX13-UITABS pins: sidebar/tabs placement perfection.

Black-box evidence: tests/e2e/probe_fix13_uitabs.py (+2) — geometry
at 1440/1280/1024/901, many tabs, picker/context/profile menus,
closed sidebar, resize min/max, dark, RTL, 200% font, phones
390/360/320 drawer, coarse tablet. Reference table + before/after
in docs/planning/fix13/FIX13-UITABS.md.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
BLOCK = CSS.split("FIX13-UITABS: sidebar / tab strip", 1)[1]


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_no_false_unsaved_dot_on_clean_tabs():
    # toggleAttribute(name, undefined) toggles ON: every tool tab wore
    # the unsaved dot. The workspace flag must be a real boolean.
    tabs = read("js/features/tabs/tabs.js")
    assert "const workspace = Boolean(hasWorkspaceDraft(mount)" in tabs
    assert "toggleAttribute('data-unsaved-workspace', workspace)" in tabs


def test_toggle_on_chrome_axis_and_logical():
    # Right edge = column edge, centre = brand centre, RTL mirrors.
    assert "inset-inline-start:calc(var(--sidebar-w) - var(--space-5) - 40px)" in BLOCK
    assert "transition:inset-inline-start" in BLOCK
    # Closed: toggle joins the tab-strip row, strip reserves its place.
    assert ".app-shell.sidebar-closed .tab-strip{padding-inline-start:calc(var(--space-24) + var(--space-4));}" in BLOCK  # =56px, tokenised seam
    assert ".app-shell.sidebar-closed .sidebar-toggle{left:auto;" in BLOCK
    # Coarse 44px toggle keeps the same right edge.
    assert "calc(var(--sidebar-w) - var(--space-5) - 44px)" in BLOCK


def test_tab_strip_one_centre_line():
    assert ".tab{min-height:32px;font-size:var(--text-sm)" in BLOCK
    assert ".tab-add{margin-bottom:0;}" in BLOCK
    # Touch floor re-asserted after the desktop rhythm.
    assert "@media (pointer:coarse){.tab{min-height:44px;}" in BLOCK


def test_sidebar_column_rhythm():
    # Seam folded the override into the single base definition
    # (D-POL-18); values unchanged, checked in the whole sheet.
    assert "min-height:40px;" in CSS and "font-size:var(--text-body); margin-bottom" in CSS
    assert ".sidebar .new-chat-btn{min-height:44px;}" in BLOCK  # coarse
    assert ".sidebar-search{padding:var(--space-1) var(--space-2)" in BLOCK
    # Rows end on the column edge; scrollbar at the sidebar edge.
    assert "margin-inline:calc(var(--space-2) * -1) calc(var(--space-5) * -1)" in BLOCK
    # One profile hairline.
    assert ".sidebar-footer{border-top:none" in BLOCK
    assert ".profile-section{margin-top:0;}" in BLOCK


def test_summary_stacks_and_no_duplicate_thumbtack():
    sidebar = read("js/features/sidebar/sidebar.js")
    assert 'class="chat-item-text"><span class="chat-item-title">' in sidebar
    assert "chat-item-pin" not in sidebar
    assert ".chat-item-text{flex:1;min-width:0;display:flex;flex-direction:column" in BLOCK
    assert ".chat-item-summary{margin-left:0" in BLOCK
    # Inline rename targets the title, not title+summary.
    assert "item.querySelector('.chat-item-title')" in sidebar


def test_menus_align_to_trigger():
    auth = read("js/features/auth/auth.js")
    assert "rect.left + (rect.width / 2) - 130" not in auth
    assert "Math.min(rect.left," in auth
    assert ".profile-popup{width:min(260px" in SURFACES
    assert ".profile-popup-item{min-height:36px" in BLOCK
    sidebar = read("js/features/sidebar/sidebar.js")
    assert "x - _contextMenuEl.offsetWidth" in sidebar
    assert "rect.right - 160" not in sidebar
    tabs = read("js/features/tabs/tabs.js")
    assert "y ?? rect.bottom + 6" in tabs


def test_phone_drawer_opaque():
    assert 'body[data-pref-background-scope="everywhere"]' in BLOCK
    assert "background:var(--surface-panel);}" in BLOCK
    assert ".sidebar-header{padding-inline-end:0;}" in BLOCK
