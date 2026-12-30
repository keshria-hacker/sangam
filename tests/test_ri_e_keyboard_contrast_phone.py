"""Round I lane E: keyboard journey, contrast, phone navigation.

Real-Chromium evidence (desktop 1366 + phone 390, isolated backend):
welcome/login/chat/settings/tabs are keyboard-reachable with visible
focus, menus/dialogs trap and Esc restores focus, the tablist arrows
and Delete work, and measured text contrast passes AA on welcome,
login, chat, settings and the tab picker in light/dark and all three
colour-vision modes. Five genuine defects were reproduced and fixed:

1. Back (phone/browser) with the tab picker or phone drawer open
   switched the tab underneath / left Sangam instead of closing the
   overlay that covered it.
2. Typing while a tab-picker row was focused (after ArrowDown from
   the search box) vanished instead of searching.
3. The composer keyboard focus ring was an 18% accent tint
   (~1.3:1) — effectively invisible; mouse focus keeps the tint.
4. Status text on its soft tint (badges, diffs) fell below AA in
   dark tritanopia (success 4.02:1, danger 4.39:1 worst ground)
   and for dark reasoning (4.40:1); the on-ground test missed it.
5. Phone tabs shrank to 40px wide (td-tight) under a coarse
   pointer, below the 44px target floor used everywhere else.
"""
import json
import math
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles/frontend"
CSS = (FRONTEND / "css/style.css").read_text(encoding="utf-8")
TABS = (FRONTEND / "js/features/tabs/tabs.js").read_text(
    encoding="utf-8")


def _lum(rgb):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _hex_rgb(value):
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


_GROUNDS = {"light": [(0xF3, 0xED, 0xE0), (0xFC, 0xF9, 0xF1),
                      (0xF8, 0xF3, 0xE8)],
            "dark": [(0x1C, 0x1A, 0x17), (0x2A, 0x26, 0x20),
                     (0, 0, 0), (0x23, 0x20, 0x1B)]}
_SIM = {
    "deuteranopia": ((0.625, 0.375, 0), (0.7, 0.3, 0), (0, 0.3, 0.7)),
    "protanopia": ((0.567, 0.433, 0), (0.558, 0.442, 0),
                   (0, 0.242, 0.758)),
    "tritanopia": ((0.95, 0.05, 0), (0, 0.433, 0.567),
                   (0, 0.475, 0.525)),
}


def _palettes():
    script = """
import { COLOUR_VISION_PALETTES }
  from './mainfiles/frontend/js/shared/theme_tokens.js';
console.log(JSON.stringify(COLOUR_VISION_PALETTES));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=ROOT, capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_status_text_on_soft_tint_is_aa_everywhere():
    # Badge/diff text sits on a 14% tint of its own colour; that
    # pairing, not only colour-on-ground, must clear AA.
    for mode, grounds in _palettes().items():
        for ground, colours in grounds.items():
            for colour in colours:
                rgb = _hex_rgb(colour)
                for bg in _GROUNDS[ground]:
                    soft = tuple(rgb[i] * 0.14 + bg[i] * 0.86
                                 for i in range(3))
                    assert _contrast(rgb, soft) >= 4.5, (
                        mode, ground, colour, bg,
                        round(_contrast(rgb, soft), 2))
    # The default (mode-off) dark reasoning badge pairing too.
    assert CSS.count("--reasoning:#B094FC;") == 2
    rgb = _hex_rgb("#B094FC")
    for bg in _GROUNDS["dark"]:
        soft = tuple(rgb[i] * 0.14 + bg[i] * 0.86 for i in range(3))
        assert _contrast(rgb, soft) >= 4.5


def test_tritanopia_dark_still_distinguishable():
    colours = [_hex_rgb(c) for c in
               _palettes()["tritanopia"]["dark"][:4]]
    matrix = _SIM["tritanopia"]
    simulated = [tuple(sum(row[i] * colour[i] for i in range(3))
                       for row in matrix) for colour in colours]
    for i in range(4):
        for j in range(i + 1, 4):
            assert math.dist(simulated[i], simulated[j]) >= 38


def test_back_closes_picker_and_drawer_before_switching_tab():
    popstate = TABS[TABS.index("addEventListener('popstate'"):]
    assert "if ($('#tabPicker')" in popstate
    assert ".sidebar.mobile-open" in popstate
    assert "closeTabPicker(true)" in popstate
    assert "history.pushState({ sangamTab: activeTabId }, '');" \
        in popstate
    # The consume branch runs before the tab switch it protects.
    assert popstate.index("closeTabPicker(true)") \
        < popstate.index("switchTab(open ? id : 'main')")


def test_typing_on_picker_row_searches():
    assert "event.key.length === 1" in TABS
    assert "searchInput.value += event.key;" in TABS
    assert "searchInput.dispatchEvent(new Event('input'" in TABS


def test_composer_keyboard_focus_ring_is_visible():
    assert ".composer:has(.composer-textarea:focus-visible)" in CSS
    ring = CSS[CSS.index(
        ".composer:has(.composer-textarea:focus-visible)"):]
    assert "0 0 0 2px var(--focus-ring)" in ring[:200]
    # The quiet mouse-focus tint stays for non-keyboard focus.
    assert "color-mix(in srgb,var(--accent) 18%,transparent)" in CSS


def test_phone_tabs_keep_44px_targets():
    assert ".td-tight .tab{min-width:44px;}" in CSS
    coarse = CSS[CSS.index(".td-tight .tab{min-width:44px;}") - 60:]
    assert "pointer:coarse" in coarse[:80]
