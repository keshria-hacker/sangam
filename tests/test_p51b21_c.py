"""P51B21-C: every accent clears AA on tinted/clear chrome, saved
look paints first (rest of it).

Measured before (probe_p51b21_c_ui, 248/268): B20 audited amber
only — light/plum tinted-tab secondary 4.46:1 and dark/teal 4.40:1
over worst-case artwork, dark/teal clear+accent-tint composer
secondary 4.47 / tertiary 4.22 (every dark accent tertiary
4.22-4.44), the composer row's second accent layer put row
secondary at 4.04, gradient peak dark/teal secondary 4.47,
light/teal focus ring on the artwork ground 2.93 (<3 non-text).
True first paint (app bundle delayed) flashed CSS defaults for
background strength/blur, tab-bar strength, inspector width,
line-height, corner radius and reduce-motion, and never painted
the saved user image. After: probe all-pass (see P51B21-C.md),
first load 454,864 / 455,000 B gz.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
APPEARANCE = (ROOT / "mainfiles/frontend/js/features/settings/"
              "appearance.js").read_text(encoding="utf-8")


def test_accent_tints_capped_for_every_accent():
    # Tab tint 15% (was 18%), composer accent tint 10% (was 14%),
    # no second accent layer on the composer row, gradient peak
    # .18 (was .22), light focus ring .9 alpha (was .8).
    assert CSS.count("calc(var(--tab-bar-opacity,1) * 15%)") == 2
    assert "calc(var(--tab-bar-opacity,1) * 18%)" not in CSS
    assert ("body[data-pref-composer-tint=\"accent\"] .composer{"
            "background-image:linear-gradient(color-mix(in srgb,"
            "var(--accent) 10%,transparent)") in CSS
    assert 'composer-tint="accent"] .composer-row' not in CSS
    assert CSS.count("rgba(var(--accent-rgb),.18),transparent 70%)") == 2
    assert "--focus-ring:rgba(var(--accent-rgb),.9);" in CSS


def test_saved_look_paints_first_rest_of_it():
    # Pre-paint publishes background strength/blur, tab-bar
    # strength, inspector width, reduce-motion and the saved user
    # image (scheme-checked like appearance.js) from the cache.
    assert "P('--chat-bg-opacity',s.chatBackgroundOpacity??.35)" in INDEX
    assert "P('--chat-bg-blur',(s.chatBackgroundBlur||0)+'px')" in INDEX
    assert "P('--tab-bar-opacity',s.tabBarOpacity??1)" in INDEX
    assert "P('--inspector-width',C(s.inspectorWidth,240,560))" in INDEX
    assert "b.toggleAttribute('data-reduce-motion',true)" in INDEX
    assert "s.chatBackground==='image'" in INDEX
    assert "P('--chat-bg-image','url(\"'+" in INDEX


def test_corner_and_line_height_presets_are_css():
    # Presets keyed by the pre-painted data-pref attrs paint first
    # and update live; the JS maps are gone. Custom radius tokens
    # stay inline on :root, so they still win over the preset.
    for rule in (
            'body[data-pref-line-height="compact"]'
            '{--line-height:1.4;--line-height-prose:1.55}',
            'body[data-pref-line-height="roomy"]'
            '{--line-height:1.7;--line-height-prose:1.85}',
            'body[data-pref-line-height="extra"]'
            '{--line-height:1.9;--line-height-prose:2.05}',
            'html:has(>body[data-pref-corner-style="sharp"])'
            '{--radius-xs:2px;',
            'html:has(>body[data-pref-corner-style="round"])'
            '{--radius-xs:10px;'):
        assert rule in CSS, rule
    assert "CORNER_PRESETS" not in APPEARANCE
    assert "LINE_HEIGHTS" not in APPEARANCE
