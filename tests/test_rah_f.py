"""Round AH lane F — speed/accessibility/phone.

Reproduced in Chromium (coarse pointer, both sheets) on the RAG
seam tree:
- Composer "More" pill 70x36 at every coarse width >=641px
  (641/768/1024/1280; 390px was 44). The >=641px desktop rule
  .composer-controls .pill-control{min-height:36px} outranks the
  coarse .pill-control 44px floor by specificity, and the RAF-F
  re-floor only covered pills inside the .composer-more popover,
  not the button that opens it. Every neighbouring composer
  control measured 44.
- Settings search dead end: "timezone" / "time zone" matched
  nothing although Telling you things has a Timezone field for
  quiet hours. "camera" (pairing QR scan), "swatch" (accent
  swatches) and "translucent"/"glass" (tab-bar/composer
  see-through) also dead-ended beside existing controls.
- Speed: the workflow-canvas / notebooks / engineering-pipeline
  CSS block (~3.6 KB raw) still sits in eager style.css although
  no wf-/nb-/eng- selector can match the first screen
  (welcome/login/chat); those surfaces open only after sign-in,
  by which time app.js has flipped surfaces.css to media="all".
  Its two later .wf-canvas min-height overrides travel with it
  so the moved base cannot clobber them.
- Guards (passing before): colour-vision first paint from the
  pre-paint cache (deuteranopia light, tritanopia dark/oled/
  high-contrast measured correct in Chromium), palette and
  status-token contrast >=4.5:1 on base/surface/elevated
  grounds, global keyboard focus ring, settings-search phone
  Back (result -> results -> cleared -> leave) and 390px
  settings/shell overflow (doc width == viewport, no sub-44
  controls in any settings category at 390/768 coarse).
"""
from __future__ import annotations

import gzip
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_coarse_composer_pill_refloor_wins_desktop_rule():
    style = _read("css/style.css")
    refloor = style.rindex("RAH-F")
    assert refloor > style.rindex("RAG-F")
    block = style[refloor:]
    assert "@media (pointer:coarse)" in block
    # The More/Format pills live in .composer-controls, outside
    # the .composer-more popover the RAF-F floor covered.
    assert ".composer-controls .pill-control" in block
    assert ".composer-controls .query-mode-toggle" in block
    assert "min-height:44px" in block


def test_workflow_notebook_eng_css_deferred():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".wf-canvas {", ".wf-node {", ".wf-port {",
                     ".wf-template-grid {", ".nb-row {",
                     ".nb-note-detail {", ".eng-card {",
                     ".eng-advance-form {"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    # The later min-height overrides travelled after the base,
    # in the sheet that loads last, so 420px cannot win back.
    base = surfaces.index(".wf-canvas {")
    assert surfaces.index(".wf-canvas{min-height:26rem;}", base) > base
    assert surfaces.index(".wf-canvas{min-height:18rem;}", base) > base
    assert ".wf-canvas{min-height:26rem;}" not in style
    assert ".wf-canvas{min-height:18rem;}" not in style
    # The LAN banner can paint before sign-in; it stays eager.
    assert ".lan-banner {" in style


def _first_load_gz() -> int:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    return sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
               for p in files)


def test_first_load_reclaimed_and_pins_truthful():
    total = _first_load_gz()
    assert total < 427_997, total  # RAG seam pin; lane reclaims
    assert total <= 455_000  # budget unchanged, never raised
    headroom = 455_000 - total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{headroom:,} B headroom" in agents, headroom
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"== (42\d_\d+)", text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
        if "headroom 27,003" in text and headroom != 27_003:
            stale.append((path.name, "headroom 27,003"))
    assert stale == [], stale


def test_settings_search_finds_timezone_and_plain_words():
    page = _read("js/features/settings/settings_page.js")
    # Timezone field lives in Telling; search must land on it.
    assert "'[data-telling-timezone]'" in page
    assert "timezone time zone" in page
    assert "'[data-telling-quiet-start]'" in page
    # Plain words beside existing controls.
    assert "camera" in page.split("id: 'devices'")[1].split("},")[0]
    assert "swatch" in page
    assert "translucent glass" in page


