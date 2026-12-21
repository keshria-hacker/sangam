"""P51B45-C: --code-gutter/--chart-zero are set by JS inline;
without JS they were undefined, collapsing code gutter/chart
zero line. CSS fallbacks now (JS values still win)."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text()
def test_fallbacks():
    assert "--code-gutter:4ch;" in CSS  # token defined P51B90-G re-anchor
    assert "padding-inline-start:var(--code-gutter);" in CSS
    assert "var(--chart-zero,0%)" in CSS
    assert "var(--chart-zero)" not in CSS
