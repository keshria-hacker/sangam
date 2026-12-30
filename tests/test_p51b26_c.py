"""P51B26-C: cross code theme flipped text/success/danger
(b23/b24) but not --border/--warning: dark-app border #3D382E
on light code ground #F1EAD9 measured 9.71:1 (heavy frame +
copy-button outline) and light border on dark code 12.31:1,
beside soft 1.23/1.56:1 in matched themes. Warning likewise
1.86/2.63:1 unflipped, 5.78/8.16:1 flipped."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def _lum(hexv):
    rgb = [int(hexv[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
           for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _ratio(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_border_warning_flip_cross_code_theme():
    assert "--warning:#7F4F12;--border:#DFD3BC" in CSS
    assert "--warning:#E2A13E;--border:#3D382E" in CSS
    assert _ratio("#3D382E", "#F1EAD9") > 9   # unflipped defect
    assert _ratio("#DFD3BC", "#171512") > 12  # unflipped defect
    assert _ratio("#DFD3BC", "#F1EAD9") < 1.5  # soft flipped
    assert _ratio("#3D382E", "#171512") < 2
    assert _ratio("#7F4F12", "#F1EAD9") >= 4.5
    assert _ratio("#E2A13E", "#171512") >= 4.5
