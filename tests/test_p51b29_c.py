"""P51B29-C: cross code theme flipped --accent-soft (b23) but
not --accent itself: dark-app marigold #DFA66B on light code
ground and light-app #8A4B12 on dark code ground are both weak
(<3:1) where matched themes are strong. Flip accent/rgb/on."""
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


def test_accent_flips_cross_code_theme():
    assert ("--accent:#8A4B12;--accent-rgb:138,75,18;"
            "--on-accent:#FFF9F0; /* P51B29-C */") in CSS
    assert ("--accent:#DFA66B;--accent-rgb:223,166,107;"
            "--on-accent:#241A12;") in CSS
    assert _ratio("#DFA66B", "#F1EAD9") < 3.0  # unflipped weak
    assert _ratio("#8A4B12", "#171512") < 3.0
    assert _ratio("#8A4B12", "#F1EAD9") > 5.0  # flipped strong
    assert _ratio("#DFA66B", "#171512") > 5.0
