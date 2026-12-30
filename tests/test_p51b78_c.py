"""P51B78-C: b77 remaining h1/h5/h6 + bare button padding
(Chromium before/after, real backend+sign-in).

Before: bare h1-h4 Sora display, bare h5/h6 Inter body (13/12px,
letter-spacing normal) while assistant h5/h6 were Sora/-.015em --
split heading voice; bare button padding UA 1px/6px (parent-styled
classless buttons rely on that inset, fixed icon/Send boxes too).
After: h1-h6 one display voice + -.015em tracking (sizes/weights
unchanged: 24/700, 13/600, 12/600; surface rules win), button
padding tokenised at exact UA geometry var(--space-px)/--space-3
= 1px/6px measured, so no parent button shrinks or goes flush.
Overflow 0 / mic beside Send / transparent output / AA / 62
LOOK_KEYS re-measured unchanged.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")


def test_one_heading_voice_h1_to_h6():
    assert ("h1,h2,h3,h4,h5,h6{font-family:var(--font-display);"
            "margin:0;letter-spacing:-.015em;}") in CSS
    # Old split rules gone.
    assert "h1,h2,h3,h4{font-family" not in CSS
    assert "\nh5,h6{margin:0;}" not in CSS
    # Token sizes/weights unchanged; surfaces still win.
    assert "h1{font-size:var(--text-display);font-weight:700" in CSS
    assert "h5{font-size:var(--text-sm);font-weight:600" in CSS
    assert "h6{font-size:var(--text-meta);font-weight:600" in CSS
    assert ".assistant-response h5{font-size:var(--text-chat-h5);}" in CSS
    assert ".insp-evidence h5" in SURFACES  # uppercase label surface kept


def test_bare_button_padding_tokenised_not_removed():
    assert ("button{background:transparent;border:0;"
            "padding:var(--space-px) var(--space-3);}") in CSS
    # Tokens resolve to measured UA geometry 1px/6px at scale 1.
    assert "--space-px:1px;" in CSS
    assert "--space-3:calc(6px*var(--u));" in CSS
    # Parent-styled buttons that set no padding keep their inset;
    # class padding rules still win by specificity.
    assert ".chat-find-dialog li button{width:100%; min-height:40px;" in SURFACES
    assert ".tool-picker-menu button{" in CSS
    assert "padding:var(--space-5) var(--space-5)" in CSS
    assert "button{font:inherit; color:inherit; cursor:pointer;}" in CSS
