"""P51B15-C: tab-picker scroll, fold filter chips, focus-ring guard.

Measured before (probe_p51b15_c_ui, 60/75): the "+" tab picker's
bottom rows (Settings, All features, Customise this menu) painted
at y 821..957 inside an 844px viewport — the flex list would not
shrink (min-height:auto), so the capped menu never scrolled and
those rows were unreachable on phone/landscape. The model menu's
"Auto routing" filter chip sat at right=288 in a 280px fold
viewport (scroll row, no cue). A pale custom accent left the
derived focus ring at 1.05:1 on paper (yellow), white 1.13,
green 1.20; black on ink 1.16, black on OLED 1.00 — keyboard
focus invisible although on-accent was guarded.
"""
import json
import re
import struct
import subprocess
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
TOKENS_URL = (ROOT / "mainfiles/frontend/js/shared/theme_tokens.js").as_uri()


def test_tab_picker_list_scrolls_inside_capped_menu():
    block = CSS[CSS.index("P51B15-C:"):]
    assert ".tab-picker-list{min-height:0}" in block
    assert ".tab-picker-search{flex:none}" in block
    # The cap it scrolls inside is still there.
    assert "max-height:70vh" in CSS
    assert ".tab-picker-list{overflow-y:auto;" in SURFACES


def test_fold_model_filter_chips_wrap_onscreen():
    block = CSS[CSS.index("P51B15-C:"):]
    assert "@media (max-width:311px)" in block
    assert ".model-provider-filters{flex-wrap:wrap;overflow-x:visible}" \
        in block
    # >=312px keeps the one-row scroll strip (320/390 unchanged).
    assert ".model-provider-filters{display:flex;" in SURFACES
    assert "overflow-x:auto" in CSS


def _node(body):
    script = (
        "import { deriveFocusRing, applyThemeTokens, clearThemeTokens,"
        f" contrastRatio, parseColorToRgb }} from {json.dumps(TOKENS_URL)};\n"
        + body)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def test_custom_accent_focus_ring_always_visible():
    out = _node("""
        const grounds = {light: [243,237,224], dark: [28,26,23],
                         oled: [0,0,0]};
        const accents = ['#FFEB00','#FFFFFF','#000000','#00FF00',
                         '#1010FF','#808080','#FF0000','#8A4B12'];
        const rows = [];
        for (const [theme, bg] of Object.entries(grounds))
          for (const hex of accents) {
            const rgb = parseColorToRgb(hex).slice(0, 3);
            const ring = deriveFocusRing(rgb, bg);
            rows.push({theme, hex, ring,
              ratio: contrastRatio(parseColorToRgb(ring).slice(0,3), bg)});
          }
        // Full sweep: no accent/ground pair drops below the floor.
        let worst = 99;
        for (const bg of Object.values(grounds))
          for (let r = 0; r < 256; r += 51)
            for (let g = 0; g < 256; g += 51)
              for (let b = 0; b < 256; b += 51) {
                const ring = deriveFocusRing([r, g, b], bg);
                worst = Math.min(worst,
                  contrastRatio(parseColorToRgb(ring).slice(0,3), bg));
              }
        console.log(JSON.stringify({rows, worst}));
    """)
    assert out["worst"] >= 3.5, out["worst"]
    for row in out["rows"]:
        assert row["ratio"] >= 3.5, row


def test_apply_derives_focus_unless_explicit_and_oled_lightens():
    out = _node("""
        const props = new Map();
        let theme = 'light';
        globalThis.document = { documentElement: {
          getAttribute: (n) => n === 'data-theme' ? theme : null,
          style: {
            setProperty: (k, v) => props.set(k, v),
            removeProperty: (k) => props.delete(k),
            getPropertyValue: (k) => props.get(k) ?? '',
          },
        }};
        applyThemeTokens(JSON.stringify({'--accent': '#FFEB00'}));
        const pale = Object.fromEntries(props);
        applyThemeTokens(JSON.stringify(
          {'--accent': '#FFEB00', '--focus-ring': '#123456'}));
        const explicit = Object.fromEntries(props);
        theme = 'oled';
        applyThemeTokens(JSON.stringify({'--accent': '#000000'}));
        const oled = Object.fromEntries(props);
        applyThemeTokens(JSON.stringify({'--bg-base': '#111111'}));
        const noAccent = Object.fromEntries(props);
        clearThemeTokens();
        console.log(JSON.stringify(
          {pale, explicit, oled, noAccent, cleared: props.size}));
    """)
    assert out["pale"]["--focus-ring"] != "#FFEB00"
    assert out["explicit"]["--focus-ring"] == "#123456"
    assert out["oled"]["--focus-ring"] != "#000000"
    # OLED is a dark ground: accent-soft lightens, never darkens.
    assert out["oled"]["--accent-soft"] != "#000000"
    assert "--focus-ring" not in out["noAccent"]
    assert out["cleared"] == 0


def test_whole_look_and_taskbar_logo_held():
    saved = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js") \
        .read_text(encoding="utf-8")
    options = saved[saved.index("export const LOOK_OPTIONS"):
                    saved.index("export const LOOK_NUMBER_RANGES")]
    numbers = saved[saved.index("export const LOOK_NUMBER_RANGES"):
                    saved.index("export const LOOK_BOOLEAN_KEYS")]
    booleans = saved[saved.index("export const LOOK_BOOLEAN_KEYS"):
                     saved.index("export const LOOK_STRING_KEYS")]
    strings = saved[saved.index("export const LOOK_STRING_KEYS"):
                    saved.index("export const LOOK_KEYS")]
    count = (len(re.findall(r"^  \w+:", options, re.M))
             + len(re.findall(r"\w+: \[", numbers))
             + len(re.findall(r"'(\w+)'", booleans))
             + len(re.findall(r"'(\w+)'", strings)))
    assert count == 62, count  # P51B18-C: + announcementBannerType
    manifest = json.loads(
        (ROOT / "mainfiles/frontend/manifest.json")
        .read_text(encoding="utf-8"))
    icons = {(i["sizes"], i["purpose"]): i["src"]
             for i in manifest["icons"]}
    assert icons[("512x512", "any")] == "assets/icon-512-tile.png"
    assert icons[("512x512", "maskable")] == \
        "assets/icon-maskable-512.png"
    assert icons[("192x192", "any")] == "assets/icon-192.png"
    for name, size in [("logo.png", 256), ("logo-dark.png", 256),
                       ("icon-192.png", 192), ("icon-512.png", 512),
                       ("icon-512-tile.png", 512),
                       ("icon-maskable-512.png", 512)]:
        data = (ROOT / "mainfiles/frontend/assets" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", name
        w, h = struct.unpack(">II", data[16:24])
        assert (w, h) == (size, size), (name, w, h)
    ico = (ROOT / "desktop/Sangam.ico").read_bytes()
    reserved, kind, n = struct.unpack("<HHH", ico[:6])
    assert (reserved, kind) == (0, 1) and n >= 20
    sizes = sorted(ico[6 + 16 * i] or 256 for i in range(n))
    for needed in (16, 32, 48, 256):
        assert needed in sizes, sizes
    index = (ROOT / "mainfiles/frontend/index.html").read_text(
        encoding="utf-8")
    assert 'href="assets/logo.png"' in index
    assert 'href="assets/logo-dark.png"' in index
    assert 'rel="apple-touch-icon" href="assets/icon-192.png"' in index
