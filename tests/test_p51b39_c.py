"""P51B39-C: --surface-sunken/--panel-border/--quote-border are
var() aliases resolved at :root, so flipping their targets inside a
cross-theme code block never flipped them; shadows likewise kept the
outer theme. Flipped now, both directions."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
def test_sunken_panel_quote_shadow_flip():
    assert "--surface-sunken:#E9DFCB;--panel-border:#EAE0CC;--quote-border:#C4B28F;" in CSS
    assert "--surface-sunken:#353027;--panel-border:#2E2A22;--quote-border:#554E3E;" in CSS
    assert "P51B39-C" in CSS and CSS.index("P51B38-C")<CSS.index("P51B39-C")
