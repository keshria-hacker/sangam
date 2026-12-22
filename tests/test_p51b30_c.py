"""P51B30-C: cross code theme flipped accent (b29) but not
info/danger-strong/reasoning: dark-app values on light code
ground (and light-app on dark) are weak. Flip all three."""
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


def test_info_danger_reasoning_flip_cross_code_theme():
    assert ("--info:#235A90;--danger-strong:#A63636;"
            "--reasoning:#6240B0; /* P51B30-C */") in CSS
    assert ("--info:#6EA8E6;--danger-strong:#F28A8A;"
            "--reasoning:#A78BFA;") in CSS
    # unflipped weak on the opposite code ground
    assert _ratio("#6EA8E6", "#F1EAD9") < 3.0
    assert _ratio("#235A90", "#171512") < 3.0
    assert _ratio("#F28A8A", "#F1EAD9") < 3.0
    assert _ratio("#A78BFA", "#F1EAD9") < 3.0
    # flipped strong
    assert _ratio("#235A90", "#F1EAD9") > 4.5
    assert _ratio("#6EA8E6", "#171512") > 4.5
    assert _ratio("#A63636", "#F1EAD9") > 4.5
    assert _ratio("#F28A8A", "#171512") > 4.5
    assert _ratio("#6240B0", "#F1EAD9") > 4.5
    assert _ratio("#A78BFA", "#171512") > 4.5
