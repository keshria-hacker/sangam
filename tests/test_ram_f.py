"""Round AM lane F — speed/beginner/a11y.

Reproduced on the RAL seam tree (Chromium coarse pointer 390px,
mocked auth only; python contrast; settings search driven in the
real Settings page):
- Beginner first-run: the two links a no-money beginner must tap
  on setup Step 2 ("Get a Gemini key", "ollama.com/download")
  measured 15px tall — text lines, not 44px coarse targets
  (the Settings twin .provider-key-link was floored in RU-E,
  the setup panel links were missed).
- Disabled/dimmed text under AA through opacity, beyond the
  RAL-F set: generic button[aria-disabled] .75 puts
  secondary-text busy buttons at 3.66:1 light; calendar
  other-month cells .68 at 3.28:1; undone change-review cards
  .65 at 3.15:1; busy files list .55 at 2.44:1 (secondary).
- Settings search dead ends / misleads beside real controls or
  honest guides: "enter key", "getting started"/"tutorial"/
  "setup again", "emoji" (avatar emoji exists), "bold text",
  "fullscreen"/"full screen" (misled to panel width),
  "keep screen on"/"landscape", "download app",
  "share with friend"/"invite friend", "premium"/"free plan"/
  "pricing" (suggested "writing"), "print chat"/"export pdf",
  "delete chats"/"clear chats"/"archive chats" (misled to
  public links), "storage full"/"free space", "kids"/
  "parental control"/"safe search", "antivirus"/"malware"/
  "hacked", "headphones"/"noise cancellation",
  "mobile data"/"airplane mode", "voice assistant"/
  "speak hindi", "broken"/"fix problem"/"not working"
  (misled to presets), "left handed"/"one hand",
  "distraction free", "pomodoro", "data usage".
  Rejected after probing: "calculator"/"college" are not
  settings — an honest no-match is right there.
- Colour-blind first paint: the palette lives only in the lazy
  theme_tokens module plus a localStorage cache. Cache miss
  (new device, cleared storage, restored settings) paints the
  default red/green status colours until the lazy module
  arrives, although index.html already sets data-colour-vision
  pre-paint. The five status colours + accent guards belong in
  eager style.css; the lazy module still adds soft grounds,
  focus ring, code colours and non-colour cues.
- Speed: Design-your-Sangam / Theme Studio / research-depth /
  data-form / diagrams-actions / writing-cleanup CSS (~8.5 KB
  raw) still sits in eager style.css although none of it can
  match welcome/login/chat/setup; those surfaces open only
  after sign-in + interaction, which flips surfaces.css first.
  The later eager design-lane overrides relocate after the
  moved base; .setup-key-input (first-run) stays eager.
"""
from __future__ import annotations

import gzip
import os
import re
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_setup_step2_links_are_coarse_44px():
    style = _read("css/style.css")
    block = style[style.rindex("RAM-F"):]
    assert "@media (pointer:coarse)" in block
    assert ".setup-panel .settings-hint a" in block
    assert "min-height:44px" in block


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


def _effective(text, elem_bg, page, opacity):
    blend = lambda fg, bg: tuple(  # noqa: E731
        opacity * a + (1 - opacity) * b for a, b in zip(fg, bg, strict=True))
    return _ratio(blend(text, page), blend(elem_bg, page))


def _opacity(css: str, selector: str) -> float:
    match = re.search(re.escape(selector) + r"\{[^}]*opacity:([0-9.]+)",
                      css)
    assert match, selector
    return float(match.group(1))


def test_dimmed_and_busy_text_keeps_aa():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # Secondary text is the worst case in each dimmed surface.
    cases = [
        (style, 'button[aria-disabled="true"]:not(.popover-option)'
                ':not(.slash-item)',
         [("#5C5344", "#F3EDE0", "#F3EDE0"),
          ("#B4AA97", "#1C1A17", "#1C1A17")]),
        (surfaces, ".calendar-cell-dim",
         [("#5C5344", "#F8F3E8", "#F3EDE0"),
          ("#B4AA97", "#23201B", "#1C1A17")]),
        (surfaces, '.change-review-card[data-decision="undo"]',
         [("#5C5344", "#FCF9F1", "#F8F3E8"),
          ("#B4AA97", "#2A2620", "#23201B")]),
        (surfaces, '.files-workspace ul[aria-busy="true"]',  # RAU-F: deferred
         [("#5C5344", "#F3EDE0", "#F3EDE0"),
          ("#B4AA97", "#1C1A17", "#1C1A17")]),
        (surfaces, '.revision-diff-controls [aria-disabled="true"]',
         [("#5C5344", "#FCF9F1", "#F3EDE0"),
          ("#B4AA97", "#2A2620", "#1C1A17")]),
    ]
    for css, selector, grounds in cases:
        opacity = _opacity(css, selector)
        for text, elem_bg, page in grounds:
            assert _effective(_hex(text), _hex(elem_bg),
                              _hex(page), opacity) >= 4.5, \
                (selector, opacity, text, elem_bg)


