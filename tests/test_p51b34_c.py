"""P51B34-C: cross code theme flipped surface/elevated/input
(b33) but not bg-elevated-2/3 or user-bubble: sunken wells,
active rows and bubbles inside a code block kept the
app-theme ground under flipped text. Flipped now."""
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


def test_sunken_grounds_flip_cross_code_theme():
    assert "--bg-elevated-2:#E9DFCB;--bg-elevated-3:#DED0B4;" \
        "--user-bubble:#EDE3CF; /* P51B34-C */" in CSS
    assert "--bg-elevated-2:#353027;--bg-elevated-3:#3E382C;" \
        "--user-bubble:#363026;" in CSS
    # unflipped weak, flipped strong, for flipped text
    assert _ratio("#262019", "#353027") < 2.0
    assert _ratio("#EFE7D8", "#E9DFCB") < 2.0
    assert _ratio("#262019", "#E9DFCB") > 7.0
    assert _ratio("#EFE7D8", "#353027") > 7.0
