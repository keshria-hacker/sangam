"""P51B8-D pins: premium measured pass (toast below chrome again,
320px composer Send on-screen, 12px meta floor in model/More menus).

Geometry proven by tests/e2e/probe_p51b8_d_ui.py (Chromium
1280x900 / 390x844 / 320x700): before — toast top 16px at every
width covering the tab strip (FIX11 regression), Send right edge
323px on a 320px screen, model descriptions/group labels and
phone More group labels at 11px. After — toast 60/112px, Send
right 309px with model 58px, menu text 12px, 390px composer
unchanged (44px controls, model 96px).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("P51B8-D:"):CSS.index("P51B9-C:")]


def test_toast_below_chrome_restored():
    # FIX11 offset wins again over the later top:16px tidy block,
    # which sits earlier in the file than this appended block.
    assert ".toast-container{top:60px;}" in BLOCK
    assert ".toast-container{top:calc(112px + env(safe-area-inset-top));}" \
        in BLOCK
    # The later block's other choices (16px right, width, radius,
    # type) are untouched: this block sets top only.
    assert "right:" not in BLOCK.split(".model-option")[0]


def test_menu_text_meta_floor():
    assert ".model-option .model-option-meta small" \
        "{font-size:var(--text-meta);}" in BLOCK
    assert ".model-group-label{font-size:var(--text-meta);}" in BLOCK
    assert ".composer-more-group{font-size:var(--text-meta);}" in BLOCK


def test_320_composer_send_on_screen_without_hiding_controls():
    small = BLOCK[BLOCK.index("@media (max-width:340px)"):]
    assert ".composer{padding-inline:var(--space-3);}" in small
    assert ".composer-wrap{padding-inline:var(--space-2);}" in small
    assert "flex-basis:54px;min-width:54px;" in small
    assert ".composer-more-btn{\n    min-width:40px;" in small
    # Nothing hidden, no touch-floor cut: every control (mic
    # included) stays visible at the FIX48 40px small-phone floor.
    assert "display:none" not in small
    assert "min-height:3" not in small
    assert "height:3" not in small