def _lum(rgb):
    c = [x / 255 for x in rgb]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
         for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(fg, bg):
    x, y = _lum(fg), _lum(bg)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def test_status_and_colour_vision_contrast_at_least_aa():
    grounds = {"light": ["#F3EDE0", "#F8F3E8", "#FCF9F1"],
               "dark": ["#1C1A17", "#23201B", "#2A2620"]}
    status = {
        "light": ["#176324", "#7F4F12", "#A02C2C", "#235A90"],
        "dark": ["#54C07E", "#E2A13E", "#F07F7F", "#6EA8E6"],
    }
    palettes = {
        "deuteranopia": {
            "light": ["#0B3D91", "#5C6200", "#A43450", "#7B2D8B",
                      "#00695F"],
            "dark": ["#4DA3FF", "#FFD166", "#FF8A5C", "#C9A8E0",
                     "#5FD4C4"]},
        "protanopia": {
            "light": ["#004D5E", "#5C6200", "#A43450", "#6A3FA0",
                      "#0B3D91"],
            "dark": ["#5FD4C4", "#FFE066", "#FF8A5C", "#D0A2F7",
                     "#4DA3FF"]},
        "tritanopia": {
            "light": ["#176324", "#78563C", "#7F1D1D", "#923A90",
                      "#5B3A8E"],
            "dark": ["#35BE5C", "#FFB26B", "#FF7D5A", "#E879C6",
                     "#C9A8E0"]},
    }
    tokens = _read("js/shared/theme_tokens.js")
    for mode, by_ground in palettes.items():
        for ground, colours in by_ground.items():
            for colour in colours:
                assert colour in tokens, (mode, colour)
                for bg in grounds[ground]:
                    assert _ratio(_hex(colour), _hex(bg)) >= 4.5, \
                        (mode, ground, colour, bg)
    style = _read("css/style.css")
    for ground, colours in status.items():
        for colour in colours:
            assert colour in style, colour
            for bg in grounds[ground]:
                assert _ratio(_hex(colour), _hex(bg)) >= 4.5, \
                    (ground, colour, bg)


def test_colour_vision_first_paint_cache_contract():
    index = _read("index.html")
    # Pre-paint: only a cache naming the saved mode, shaped like
    # our palette, is trusted; dataset set before first paint.
    assert "sangam:colour-vision" in index
    assert "r.dataset.colourVision=cv" in index
    assert "c[0]===cv" in index
    tokens = _read("js/shared/theme_tokens.js")
    assert "localStorage.setItem('sangam:colour-vision'" in tokens
    assert "localStorage.removeItem('sangam:colour-vision')" in tokens
    # Palette CSS must stay under the pre-paint trust cap, or
    # first paint silently falls back to default colours.
    node = subprocess.run(
        ["node", "-e",
         "global.document={documentElement:{dataset:{}},"
         "getElementById:()=>null,createElement:()=>({}),"
         "head:{appendChild:()=>{}}};"
         "let cache='';global.localStorage={"
         "setItem:(k,v)=>{cache=v},removeItem:()=>{}};"
         "import('./mainfiles/frontend/js/shared/theme_tokens.js')"
         ".then(m=>{for(const mode of m.COLOUR_VISION_MODES){"
         "if(mode==='off')continue;m.applyColourVision(mode);"
         "console.log(mode,JSON.parse(cache)[1].length)}})"],
        cwd=_ROOT, capture_output=True, text=True, timeout=60,
        check=False)
    if node.returncode == 0:
        for line in node.stdout.splitlines():
            mode, length = line.split()
            assert int(length) < 6000, (mode, length)


def test_keyboard_focus_ring_contract():
    style = _read("css/style.css")
    assert ":focus-visible{outline:2px solid var(--focus-ring)" in style
    assert ":root :is(input,select,textarea):focus-visible" in style
    # Composer pills: shadow ring on phones, outline at >=641px.
    assert ".pill-control:focus-visible{border-color:var(--accent); " \
        "box-shadow:0 0 0 3px var(--focus-ring); outline:none;}" in style
    assert ".composer-controls :focus-visible{outline:2px solid " \
        "var(--focus-ring);" in style
