"""P51B122-I cosmetic round 3: custom-accent text contrast pins.

Probe: tests/e2e/probe_p51b122_i_cosmetic.py (both sizes; dark/OLED/
high-contrast, every accent preset, custom accent tokens incl.
extremes, welcome chalk/oil/motif, devotional background, login +
error, empty states, skeleton, graph error).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
SURF = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def _lum(rgb):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _ratio(a, b):
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def test_accent_text_token_is_guarded_mix():
    # Raw custom accent as words measured 1.09-3.3:1 in the probe
    # (yellow/green/red/white on paper, black on ink); the guard in
    # theme_tokens.js only derives on-accent + focus ring.
    assert ("--accent-text:color-mix(in srgb,var(--accent) 30%,"
            "var(--text-primary));") in CSS


def test_accent_text_mix_clears_aa_for_every_accent():
    paper, ink = (243, 237, 224), (38, 32, 25)
    dark, chalk = (28, 26, 23), (239, 231, 216)
    # Worst cases are the extremes; sweep the RGB cube corners/edges.
    accents = [(r, g, b) for r in (0, 85, 170, 255)
               for g in (0, 85, 170, 255) for b in (0, 85, 170, 255)]
    for acc in accents:
        light = tuple(acc[i] * 0.3 + ink[i] * 0.7 for i in range(3))
        dark_mix = tuple(acc[i] * 0.3 + chalk[i] * 0.7 for i in range(3))
        assert _ratio(light, paper) >= 4.5, acc
        assert _ratio(dark_mix, dark) >= 4.5, acc


def test_accent_words_use_accent_text_not_raw_accent():
    assert "a{color:var(--accent-text);}" in CSS
    assert ".sidebar-empty-hint-link{" in CSS
    assert "color:var(--accent-text); font-size:inherit" in CSS
    assert "font-weight:600; color:var(--accent-text); min-height:36px" in CSS
    assert "background:transparent;color:var(--accent-text);" in CSS
    assert (".library-tab.active{color:var(--accent-text); "
            "border-bottom-color:var(--accent);}") in SURF


def test_no_ai_slop_and_current_logo_only():
    lowered = (CSS + SURF).lower()
    assert "purple" not in lowered
    assert "backdrop-filter" not in lowered
    assert 'href="assets/logo.png"' in INDEX
    assert (ROOT / "mainfiles/frontend/assets/logo.png").is_file()
