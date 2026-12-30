"""P51B33-C: cross code theme flipped text/hover but not
bg-surface/bg-elevated/input-bg: panels/fields inside a
code block kept the app-theme ground under flipped text.
Flipped now; comment bytes reclaimed."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def _lum(h):
    rgb = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
           for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _ratio(fg, bg):
    la, lb = _lum(fg), _lum(bg)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_surface_grounds_flip_cross_code_theme():
    assert "--bg-surface:#F8F3E8;--bg-elevated:#FCF9F1;" \
        "--input-bg:#FCF9F1; /* P51B33-C */" in CSS
    assert "--bg-surface:#23201B;--bg-elevated:#2A2620;" \
        "--input-bg:#2A2620;" in CSS
    # unflipped weak, flipped strong, for flipped text
    assert _ratio("#262019", "#23201B") < 2.0
    assert _ratio("#EFE7D8", "#F8F3E8") < 2.0
    assert _ratio("#262019", "#F8F3E8") > 7.0
    assert _ratio("#EFE7D8", "#23201B") > 7.0
