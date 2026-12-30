"""P38-TABBAR pins (Abhishek, 2026-12-16): "transparent the tab bar
by default and fix and everything must 100% customizable".

The tab strip (and the mobile topbar, so phones get no solid bar
either) is see-through by default — the CSS base rule itself, so
first paint already blends with the paper/ink page ground. Solid
bar / Soft colour tint + a strength slider live in Appearance /
Theme Studio, persisted per user through the settings schema
(JS + backend mirror), live-previewed, resettable to see-through.

Behaviour (computed backgrounds, 43px strip, persistence across
reload, desktop + mobile, light/dark/high-contrast) is proven by
tests/e2e/probe_p38_tabbar.py; these pins + the measured-contrast
math stop the default quietly regressing.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
sys.path.insert(0, str(ROOT / "mainfiles"))


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _rule(css, selector):
    bodies = re.findall(re.escape(selector) + r"\{([^}]*)\}", css)
    assert bodies, selector
    return " ".join(bodies)


def test_tab_bar_is_transparent_by_default_in_css():
    css = _read("css/style.css")
    strip = _rule(css, ".tab-strip")
    # The base rule is the default (before any setting loads): clear,
    # no solid surface, Phase 23 geometry untouched (43px strip).
    assert "background:transparent" in strip
    assert "background:var(--bg-elevated)" not in strip
    assert "padding:var(--space-2) var(--space-6) 0" in strip
    assert "border-bottom:1px solid var(--border-soft)" in strip
    # Mobile topbar follows the same look — no solid bar on phones.
    topbar = _rule(css, ".mobile-topbar")
    assert "background:transparent" in topbar
    assert "background:var(--surface-panel)" not in topbar
    # Active tab stays a clear chip on the see-through strip.
    active = _rule(css, ".tab-active")
    assert "background:var(--surface-raised)" in active
    assert "font-weight:600" in active


def test_solid_and_tint_are_opt_in_with_strength():
    css = _read("css/style.css")
    # Solid restores the old filled bar, scaled by the strength var.
    assert ('body[data-pref-tab-bar-style="solid"] .tab-strip' in css)
    assert ("color-mix(in srgb, var(--bg-elevated) "
            "calc(var(--tab-bar-opacity,1) * 100%), transparent)") in css
    # Tint is capped at 15% accent (P51B21-C: plum/teal at 18%
    # measured 4.46/4.40 over worst-case artwork) × strength.
    assert ('body[data-pref-tab-bar-style="tint"] .tab-strip' in css)
    assert ("color-mix(in srgb, var(--accent) "
            "calc(var(--tab-bar-opacity,1) * 15%), transparent)") in css
    # Both looks cover the mobile topbar too.
    assert ('body[data-pref-tab-bar-style="solid"] .mobile-topbar' in css)
    assert ('body[data-pref-tab-bar-style="tint"] .mobile-topbar' in css)
    # Strength defaults to full and is clamped when applied.
    assert "--tab-bar-opacity:1" in css
    appearance = _read("js/features/settings/appearance.js")
    assert "--tab-bar-opacity" in appearance
    assert "Math.min(1, Math.max(0, tabBarOpacity))" in appearance


def test_settings_schema_defaults_and_backend_mirror():
    schema = _read("js/shared/settings_schema.js")
    assert "key: 'tabBarStyle'" in schema
    assert "default: 'transparent', category: 'appearance'" in schema
    for value in ("'transparent'", "'solid'", "'tint'"):
        assert value in schema
    assert "key: 'tabBarOpacity'" in schema
    # Plain-language labels, no jargon.
    assert "See-through (blends with the page)" in schema
    assert "Soft colour tint" in schema

    from backend.schema_migration import SETTINGS_TABLE, migrate_settings, validate_setting_value
    assert SETTINGS_TABLE["tabBarStyle"] == {
        "type": "select", "default": "transparent",
        "options": ["transparent", "solid", "tint"]}
    assert SETTINGS_TABLE["tabBarOpacity"] == {
        "type": "number", "default": 1, "min": 0, "max": 1}
    # A stored choice survives migration; junk resets to see-through.
    migrated, _ = migrate_settings(
        {"tabBarStyle": "tint", "tabBarOpacity": 0.5})
    assert migrated["tabBarStyle"] == "tint"
    assert migrated["tabBarOpacity"] == 0.5
    migrated, _ = migrate_settings(
        {"tabBarStyle": "glass", "tabBarOpacity": 7})
    assert migrated["tabBarStyle"] == "transparent"
    assert migrated["tabBarOpacity"] == 1
    assert validate_setting_value("tabBarStyle", "solid")
    assert not validate_setting_value("tabBarStyle", "glass")


def test_theme_studio_section_live_preview_and_reset():
    studio = _read("js/features/settings/theme_tokens.js")
    assert "data-tabbar-section" in studio
    assert ">Tab bar</h4>" in studio
    for style in ("transparent", "solid", "tint"):
        assert f'data-tabbar-style="{style}"' in studio
    assert 'aria-pressed' in studio
    # Strength slider + plain reset back to the see-through default.
    assert "data-tabbar-strength" in studio
    assert "data-tabbar-reset" in studio
    assert "setSetting('tabBarStyle', getDefault('tabBarStyle'))" in studio
    # Preview reuses the real strip classes (what you see is the bar).
    assert "studio-tabbar-preview" in studio
    assert 'class="tab tab-active"' in studio
    # "Reset everything" in the studio covers the tab bar too.
    assert "'tabBarStyle', 'tabBarOpacity'" in studio


def _rgb(hex_value):
    return tuple(int(hex_value[i:i + 2], 16) for i in (1, 3, 5))


def _luminance(rgb):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    la, lb = _luminance(a), _luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _tokens(css, selector):
    body = _rule(css, selector)
    return dict(re.findall(r"(--[\w-]+):(#[0-9A-Fa-f]{6})\b", body))


def test_tab_text_contrast_aa_on_transparent_and_tint():
    """Measured from the CSS tokens: inactive/active tab text on the
    see-through strip (page ground), on the active chip, and on the
    strongest tint (15% accent) — light, dark, high-contrast."""
    css = _read("css/style.css")
    themes = {
        "light": _tokens(css, '[data-theme="light"]'),
        # FIX13-UITABS: dark tokens now share the oled selector list.
        "dark": _tokens(css, '[data-theme="dark"],[data-theme="oled"]'),
        "contrast": _tokens(css, ":root[data-high-contrast]"),
    }
    # High-contrast overrides sit on the dark token set.
    themes["contrast"] = {**themes["dark"], **themes["contrast"]}
    for name, t in themes.items():
        base = _rgb(t["--bg-base"])
        chip = _rgb(t.get("--surface-raised", t["--bg-elevated"]))
        inactive = _rgb(t["--text-secondary"])
        active = _rgb(t["--text-primary"])
        accent = _rgb(t["--accent"])
        tint = tuple(round(a * 0.18 + b * 0.82)
                     for a, b in zip(accent, base, strict=True))
        assert _contrast(inactive, base) >= 4.5, (name, "inactive/base")
        assert _contrast(active, chip) >= 4.5, (name, "active/chip")
        assert _contrast(inactive, tint) >= 4.5, (name, "inactive/tint")
        assert _contrast(active, tint) >= 4.5, (name, "active/tint")
