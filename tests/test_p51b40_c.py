"""P51B40-C: --shadow-3 kept outer theme in cross-theme code block;
--panel-shadow/--shadow-lg are var() aliases resolved at :root.
Flipped explicitly, both directions."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
def test_shadow3_panel_lg_flip():
    assert "--shadow-3:0 20px 48px rgba(45,40,30,.14);--panel-shadow:var(--shadow-1);--shadow-lg:var(--shadow-3); /* P51B40-C */" in CSS
    assert "--shadow-3:0 22px 60px rgba(0,0,0,.55);--panel-shadow:var(--shadow-1);--shadow-lg:var(--shadow-3);" in CSS
    assert CSS.index("P51B39-C")<CSS.index("P51B40-C")
