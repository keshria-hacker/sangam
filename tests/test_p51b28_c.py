"""P51B28-C: cross code theme flipped text/border/scrollbar
(b23-b27) but not --text-disabled/--border-soft/--border-control:
dark-app disabled #847B6C on light code ground is 3.48:1 and
light-app #756C5E on dark code ground 3.53:1 (matched themes
4.31/4.37:1); unflipped border-soft is a harsh 11.9/13.9:1 line
where a soft divider belongs. Flipped values match matched
themes."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def _lum(hexrgb):
    rgb = [int(hexrgb[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
           for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _ratio(fg, bg):
    la, lb = _lum(fg), _lum(bg)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_disabled_soft_control_flip_cross_code_theme():
    assert ("--text-disabled:#756C5E;--border-soft:#EAE0CC;"
            "--border-control:#7D6E52; /* P51B28-C */") in CSS
    assert ("--text-disabled:#847B6C;--border-soft:#2E2A22;"
            "--border-control:#978A72;") in CSS
    # Unflipped disabled text: weaker than matched themes.
    assert _ratio("#847B6C", "#F1EAD9") < 3.6
    assert _ratio("#756C5E", "#171512") < 3.6
    # Flipped: matched-theme strength.
    assert _ratio("#756C5E", "#F1EAD9") > 4.2
    assert _ratio("#847B6C", "#171512") > 4.2
    # Unflipped soft border: harsh line, not soft.
    assert _ratio("#2E2A22", "#F1EAD9") > 10
    assert _ratio("#EAE0CC", "#171512") > 10
    assert _ratio("#EAE0CC", "#F1EAD9") < 1.3
    assert _ratio("#2E2A22", "#171512") < 1.3
