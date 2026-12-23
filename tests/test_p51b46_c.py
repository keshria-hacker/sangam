"""P51B46-C: --tweak-label-size is set by JS tweaks only; with
data-tweaks-applied but no var, calc() font-size was invalid and
diagram labels fell back unpredictably. Fallback 1 (no scaling)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_fallback():
    for rel in ("mainfiles/frontend/css/style.css",
                "mainfiles/frontend/css/surfaces.css"):
        css=(ROOT/rel).read_text(encoding="utf-8")
        assert "var(--tweak-label-size,1)" in css,rel
        assert "var(--tweak-label-size)" not in css,rel
