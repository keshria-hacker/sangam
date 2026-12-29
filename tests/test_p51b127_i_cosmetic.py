"""P51B127-I measured cosmetic pins (retry of blocked 126-I).

Probe: tests/e2e/probe_p51b127_i_cosmetic.py (1280x900+390x844;
welcome/login/chat/settings/design, light+dark, custom accents
pale/black/white on chat+design; overflow/clipped/emoji/tiny,
worst contrast, spacing/alignment). These pins hold the roots the
probe measured: accent-coloured words/marks derive from the ink so
a pale/black/white custom accent stays readable, tabs/composer
controls share one centred row rhythm, and the shell carries no
emoji icons.
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_custom_accent_marks_derive_from_ink():
    # --accent-text mixes any custom accent toward the ink; links and
    # the active-tab icon (the marks measured under pale/black/white
    # accents) take it, never the raw accent.
    assert "--accent-text:color-mix(in srgb,var(--accent) 30%,var(--text-primary))" in CSS
    assert re.search(r"(?m)^a\{color:var\(--accent-text\);\}", CSS)
    assert ".tab-active i{color:var(--accent-text);}" in CSS


def test_one_row_rhythm_tabs_and_composer():
    # Measured spreads were 0px: tabs share min-height + centred
    # content, composer controls are one centred flex row.
    tab = re.search(r"(?m)^\.tab\{([^}]*)\}", CSS).group(1)
    assert "align-items:center" in tab and "min-height:32px" in tab
    assert ".composer-controls{display:flex; align-items:center;" in CSS
    assert ".sp-cat{min-height:40px;}" in SURFACES


def test_no_emoji_icons_in_shell():
    assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", HTML)
    # No AI-slop decoration roots in the shell markup either.
    assert "linear-gradient" not in HTML
