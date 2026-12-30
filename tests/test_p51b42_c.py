"""P51B42-C: cross-theme code block kept the outer theme's
--logo-filter, so a logo inside it inverted the wrong way."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
def test_logo_filter_flip():
    i=CSS.index("P51B42-C")
    assert "--logo-filter:brightness(0);" in CSS[i-120:i+200]
    j=CSS.index(':root[data-theme="light"] body[data-code-theme="github-dark"]')
    assert "--logo-filter:brightness(0) invert(1);" in CSS[j:j+3200]
    assert CSS.index("P51B41-C")<i
