"""P51B35-C: cross code theme flipped grounds (b33/b34) but not
the soft status tints / badge backgrounds: badges inside a code
block kept the app-theme tint under flipped text (dark-green
wash on dark ground, pale pastel on light). Flipped now.
Also reclaims first-load bytes (verbose comment shortened)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def test_soft_tints_flip_cross_code_theme():
    assert "--success-soft:rgba(28,117,42,.13)" in CSS
    assert "--danger-bg:#fce8e6;--success-bg:#e6f4ea;" \
        "--warning-bg:#fef7e0; /* P51B35-C */" in CSS
    assert "--success-soft:rgba(84,192,126,.14)" in CSS
    assert "--danger-bg:rgba(240,127,127,.16)" in CSS
    # cross blocks carry both directions, after the b34 grounds
    assert CSS.index("P51B34-C") < CSS.index("P51B35-C")
    assert "0.1-alpha halo" not in CSS  # reclaim
