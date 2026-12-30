"""FIX11-UI pins: non-text contrast / toast chrome / keyboard walls hunt.

Black-box evidence: tests/e2e/probe_fix11_ui.py (structure, WCAG
1.4.12 text spacing, pseudo-localisation +40%, reduced motion,
focus-visible Tab walks, iOS input-zoom sizes, placeholder +
non-text contrast, target overlap, custom-accent extremes, jargon /
empty-state words, tab-strip / palette / model / slash keyboard).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _lum(hex_color):
    h = hex_color.lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                for c in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_field_borders_meet_nontext_contrast():
    # Measured 1.09-1.75:1 for input/select/textarea borders in
    # light/dark/oled (71/88/88 fields); WCAG 1.4.11 needs 3:1 for
    # the boundary that shows where to type. Panel hairlines stay
    # soft; fields take --border-control.
    assert "--border-control:#7D6E52" in CSS
    assert "--border-control:#978A72" in CSS
    assert "--border-control:#a0a0a0" in CSS  # high contrast
    for ground in ("#F3EDE0", "#F8F3E8", "#FCF9F1", "#E9DFCB", "#DED0B4"):
        assert _contrast("#7D6E52", ground) >= 3, ground
    for ground in ("#1C1A17", "#23201B", "#2A2620", "#353027", "#3E382C",
                   "#000000", "#050505", "#0a0a0a", "#101010", "#161616"):
        assert _contrast("#978A72", ground) >= 3, ground
    block = CSS.split("FIX11-UI: non-text contrast", 1)[1]
    assert "border-color:var(--border-control,var(--border-strong))!important" in block
    # Focus and error states still win over the resting boundary.
    assert "input:focus,select:focus,textarea:focus{border-color:var(--accent)!important;}" in block
    assert 'input[aria-invalid="true"]' in block
    # The composer and switch tracks are fields too.
    assert ".composer{border-color:var(--border-control" in block
    # RAW-F moved switch CSS to the lazy sheet; the track
    # border rule lives there now (RAW judge pin update).
    surfaces = read("css/surfaces.css")
    assert ".switch-track{border-color:var(--border-control" in surfaces
    # Custom-theme editor exposes the token in plain words.
    tokens = read("js/shared/theme_tokens_catalogue.js")  # P51B89-C: labels split out
    assert "name: '--border-control', label: 'Field border'" in tokens


def test_selected_rows_have_a_visible_line():
    # Segmented / palette / slash / model / settings-category selected
    # rows were a background tint only (~1.1:1).
    block = CSS.split("selected / keyboard-highlighted rows", 1)[1]
    # RAY judge: .segmented is dead (live class sg-segmented);
    # its selector was reclaimed from the eager sheet.
    for sel in (".sp-cat.active",
                ".palette-item.selected", ".model-option.selected",
                ".trigger-menu .slash-item.active",
                '.sg-segment[aria-pressed="true"]'):
        assert sel in block, sel
    assert "box-shadow:inset 0 0 0 1px var(--border-control" in block


def test_toasts_land_below_the_chrome():
    # Measured toast y=14 covering the phone topbar (0-55px) and tab
    # strip (to 106px); dismiss overlapped the bell 33x19px.
    # Marker comment stripped in later CSS consolidation; rules survive,
    # and a later chrome-bottom override keeps toasts below the chrome.
    assert ".toast-container{top:60px;}" in CSS
    assert "top:calc(112px + env(safe-area-inset-top))" in CSS
    assert ".toast-container{top:calc(var(--chrome-bottom,43px) + 17px)}" in CSS


def test_palette_options_are_not_tab_stops():
    # 61 tabbable palette options measured; the input owns focus and
    # arrows move aria-activedescendant (already wired).
    palette = read("js/features/palette/palette.js")
    assert 'class="palette-item${i === selectedIndex' in palette
    assert 'role="option" aria-selected="${i === selectedIndex}">' in palette
    assert 'type="button" tabindex="-1"' in palette
    # The palette focus trap must not wrap onto an option either.
    assert 'button:not([disabled]):not([tabindex="-1"])' in palette


def test_slash_and_trigger_menus_announce_the_highlight():
    # Slash menu: 24 tabbable options, no aria-activedescendant —
    # screen readers heard nothing while arrowing. Same in triggers.
    for rel, seq in (("js/features/composer/slash.js", "slashMenuSeq"),
                     ("js/features/composer/triggers.js", "triggerMenuSeq")):
        src = read(rel)
        assert seq in src, rel
        assert 'role="option" tabindex="-1"' in src, rel
        assert "textarea.setAttribute('aria-activedescendant'" in src, rel
        assert "textarea.removeAttribute('aria-activedescendant')" in src, rel


def test_tab_strip_arrows_keep_focus_on_the_tab():
    # Home arrowed to the Chat tab, activation restored the saved
    # composer caret, and the keyboard journey left the strip.
    tabs = read("js/features/tabs/tabs.js")
    assert "strip.querySelectorAll('[role=\"tab\"]')[next]?.focus();" in tabs


def test_sidebar_resize_focus_is_visible():
    # Was a 2px 55%-accent line (~2.2:1 on paper). P51B123-I: the
    # mark takes --accent-text so a pale/black custom accent keeps
    # it visible too; the preset accent clears 3:1 on both grounds.
    assert ".sidebar-resize:focus-visible::after{width:3px;background:var(--accent-text);}" in CSS
    assert _contrast("#8A4B12", "#F3EDE0") >= 3
    assert _contrast("#DFA66B", "#1C1A17") >= 3
