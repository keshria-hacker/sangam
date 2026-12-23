"""P51B47-C: --tweak-font-scale/line-width/contrast are JS-only;
data-tweaks-applied without them made declarations invalid.
Fallbacks = manifest defaults (1 / 1200px / 1)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_fallbacks():
    css=(ROOT/"mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")
    for kept in ("var(--tweak-font-scale,1)","var(--tweak-line-width,1200px)",
                 "var(--tweak-contrast,1)"):
        assert kept in css,kept
    for gone in ("var(--tweak-font-scale)","var(--tweak-line-width)",
                 "var(--tweak-contrast)"):
        assert gone not in css,gone
