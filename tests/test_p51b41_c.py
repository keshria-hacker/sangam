"""P51B41-C: cross-theme code block kept the outer theme's
color-scheme, so its native scrollbar/controls rendered for the
wrong theme. Flipped both directions."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
def test_color_scheme_flip():
    i=CSS.index("P51B41-C")
    assert "color-scheme:light;" in CSS[i-200:i+200]
    j=CSS.index(':root[data-theme="light"] body[data-code-theme="github-dark"]')
    assert "color-scheme:dark;" in CSS[j:j+3000]
    assert CSS.index("P51B40-C")<i
