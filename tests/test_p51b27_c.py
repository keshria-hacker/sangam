"""P51B27-C: cross code theme flipped text/border/warning
(b23-b26) but not --scrollbar: dark-app white .16 thumb on
light code ground and light-app dark .22 thumb on dark code
ground composite to ~1.0-1.1:1 (invisible scroll thumb in a
long code block). Flipped thumbs match matched themes."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def _lum(rgb):
    rgb = [c / 255 for c in rgb]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
           for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _ratio(fg, alpha, ground_hex):
    g = [int(ground_hex[i:i + 2], 16) for i in (1, 3, 5)]
    comp = [fg[i] * alpha + g[i] * (1 - alpha) for i in range(3)]
    la, lb = _lum(comp), _lum(g)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_scrollbar_flips_cross_code_theme():
    assert "--scrollbar:rgba(32,29,23,.22); /* P51B27-C */" in CSS
    assert "--scrollbar:rgba(255,255,255,.16);" in CSS
    # Unflipped defects: thumb invisible on cross ground.
    assert _ratio((255, 255, 255), .16, "#F1EAD9") < 1.15
    assert _ratio((32, 29, 23), .22, "#171512") < 1.15
    # Flipped: clearly visible, same as matched themes.
    assert _ratio((32, 29, 23), .22, "#F1EAD9") > 1.5
    assert _ratio((255, 255, 255), .16, "#171512") > 1.5
