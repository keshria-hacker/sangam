"""P51B31-C: cross code theme flipped danger (b26) but not
on-danger/danger-rgb: dark-app near-black text sat on the
flipped light-ground danger fill (and pale text on dark)."""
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


def test_on_danger_flips_cross_code_theme():
    assert "--on-danger:#FFF9F8;--danger-rgb:160,44,44; /* P51B31-C */" in CSS
    assert "--on-danger:#3A1515;--danger-rgb:240,127,127;" in CSS
    # unflipped weak, flipped strong, on flipped danger fills
    assert _ratio("#3A1515", "#A02C2C") < 3.0
    assert _ratio("#FFF9F8", "#F07F7F") < 3.0
    assert _ratio("#FFF9F8", "#A02C2C") > 4.5
    assert _ratio("#3A1515", "#F07F7F") > 4.5
