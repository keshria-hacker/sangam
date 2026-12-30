"""P51B24-C: cross code theme flipped success/focus/accent
(b23) but not --danger, and copy-failure xmark had no danger
class (b23 leftover). Danger now flips with the code ground;
copy-failed shows it. Contrast: light danger #A02C2C on
#F1EAD9 and dark #F07F7F on #171512 both clear AA (same pairs
as the app themes they come from)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
MD = (ROOT / "mainfiles/frontend/js/shared/markdown.js").read_text(encoding="utf-8")


def _lum(hexv):
    rgb = [int(hexv[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
           for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _ratio(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_danger_flips_cross_code_theme():
    assert "--danger:#A02C2C" in CSS  # dark app, light code
    assert "--danger:#F07F7F" in CSS  # light app, dark code
    assert _ratio("#A02C2C", "#F1EAD9") >= 4.5
    assert _ratio("#F07F7F", "#171512") >= 4.5
    # Unflipped pairs were the defect (dark danger on light code
    # ground is fine, light danger on light ground is not).
    assert _ratio("#F07F7F", "#F1EAD9") < 4.5


def test_copy_failed_shows_danger():
    assert ".copy-code-btn.copy-failed{color:var(--danger);}" in CSS
    assert "classList.add('copy-failed')" in MD
    assert "classList.remove('copy-failed')" in MD
