"""FIX20-UI pins: premium placement, nothing random.

Geometry proven by tests/e2e/probe_fix20_ui.py (real backend +
Chromium, 1440/1024/390, internal shots only). Measured before at
1440px: message More expanded inline as a ragged wrapped wall of
17 actions; More/model menus bottomed at 829/833 inside the
composer (top 790) covering typed text; sources panel in flow grew
the composer 142px -> 452px; sidebar search 42px beside 40px New
chat/rows; palette search focus a square full-bleed rectangle,
mode buttons 10px right of the list edge at 12px; "~1 tokens".
Phone composer 374x134 unchanged (all CSS rules >=641px).
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
# P51B86-G: FIX20 marker stripped; its rules survive in the
# FIX44-A block, bounded by FIX31-A (max-width appends after).
BLOCK = CSS[CSS.index("FIX44-A:"):CSS.index("FIX31-A:")]
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
MSG = (FE / "js/features/chat/message_view.js").read_text(
    encoding="utf-8")
MODELS = (FE / "js/features/models/models.js").read_text(
    encoding="utf-8")


def test_block_desktop_only_and_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")
    head = re.sub(r"/\*.*?\*/", "",
                  CSS[:CSS.index("FIX44-A:")],
                  flags=re.S)
    assert head.count("{") - head.count("}") == 0
    assert "@media (min-width:641px){" in BLOCK
    assert "max-width" not in BLOCK.split("*/", 1)[1]


def test_message_more_is_anchored_menu_not_inline_wall():
    assert ".msg-actions{position:relative;}" in BLOCK
    assert ".msg:has(.msg-more-menu:not(.hidden))" in BLOCK
    assert "content-visibility:visible;" in BLOCK
    assert ".msg-more-menu{position:absolute;" in BLOCK
    assert "flex-direction:column;flex-wrap:nowrap;" in BLOCK
    assert "width:min(280px,calc(100vw - 24px));" in BLOCK  # FIX44-A phone-safe width
    assert "overflow-y:auto;" in BLOCK
    assert ".msg-more-menu .msg-action-btn{width:100%;min-height:38px;" \
        in BLOCK
    # Icon-less rows indent to the icon rows' text axis; feedback
    # rows name themselves instead of bare thumbs.
    assert ".msg-action-btn:not(:has(i))" in BLOCK
    assert ".feedback-btn::after{content:attr(aria-label);}" in BLOCK
    # JS anchors the left edge to the trigger and flips up near the
    # composer. P51B86-G: FIX44-A made the menu overlay at every
    # width, so the old >=641 gate is intentionally gone.
    assert "window.innerWidth >= 641" not in MSG
    assert "msg-more-menu-up" in MSG
    assert "trigger.offsetLeft" in MSG


def test_composer_menus_float_above_whole_box():
    # Bottom measured from the controls host plus its offset inside
    # the composer, so the menu clears the box (and typed text) at
    # any composer height; phones keep the row-anchored sheet.
    assert "hostRect.top - composer.getBoundingClientRect().top" in CHAT
    assert "more.style.bottom = '';" in CHAT
    assert "host.getBoundingClientRect().top" in MODELS
    assert "window.innerWidth >= 641 && composer" in MODELS


def test_sources_popover_not_composer_growth():
    assert ".nb-source-picker{position:absolute;left:0;right:0;" in SURFACES
    assert "bottom:calc(100% + 8px);" in SURFACES
    assert "box-shadow:var(--shadow-3);}" in SURFACES


def test_sidebar_search_and_palette_rhythm():
    assert ".sidebar-search{height:40px;}" in BLOCK
    assert ".sidebar-search-filter{height:32px;min-width:32px;}" in BLOCK
    assert ".palette-modes{padding-inline:var(--space-3);}" in BLOCK
    assert ".palette-modes button{font-size:var(--text-sm);}" in BLOCK
    assert ".palette-input-wrap{margin:var(--space-3) var(--space-3) 0;" \
        in BLOCK
    assert "border-radius:var(--radius-10);}" in BLOCK
    assert ".composer-meta .token-counter{height:28px;" in BLOCK


def test_token_estimate_plural():
    assert "draftTokens === 1 ? '~1 token'" in CHAT
