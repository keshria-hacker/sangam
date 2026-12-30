"""P51B10-C pins: RTL mirror + language-lag, measured.

Geometry proven by tests/e2e/probe_p51b10_c_ui.py (Chromium
1280x900 / 390x844 / 320x700, 24/24 PASS): before — picking
Hindi/Urdu left the composer placeholder in English (English back
left it in Hindi/Urdu) until the next settings change, because the
language pack loads async and applyI18n cannot repaint the JS-set
placeholder; the RTL phone drawer slid from the left (toggle on
the right, desktop sidebar on the right); the RTL model menu was
left-anchored (menu right=827 vs button right=886 at 1280px); the
sidebar divider and resize handle sat on the outer screen edge and
drag/arrow widening ran backwards; toasts stayed over the RTL
sidebar. After — placeholder follows the pick at once in all three
widths, drawer 110..390 from the right, model menu right edge =
button right edge (886), divider/resize on the inner edge, drag
left widens 280->320, toast left=14. LTR held exactly (Send
1156/375/309, model menu left = button left, toast right=1264,
CLS 0.014 desktop / 0 phone, overflow 0, contrast clean).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("P51B10-C:"):]
CHAT = (FE / "js" / "features" / "chat" / "chat.js").read_text(
    encoding="utf-8")
SIDEBAR = (FE / "js" / "features" / "sidebar" / "sidebar.js").read_text(
    encoding="utf-8")


def test_placeholder_resyncs_when_language_pack_lands():
    assert "document.addEventListener('sangam:language-changed', " \
        "syncComposerPrefs, { signal });" in CHAT


def test_rtl_sidebar_divider_handle_and_drawer_mirror():
    assert '[dir="rtl"] .sidebar{border-right:none;' \
        'border-left:1px solid var(--border-soft);}' in BLOCK
    # The user's sidebar-edge-line choice still wins in RTL.
    assert 'body[data-pref-sidebar-border="hidden"] .app-shell ' \
        '.sidebar{border-left-color:transparent;}' in BLOCK
    assert '[dir="rtl"] .sidebar-resize{inset:0 auto 0 0;}' in BLOCK
    assert '[dir="rtl"] .sidebar{left:auto;right:0;' \
        'transform:translateX(100%);}' in BLOCK
    assert '[dir="rtl"] .sidebar.mobile-open' \
        '{transform:translateX(0);}' in BLOCK


def test_rtl_menus_and_toast_anchor_to_the_mirrored_edge():
    assert '[dir="rtl"] .model-dropdown{left:auto;right:0;}' in BLOCK
    assert '[dir="rtl"] .composer-popover{left:auto;right:0;}' in BLOCK
    assert '[dir="rtl"] .composer-popover.workspace-tune-panel' \
        '{right:auto;left:0;}' in BLOCK
    assert '[dir="rtl"] .toast-container{right:auto;left:14px;}' in BLOCK
    # Desktop only: phone menus/toast are full-width sheets already.
    assert "@media (min-width:901px){" in BLOCK


def test_rtl_resize_drag_and_arrows_widen_toward_the_centre():
    assert "const sign = document.documentElement.dir === 'rtl' " \
        "? -1 : 1;" in SIDEBAR
    assert "const step = document.documentElement.dir === 'rtl' " \
        "? -12 : 12;" in SIDEBAR
