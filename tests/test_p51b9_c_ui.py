"""P51B9-C pins: customization extremes fit, measured.

Geometry proven by tests/e2e/probe_p51b9_c_ui.py (Chromium
1280x900 / 768x1024 / 390x844 / 320x700, 25/25 PASS): before —
composerDensity=roomy alone put Send at right=417 on a 390px
phone (455 with roomy density, 415 at 320px, mic clipped);
accessibility mode shrank phone chrome/suggestions 44->40/41px
and left the desktop composer row 40/36 ragged; density=roomy
at 768px clipped "Reset all settings" (right=778); Interface
size 1.5x changed only the root font (body/tab/composer
identical) because --ui-scale was never consumed. After — Send
373/309px roomy, a11y phone every visible button >=44px (320px
keeps its deliberate 40px composer floor), desktop a11y row one
40px height, design largest look no clipped control and
contrast clean at all four widths, uiScale 1.5 body 14->21px /
tab 13->19.5px with Send on-screen, uiScale 0.9 body 12.6px
with phone input held at 16px. Default geometry unchanged
(Send 1156/731/375/309, body 14px, overflow 0).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("P51B9-C:"):]
APPEARANCE = (FE / "js" / "features" / "settings"
              / "appearance.js").read_text(encoding="utf-8")


def test_interface_size_scales_type_and_spacing_tokens():
    # The slider's promise ("text, spacing and icons together")
    # is kept by the tokens themselves, density variants too.
    assert "--u:var(--ui-scale,1);" in CSS
    for token in ("--text-meta:calc(12px*var(--u));",
                  "--text-body:calc(14px*var(--u));",
                  "--space-4:calc(8px*var(--u));",
                  "--space-8:calc(16px*var(--u));"):
        assert token in CSS
    # Density is its own spacing choice and stays density-owned;
    # at the default density spacing scales with the interface.
    # Phone input never drops under the 16px iOS-zoom floor.
    assert "--text-input-mobile:max(16px,calc(16px*var(--u)));" in CSS
    # Tokens live on :root, so the value must be set there too.
    assert "document.documentElement.style.setProperty(" \
        "'--ui-scale', String(scale));" in APPEARANCE


def test_roomy_composer_fits_phone_row():
    assert 'body[data-pref-composer-density] .composer-controls{gap:0;}' \
        in BLOCK
    assert 'padding-inline:min(var(--space-4),calc(var(--space-px)*8));' in BLOCK  # P51B89-C: tokenised
    assert 'padding-inline:min(var(--space-3),calc(var(--space-px)*6));' in BLOCK
    # On the narrowest phones the model gets its own line, so More
    # keeps its visible name alongside the other actions.
    block = BLOCK.split("P51B10-C", 1)[0]
    assert "display:none" not in block
    assert ".composer-more-btn .pill-label{display:none;}" not in CSS
    assert ".model-selector{flex:1 0 100%;max-width:none;}" in CSS


def test_accessibility_mode_never_shrinks_targets():
    assert "min-height:44px;" in BLOCK
    # Checkbox/radio/range keep their own size (no 44px stretch).
    assert 'input:not([type="checkbox"],[type="radio"]' in BLOCK
    # Accessible desktop controls keep the same 44px floor as touch.
    pill = BLOCK.index('body[data-pref-accessibility-mode="true"] .composer-controls .pill-control{min-height:44px;}')
    assert "@media (min-width:641px)" in BLOCK[:pill].rsplit("}", 1)[-1] \
        or "min-width:641px" in BLOCK[max(0, pill - 200):pill]


def test_header_actions_and_segmented_wrap_instead_of_clip():
    assert "body .sp-actions{flex-wrap:wrap;}" in BLOCK
    assert ".sg-segmented{flex-wrap:wrap;max-width:100%;}" in BLOCK
    assert "minmax(min(150px,100%),1fr)" in BLOCK