def test_settings_search_beginner_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("getting started tutorial setup again",
                 "emoji",
                 "bold text",
                 "fullscreen full screen landscape",
                 "keep screen on screen timeout",
                 "friend friends",
                 "premium free plan pricing",
                 "print chat export pdf",
                 "delete chats clear chats archive chats",
                 "storage full free space",
                 "kids parental control safe search",
                 "antivirus malware hacked",
                 "headphones earphone earphones noise cancellation background noise",
                 "mobile data airplane",
                 "left handed one hand",
                 "distraction free",
                 "pomodoro"):
        assert term in page, term
    # Section term additions (download app, voice assistant /
    # speak hindi, broken / fix problem, data usage).
    assert "install download app application pwa home screen shortcut icon" \
        in page and "download" in page.split(
            "id: 'devices'")[1].split("terms:")[1].split("'")[1]
    voice_terms = page.split("id: 'voice'")[1].split("terms:")[1] \
        .split("'")[1]
    assert "assistant" in voice_terms and "hindi" in voice_terms
    doctor_terms = page.split("id: 'doctor'")[1].split("terms:")[1] \
        .split("'")[1]
    for word in ("broken", "fix", "problem", "working"):
        assert word in doctor_terms, word
    usage_terms = page.split("id: 'usage'")[1].split("terms:")[1] \
        .split("'")[1]
    assert "data" in usage_terms.split()
    # "enter key" reaches Send message with via schema synonyms.
    schema = _read("js/shared/settings_schema.js")
    assert "key: ['enter', 'send']" in schema
    assert "'with',  // RAM-F" in schema


# [success, warning, danger, info, reasoning] per mode/ground —
# must mirror COLOUR_VISION_PALETTES in shared/theme_tokens.js.
_PALETTES = {
    "deuteranopia": {
        "light": ["#0B3D91", "#5C6200", "#A43450", "#7B2D8B",
                  "#00695F"],
        "dark": ["#4DA3FF", "#FFD166", "#FF8A5C", "#C9A8E0",
                 "#5FD4C4"],
    },
    "protanopia": {
        "light": ["#004D5E", "#5C6200", "#A43450", "#6A3FA0",
                  "#0B3D91"],
        "dark": ["#5FD4C4", "#FFE066", "#FF8A5C", "#D0A2F7",
                 "#4DA3FF"],
    },
    "tritanopia": {
        "light": ["#176324", "#78563C", "#7F1D1D", "#923A90",
                  "#5B3A8E"],
        "dark": ["#35BE5C", "#FFB26B", "#FF7D5A", "#E879C6",
                 "#C9A8E0"],
    },
}


def test_colour_vision_status_colours_paint_eagerly():
    style = _read("css/style.css")
    tokens = _read("js/shared/theme_tokens.js")
    names = ["success", "warning", "danger", "info", "reasoning"]
    for mode, grounds in _PALETTES.items():
        # The eager copy must not drift from the lazy palette.
        for _ground, colours in grounds.items():
            for colour in colours:
                assert colour in tokens, (mode, colour)
        light = re.search(
            r':root\[data-colour-vision="' + mode + r'"\]\{([^}]*)\}',
            style)
        assert light, mode
        for name, colour in zip(names, grounds["light"], strict=True):
            assert f"--{name}:{colour}!important" in light.group(1), \
                (mode, name)
        dark = re.search(
            r':root\[data-theme="dark"\]\[data-colour-vision="'
            + mode + r'"\][^{]*\{([^}]*)\}', style)
        assert dark, mode
        for name, colour in zip(names, grounds["dark"], strict=True):
            assert f"--{name}:{colour}!important" in dark.group(1), \
                (mode, name)
    # Accent guards travel too (leaf / blue+teal collisions).
    assert '[data-colour-vision="deuteranopia"][data-accent="leaf"]' \
        in style
    assert '[data-colour-vision="tritanopia"][data-accent="blue"]' \
        in style
    # Pre-paint still sets the mode before first paint.
    assert "r.dataset.colourVision=cv" in _read("index.html")


def test_design_studio_css_deferred_setup_stays_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".design-groups{", ".design-group{",
                     ".studio-preview{", ".studio-accent{",
                     ".studio-tabbar{", ".derived-chip{",
                     "[data-depth-fieldset]{", ".data-form label{",
                     ".sp-section-subtitle{",
                     ".diagrams-editor-actions{", ".qp-actions{"):
        assert not re.search(r"^" + re.escape(selector), style,
                             re.M), selector
        assert selector in surfaces, selector
    # First-run setup key field can paint before any interaction.
    assert ".setup-key-input{" in style
    # Later design-lane overrides relocated after the moved base
    # so the base cannot clobber them.
    base = surfaces.index(".design-group{")
    assert surfaces.index(
        ".design-group{display:grid;grid-template-columns:9.5em",
        base) > base
    assert surfaces.index(
        ".design-control-name{flex:0 0 11em;}", base) > base
    # Existing surfaces overrides still win over the moved base.
    assert surfaces.index(
        ".design-control .sg-segment{flex:1 1 auto", base) > base
    assert surfaces.index(
        ".studio-row > .studio-name-input", base) > base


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
    assert total < 423_902, total  # RAL seam pin; lane reclaims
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
    assert stale == [], stale
