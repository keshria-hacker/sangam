"""P51B38-C: --bg-tertiary/--surface-panel/--panel-bg were not
flipped inside a cross-theme code block, keeping the outer ground
under flipped text. Flipped now, both directions."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
def test_tertiary_panel_flip():
    assert "--bg-tertiary:#E9DFCB;--surface-panel:#F8F3E8;--panel-bg:#F8F3E8; /* P51B38-C */" in CSS
    assert "--bg-tertiary:#353027;--surface-panel:#23201B;--panel-bg:#23201B;" in CSS
    assert CSS.index("P51B37-C")<CSS.index("P51B38-C")
