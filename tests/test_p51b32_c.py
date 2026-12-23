"""P51B32-C: cross code theme flipped text but not bg-hover/
bg-active: code-block buttons hovered on the app-theme ground
(dark patch under flipped dark text, pale patch under flipped
pale text). Flipped now; comment bytes reclaimed (net gz down)."""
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


def test_bg_hover_active_flip_cross_code_theme():
    assert "--bg-hover:#EFE7D6;--bg-active:#E9DFCB; /* P51B32-C */" in CSS
    assert "--bg-hover:#302B23;--bg-active:#353027;" in CSS
    # unflipped weak, flipped strong, for flipped text on hover
    assert _ratio("#262019", "#302B23") < 2.0
    assert _ratio("#EFE7D8", "#EFE7D6") < 2.0
    assert _ratio("#262019", "#EFE7D6") > 7.0
    assert _ratio("#EFE7D8", "#302B23") > 7.0
