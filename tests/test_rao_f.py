"""Round AO lane F — speed/a11y.

Reproduced on the RAN seam tree (CSS cascade audit + python
contrast + settings words absent from schema/sections/guides):
- Coarse width is half the target: workflow wire-delete is an
  .icon-btn (44px floor) but surfaces.css
  .wf-canvas-editor .wf-edge-del{width:28px} outranks it and
  loads last — 28x44. Workflow zoom buttons keep
  .wf-zoom .wf-zoom-btn{min-width:40px} over the coarse 44px
  width floor — 40 wide. The email bulk-select checkbox is a
  standalone 20x20 target beside the row button (no label row
  to carry the floor). The composer More hint row keeps
  surfaces .composer-more>.settings-hint{min-height:36px}
  over the eager phone 44px row rule (same specificity, this
  sheet last).
- AA through opacity: a change-review card marked undo sits
  at opacity .85; its added/removed words (success on
  success-soft, danger-strong on danger-soft) fall to
  3.98/3.74:1 light and 4.46/4.29:1 dark — under AA even at
  .9 for removed words light (4.07:1), so the dimming goes.
- Settings search dead ends beside honest guides / real
  homes: "screen recording", "invert colours", "flash
  alerts", "mono audio", "hearing aid", "voice control",
  "switch control", "eye tracking", "sticky keys", "slow
  keys", "natural scrolling", "pinch zoom", "tap to click",
  "scroll direction", "airplane mode", "sim card",
  "software update", "restart", "shutdown", "passcode",
  "location history", "search history", "recently deleted",
  "cloud backup", "notification history", "snooze",
  "adaptive brightness", "display size", "underline links",
  "equalizer", "spatial audio", "barcode", "compass",
  "developer options", "dns".
- Colour-vision first paint: RAN-F put status/soft/focus
  eager, but --success-bg/--warning-bg/--danger-bg,
  --danger-rgb and the seven --hljs-* code colours still
  live only in the lazy palette; worse, body[data-code-theme]
  redefines --hljs-* on <body>, so the lazy :root palette
  never reaches code at all, and a flipped code block keeps
  default soft/bg/rgb/on-danger grounds under the mode.
- Speed: Doctor checks, settings sub-nav, appearance preset
  gallery and segmented/lane/gallery/card/toolbar CSS still
  sits in eager style.css although none can match welcome/
  login/chat/home; they open only after sign-in +
  interaction, which flips surfaces.css first. Home rows/
  cards and the home quick-note prompt row/box stay eager
  (landing screen).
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


def test_coarse_width_and_row_floors_44px():
    surfaces = _read("css/surfaces.css")
    block = surfaces[surfaces.rindex("RAO-F"):]
    assert "@media (pointer:coarse)" in block
    for selector in (".wf-canvas-editor .wf-edge-del",
                     ".wf-zoom .wf-zoom-btn",
                     '.email-row-wrap input[type="checkbox"]'):
        assert selector in block, selector
    assert "min-width:44px" in block
    assert ".composer-more>.settings-hint" in block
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


def test_undo_card_words_keep_aa():
    surfaces = _read("css/surfaces.css")
    match = re.search(
        r'\.change-review-card\[data-decision="undo"\]\{([^}]*)\}',
        surfaces)
    assert match
    opacity_match = re.search(r"opacity:([0-9.]+)", match.group(1))
    opacity = float(opacity_match.group(1)) if opacity_match else 1.0
    # ins/del words on their soft grounds, card over raised page.
    cases = [("#176324", "#F8F3E8", "#FCF9F1"),
             ("#A63636", "#F8F3E8", "#FCF9F1"),
             ("#54C07E", "#23201B", "#2A2620"),
             ("#F28A8A", "#23201B", "#2A2620")]
    for text, card, page in cases:
        soft = tuple(0.14 * a + 0.86 * b
                     for a, b in zip(_hex(text), _hex(card), strict=True))
        blend = lambda fg, bg: tuple(  # noqa: E731
            opacity * a + (1 - opacity) * b
            for a, b in zip(fg, bg, strict=True))
        assert _ratio(blend(_hex(text), _hex(page)),
                      blend(soft, _hex(page))) >= 4.5, \
            (text, opacity)


def test_settings_search_beginner_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("screen recording record screen",
                 "invert colours invert colors",
                 "flash alerts mono audio hearing",
                 "voice control switch control eye tracking",
                 "sticky keys slow keys caps lock",
                 "natural scrolling pinch zoom tap click",
                 "airplane mode aeroplane mode sim card mobile data",
                 "software update system update restart shutdown",
                 "passcode profile picture",
                 "location history search history",
                 "recently deleted cloud backup",
                 "notification history snooze badge",
                 "adaptive brightness auto brightness display size underline links",
                 "equalizer spatial audio dolby",
                 "barcode compass developer options usb debugging dns"):
        assert term in page, term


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


def _soft(hex_colour: str) -> str:
    rgb = [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]
    return f"rgba({','.join(str(x) for x in rgb)},.14)"


def _rgb(hex_colour: str) -> str:
    return ",".join(str(int(hex_colour[i:i + 2], 16))
                    for i in (1, 3, 5))


def _palette_decls(colours, ground):
    success, warning, danger, info, reasoning = colours
    on_danger = "#FFF9F8" if ground == "light" else "#241A12"
    return (
        f"--success-bg:{_soft(success)}!important",
        f"--warning-bg:{_soft(warning)}!important",
        f"--danger-bg:{_soft(danger)}!important",
        f"--danger-rgb:{_rgb(danger)}!important",
        f"--on-danger:{on_danger}!important",
        f"--success-soft:{_soft(success)}!important",
        f"--warning-soft:{_soft(warning)}!important",
        f"--danger-soft:{_soft(danger)}!important",
        f"--info-soft:{_soft(info)}!important",
        f"--reasoning-soft:{_soft(reasoning)}!important",
        f"--hljs-keyword:{danger}!important",
        f"--hljs-string:{success}!important",
        f"--hljs-number:{info}!important",
        f"--hljs-title:{reasoning}!important",
        f"--hljs-type:{info}!important",
        f"--hljs-attr:{info}!important",
        f"--hljs-variable:{warning}!important",
    )


def test_colour_vision_bg_rgb_and_code_paint_eagerly():
    style = _read("css/style.css")
    for mode, grounds in _PALETTES.items():
        for ground, colours in grounds.items():
            if ground == "light":
                match = re.search(
                    r':root\[data-colour-vision="' + mode
                    + r'"\]\{([^}]*)\}', style)
                code = re.search(
                    r':root\[data-colour-vision="' + mode
                    + r'"\] body\[data-code-theme="github"\] '
                    + r'\.code-block\{([^}]*)\}', style)
            else:
                match = re.search(
                    r':root\[data-theme="dark"\]\[data-colour-vision="'
                    + mode + r'"\][^{]*\{([^}]*)\}', style)
                code = re.search(
                    r':root\[data-colour-vision="' + mode
                    + r'"\] body\[data-code-theme="github-dark"\] '
                    + r'\.code-block\{([^}]*)\}', style)
            assert match and code, (mode, ground)
            for decl in _palette_decls(colours, ground):
                assert decl in match.group(1), (mode, ground, decl)
                # The flipped code block redefines its own
                # grounds/code colours; the palette must win
                # there too, whichever app theme flipped it.
                assert decl in code.group(1), \
                    (mode, ground, "code", decl)


def test_post_signin_css_deferred_home_stays_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".doctor-view", ".doc-checks {",
                     ".doc-check {", ".doc-check-body {",
                     ".doc-pill {", ".doc-fix {",
                     ".sp-subnav{", ".sp-subnav-chip{flex:0 0 auto",
                     ".sg-preset-grid{display:grid", ".sg-preset-card{",
                     ".sg-preset-label{", ".sg-segmented{display:inline-flex",
                     ".sg-segment{border:none", ".sg-lane{",
                     ".sg-gallery,.sg-card-grid{display:grid", ".sg-card{background:var(--surface-raised)",
                     ".sg-card-text{", ".sg-toolbar{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    # Home is the landing screen after sign-in: stays eager.
    assert ".home-view" in style
    assert ".home-card{" in style
    assert ".sg-prompt-row{" in style
    assert ".sg-prompt-box{" in style
    # Moved bases must not clobber the later overrides that
    # used to win from surfaces/style: sub-nav wrap at narrow
    # container, 40px desktop chip, preset 2-column phone grid.
    tail = surfaces[surfaces.index("RAO-F: moved from eager"):]
    assert "@container (max-width:820px)" in tail
    assert ".sp-subnav{flex-wrap:wrap" in tail
    assert ".sp-subnav-chip{min-height:40px" in tail
    assert "@media (max-width:680px)" in tail
    assert ".sg-preset-grid{grid-template-columns:repeat(2,1fr)}" \
        in tail
    assert "minmax(min(150px,100%),1fr)" in tail
    assert ".sg-segment{min-height:40px;min-width:40px}" in tail
    assert ".sg-gallery,.sg-card-grid{grid-template-columns:1fr}" \
        in tail
    assert "-webkit-line-clamp:unset" in tail
    assert "-webkit-line-clamp:6" in tail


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
    assert total < 423_061, total  # RAN seam pin; lane reclaims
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
