"""P51B45-C: --code-gutter/--chart-zero are set by JS inline;
without JS they were undefined, collapsing code gutter/chart
zero line. CSS fallbacks now (JS values still win)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
def test_fallbacks():
    # P51B90-C: gutter default moved to :root (--code-gutter:4ch),
    # so bare var() uses cannot collapse without JS either.
    assert "--code-gutter:4ch;" in CSS
    assert "var(--chart-zero,0%)" in CSS
    assert "var(--chart-zero)" not in CSS
