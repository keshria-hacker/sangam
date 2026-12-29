"""FIX21-CHAT pins: composer premium perfection, nothing random.

Geometry proven by tests/e2e/probe_fix21_chat.py (real backend +
Chromium, 1440/1024/768/641/390, internal shots only). Measured
before at 1440px: composer 462-1250 vs the message/welcome/compare
edge 461-1249 (704 vs 702 wide at 1024px); Mode/Tools/Tune expanded
in flow inside More, jumping it 393->520px tall and clipping the
last options mid-row in browser-default 13.33px type; model menu
380px, slash menu 560px; Format bar 45px; focus a double frame.
Phone composer 374x134 unchanged (desktop rules >=641px; the
drill-in Back row is display:none below that).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
# Bounded to this section: later batches append after it, so an
# EOF slice would pin their rules as if they were FIX21's.
BLOCK = CSS[CSS.index("FIX21-CHAT: composer premium"):
            CSS.index("/* FIX23-UI")]
SURFACES = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")  # RBA-F
POP = (FE / "js/features/composer/popovers.js").read_text(
    encoding="utf-8")


def test_block_brace_balanced_and_phone_safe():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")
    head = re.sub(r"/\*.*?\*/", "",
                  CSS[:CSS.index("FIX21-CHAT: composer premium")],
                  flags=re.S)
    assert head.count("{") - head.count("}") == 0
    assert "@media (min-width:901px){" in BLOCK
    assert "@media (min-width:641px){" in BLOCK
    # No phone-width rules: the Back row hides by default and only
    # the desktop block shows it.
    assert "max-width" not in BLOCK.split("*/", 1)[1]
    assert BLOCK.index(".popover-back{display:none;}") < \
        BLOCK.index(".popover-back{position:sticky;")


def test_composer_on_message_grid():
    # --space-px is the 1px token; the grid offset is unchanged.
    assert "--space-px:1px;" in CSS
    assert ".composer-wrap{padding-inline:calc(var(--space-8) - " \
        "var(--space-px))" in BLOCK
    assert ".composer{width:min(calc(var(--chat-max-w)" in BLOCK
    assert "calc(100% - 2px));}" in BLOCK


def test_subpopovers_drill_in_not_expand():
    assert ".composer-more .composer-popover{position:absolute;" \
        "inset:0;" in BLOCK
    assert "overflow:auto;overscroll-behavior:contain;" in BLOCK
    assert "border:none;border-radius:var(--radius-md);" \
        "box-shadow:none;}" in BLOCK
    assert ":is(#modePopover,#tunePopover){" in BLOCK
    # FIX28-A: no fade at rest; it appears only while more sits
    # beyond the edge (.menu-more-below), never unconditionally.
    assert ".composer-more :is(#modePopover,#tunePopover)" \
        "{mask-image:none;}" in BLOCK
    assert ".menu-more-below{mask-image:linear-gradient(180deg,black " \
        "calc(100% - 24px),transparent)}" in CSS
    # Back row in all three sheets; delegated click closes the
    # sheet and refocuses its trigger (Escape already did).
    assert POP.count("popoverBackRow('") == 3
    assert "data-popover-back" in POP
    assert "closeAllPopovers();" in POP
    assert "document.getElementById(back.dataset.popoverBack)" \
        "?.focus();" in POP


def test_sheet_type_and_menu_widths():
    assert ".composer-more .popover-option,.composer-more " \
        ".popover-check{" in BLOCK
    assert "font:inherit;padding:var(--space-4) var(--space-5);}" \
        in BLOCK
    assert ".model-dropdown{width:min(360px,calc(100vw - 24px));}" \
        in BLOCK
    assert ".slash-menu,.trigger-menu{width:min(440px,100%);}" in SURFACES
    assert ".slash-item{min-height:44px;}" in SURFACES
    assert ".slash-item small{white-space:nowrap;overflow:hidden;" \
        in SURFACES


def test_format_strip_and_quiet_focus():
    assert ".format-bar{padding-block:var(--space-1);}" in SURFACES
    assert "@media (min-width:641px) and (pointer:fine){" in SURFACES
    assert ".format-bar-btn{min-width:32px;min-height:32px;" in SURFACES
    assert ".composer:focus-within{box-shadow:var(--shadow-2)," in BLOCK
    assert "0 0 0 2px rgba(var(--accent-rgb),.12);}" in BLOCK
    assert "font-variant-numeric:tabular-nums;" in BLOCK
