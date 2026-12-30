"""P51B36-C: cross code theme flipped grounds/tints (b33-b35)
but not --bg-base/--glass-bg/--composer-bg: a glass/composer
surface inside a code block kept the app-theme ground under
flipped text. Flipped now, both directions."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
def test_base_glass_composer_flip():
    assert "--bg-base:#F3EDE0;--glass-bg:rgba(252,249,241,.92);" in CSS
    assert "--composer-bg:rgba(252,249,241,.95); /* P51B36-C */" in CSS
    assert "--bg-base:#1C1A17;--glass-bg:rgba(25,26,29,.92);" in CSS
    assert CSS.index("P51B35-C")<CSS.index("P51B36-C")
