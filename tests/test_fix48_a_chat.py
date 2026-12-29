"""FIX48-A chat/output/customization premium fixes.

Measured before with tests/e2e/probe_fix48_a.py (1440/390/320,
real backend + Chromium); see docs/planning/fix48/FIX48-A.md.

1. Design your Sangam (desktop): controls flowed in wrap order and
   started at seven different x positions; sliders were 129px with
   empty space beside them. One label lane + one control-name lane,
   every segmented group on the same line; sliders widen/fill.
2. 320px composer: model name squeezed to 31px ("Mo..."). Icon
   buttons step 44->40px and gaps close at <=380px; the controls
   row keeps 44px so the composer height does not shrink.
3. Phone More menu: the narrow-composer icon hiding also hid the
   menu's icon lane and submenu chevrons, and the sources checkbox
   row sat 6px off its neighbour at a smaller type size.
4. Phone user bubble was a full-width sheet (max-width:100%);
   88% keeps the right-hand bubble lane desktop has at 75%.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
BLOCK = CSS.split("/* FIX48-A:", 1)[1]


def test_design_controls_share_one_lane_desktop():
    assert ".design-group{display:grid;grid-template-columns:9.5em minmax(0,1fr);" in SURFACES
    assert ".design-control{grid-column:2;display:grid;" in SURFACES
    assert "grid-template-columns:9em minmax(0,auto) auto" in SURFACES
    assert ".design-control .sg-segmented{justify-self:start;}" in SURFACES


def test_design_slider_widens_and_fills_phone_row():
    assert ".design-control .studio-range{width:16em;max-width:100%;}" in SURFACES
    assert ".design-control .studio-range{flex:1 1 auto;width:auto;min-width:0;}" in SURFACES


def test_narrow_phone_model_name_gets_the_space():
    assert "@media (max-width:380px)" in BLOCK
    assert "width:44px;min-width:44px;height:44px;min-height:44px;" in BLOCK
    # Composer height held: the row itself stays 44px.
    assert ".composer-controls:has(>[data-format-toggle]){gap:0;min-height:44px;}" in BLOCK


def test_phone_more_menu_keeps_icons_chevrons_aligned_rows():
    assert ".composer-controls .composer-more .pill-control>i{display:inline-block;}" in BLOCK
    assert ".composer-more .pill-control>i:first-child{width:18px;flex:0 0 18px;" in BLOCK
    assert ".composer-more .pill-control>i:last-child:not(:first-child){" in BLOCK
    assert ".composer-more .settings-hint{margin:0;min-height:44px;align-self:stretch;" in BLOCK


def test_phone_user_bubble_is_a_bubble_not_a_sheet():
    assert ".msg.user .msg-content{max-width:88%;}" in BLOCK


def test_transparent_output_and_composer_geometry_untouched():
    # Owner orders held: assistant output transparent (probe-measured
    # rgba(0,0,0,0) at every width, Paper and Ink); this batch adds
    # no composer sizing at 1440/390.
    assert ".msg.assistant,.msg.assistant .msg-body,.assistant-response{" in CSS
    assert "background:transparent;border:none;box-shadow:none;}" in CSS
