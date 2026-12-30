"""P51B20-C: user-image ground, tinted tab bar over artwork, panel
share paints first.

Measured before (probe_p51b20_c_ui, 69/81): a user image in chat
scope kept B18's 58% scrim at FULL opacity while artwork got 72% at
a .55 cap in B19 — worst-case (pure black/white image pixel) at
strength 1, primary text 3.48-4.65:1 and secondary 1.86-2.32:1 in
light/dark/oled, against the schema's "Text stays readable at every
choice". The soft-tint tab bar (18% accent, no underlay) over
everywhere artwork put inactive-tab (secondary) text at 3.65:1 light
and 3.40:1 dark. The saved panel share was set only by the tabs
renderer, so --panel-share was empty at first paint (grid default
50%) under a slow settings fetch. After: probe 81/81, image ground
secondary 4.56-13.06, tinted tab secondary 4.60-11.84, panel share
70% at first paint, CLS 0.0000.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
APPEARANCE = (ROOT / "mainfiles/frontend/js/features/settings/"
              "appearance.js").read_text(encoding="utf-8")


def test_user_image_shares_artwork_scrim_and_cap():
    # One rule for image + scene + god in chat scope: 78% base
    # scrim (P51B22-C; was 72%)
    # and the .55 opacity cap, same maths as everywhere scope.
    assert ('body[data-pref-chat-background="image"] .chat-view::before,'
            in CSS)
    assert "color-mix(in srgb,var(--bg-base) 58%,transparent)" not in CSS
    assert CSS.count("color-mix(in srgb,var(--bg-base) 78%,transparent)") == 4
    assert CSS.count("opacity:calc(var(--chat-bg-opacity) * .55)") == 2


def test_tint_tab_bar_has_strength_scaled_base_underlay():
    # Accent tint layer over a 72% base underlay, both scaled by the
    # tab-bar strength so strength 0 stays invisible (owner law:
    # transparent strip by default is untouched — tint is opt-in).
    assert ("linear-gradient(color-mix(in srgb, var(--accent) "
            "calc(var(--tab-bar-opacity,1) * 15%), transparent)") in CSS  # P51B21-C
    assert ("linear-gradient(color-mix(in srgb, var(--bg-base) "
            "calc(var(--tab-bar-opacity,1) * 72%), transparent)") in CSS
    tint = CSS.index('body[data-pref-tab-bar-style="tint"] .tab-strip')
    assert CSS.index("var(--accent) calc", tint) < CSS.index(
        "var(--bg-base) calc", tint)


def test_panel_share_paints_first_and_stays_applied():
    # Pre-paint script publishes the cached share (clamped 30-70,
    # same clamp as the tabs renderer) before first paint, and
    # appearance re-applies it from settings so an account switch
    # cannot leave the previous account's share on body.
    assert ("P('--panel-share',Math.min(70,Math.max(30,"
            "Math.round(s.panelWidth)))+'%')") in INDEX
    assert "document.body.style.setProperty('--panel-share'," in APPEARANCE
    assert "Math.min(70, Math.max(30, Math.round(panelPx)))" in APPEARANCE
