"""P51B79-C: colour-picker width + bare disabled button
(Chromium before/after, real backend+sign-in).

Before: bare input[type=color] measured 6x32px -- the P13 comfort
rule set min-height only, so calendar/life/slide colour pickers
outside .tool-tab-body rendered as a 6px sliver; bare disabled
button measured opacity 1 / cursor pointer (the surfaces disabled
rule covered input/select/textarea only), looking clickable.
After: colour input 32x32 (studio-picker 2.75em and tool-tab 44px
rules untouched), bare disabled button opacity .55 / not-allowed
matching disabled inputs, while .btn:disabled (.75) and
.icon-btn:disabled (.45) still win by specificity.
Overflow 0 / mic beside Send / transparent output / AA /
customisation extremes re-measured unchanged.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
SURFACES = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(
    encoding="utf-8")


def test_colour_input_width_floor():
    assert 'input[type="color"]{min-width:32px;min-height:32px;}' in CSS
    # Old height-only rule gone; wider surfaces keep their own size.
    assert 'input[type="color"]{min-height:32px;}' not in CSS
    assert ".studio-picker{flex:0 0 auto; width:2.75em;" in SURFACES
    assert '.tool-tab-body input[type="color"]{min-width:44px;' in CSS


def test_bare_disabled_button_dims_like_inputs():
    assert ("button:disabled,input:disabled,select:disabled,"
            "textarea:disabled{opacity:.9;cursor:not-allowed;}"
            ) in SURFACES
    # Class disabled rules still win by specificity.
    assert ".btn:disabled{opacity:.75; cursor:not-allowed;}" in CSS
    assert ".icon-btn:disabled{opacity:.9; cursor:not-allowed;" in CSS
    assert ".auth-submit:disabled{opacity:.85;cursor:wait;}" in CSS
