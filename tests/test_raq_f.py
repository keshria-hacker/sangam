"""Round AQ lane F — speed/a11y/settings search.

Reproduced on the RAP seam tree (CSS cascade audit + python
contrast + settings words absent from schema/sections/guides):
- Coarse drag handles under the 24px WCAG 2.5.8 floor:
  sidebar resize strip 10px, panel divider 12px, sheet
  column-resize strip 7px, poster resize/rotate handles
  16px on screen at any zoom. Slide resize already sits at
  24 and the sheet fill handle expands to 44 (RAP-F); these
  four were missed. Strips widen to 24 coarse (paint line
  unchanged), poster handles expand their hit area to 44.
- AA status chips: Doctor/home doc pills put status text on
  a 15% status tint — dark danger 4.49:1, dark deuteranopia
  success 4.49:1. Knowledge provenance chips sit on the
  16% --*-bg grounds — dark danger 4.41:1. Chip words mix
  85% status + 15% primary text (hue family kept, worst
  case 4.92:1 across themes and colour-vision palettes).
- Colour-vision first paint: eager CSS carries the palette
  colours on a cache miss, but the non-colour cues (toast
  edge styles, dashed invalid outline, info icon/progress)
  lived only in the lazy JS palette, so a first paint on a
  new device / cleared storage had colour-only status.
- Settings search dead ends beside honest guides / real
  homes: "music", "podcast", "video player", "todo",
  "habit", "expense", "resume", "essay", "signature",
  "maps", "navigation", "traffic", "photo editor",
  "document scan", "spam filter", "junk mail",
  "unsubscribe", "esim", "sd card", "keyboard layout",
  "thesaurus", "password generator".
- Speed: settings import/diagnostics dialogs, knowledge
  graph skeleton/reserve/stats, poster snap guides, slide
  present-bar wrap + block focus, create-new menu cap,
  palette empty/hint, hub time/date fields, workflow head
  hint and email/about CLS reserves still sit in eager
  style.css although none can match welcome/login/chat/
  home; they open only after sign-in + interaction, which
  flips surfaces.css first. Chat/home/composer stay eager.

Rejected with reasons: slide-resize 24px coarse is the
accepted WCAG 2.5.8 floor with Alt+arrow keys (RAG-F);
task-list checkboxes in replies are disabled by the
markdown neutraliser, not targets; studio-picker is an
input[type=color] already floored 44 coarse (RAJ-F);
file-chip preview already 44 coarse; email snippet /
calendar weekdays / calendar-more dim primary text at
.75-.85, which stays AA on real grounds; link/citation
host at .75 accent-text stays >=4.99:1; disabled primary/
danger buttons at .85 stay >=4.65:1; isometric figure CSS
is chat content and stays eager; setup CSS is first-run
paint and stays eager; .email-nav select eager width is
overridden by surfaces (13rem) so moving it would regress.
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


def test_coarse_drag_handles_24px_floor():
    surfaces = _read("css/surfaces.css")
    block = surfaces[surfaces.rindex("RAQ-F"):]
    assert "@media (pointer:coarse)" in block
    # Full-height strips widen to the 24px floor, centred.
    for selector in (".sidebar-resize", ".panel-divider",
                     ".sheet-col-resize"):
        assert selector in block, selector
    assert block.count("width:24px") >= 3
    assert "right:-12px" in block  # sheet strip centred
    assert "margin-inline-start:-12px" in block  # divider centred
    # Poster handles: 16px paint + 14px expansion each side
    # (in stage units) = 44px on screen at any zoom.
    assert ".poster-handle-resize::after" in block
    assert ".poster-handle-rotate::after" in block
    assert "inset:calc(-14px / var(--poster-scale))" in block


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


def _blend(fg, bg, o):
    return tuple(o * a + (1 - o) * b for a, b in zip(fg, bg))


def test_status_chip_words_keep_aa():
    surfaces = _read("css/surfaces.css")
    # Chip words are status mixed with primary (doc 85%,
    # provenance 75% since RAS-F), never raw on its tint.
    for cls, token, mix in ((".doc-ok", "success", 85),
                            (".doc-warn", "warning", 85),
                            (".doc-fail", "danger", 85),
                            (".kn-prov-extracted", "success", 75),
                            (".kn-prov-inferred", "warning", 75),
                            (".kn-prov-ambiguous", "danger", 75)):
        match = re.search(re.escape(cls) + r"\s*\{([^}]*)\}", surfaces)
        assert match, cls
        assert (f"color:color-mix(in srgb,var(--{token}) {mix}%,"
                "var(--text-primary))") in match.group(1), cls
    palettes = [
        ({"success": "#176324", "warning": "#7F4F12",
          "danger": "#A02C2C"}, "#262019", "#FCF9F1"),
        ({"success": "#54C07E", "warning": "#E2A13E",
          "danger": "#F07F7F"}, "#EFE7D8", "#2A2620"),
        ({"success": "#0B3D91", "warning": "#5C6200",
          "danger": "#A43450"}, "#262019", "#FCF9F1"),
        ({"success": "#4DA3FF", "warning": "#FFD166",
          "danger": "#FF8A5C"}, "#EFE7D8", "#2A2620"),
        ({"success": "#004D5E", "warning": "#5C6200",
          "danger": "#A43450"}, "#262019", "#FCF9F1"),
        ({"success": "#5FD4C4", "warning": "#FFE066",
          "danger": "#FF8A5C"}, "#EFE7D8", "#2A2620"),
        ({"success": "#176324", "warning": "#78563C",
          "danger": "#7F1D1D"}, "#262019", "#FCF9F1"),
        ({"success": "#35BE5C", "warning": "#FFB26B",
          "danger": "#FF7D5A"}, "#EFE7D8", "#2A2620"),
    ]
    for stats, primary, ground in palettes:
        for status in stats.values():
            fg = _blend(_hex(status), _hex(primary), 0.85)
            # Doc pill 15% tint, knowledge chip 16% bg ground.
            for tint in (0.15, 0.16):
                bg = _blend(_hex(status), _hex(ground), tint)
                assert _ratio(fg, bg) >= 4.5, (status, tint)
    # Light knowledge grounds are solid hex, not tints.
    for status, bg in (("#176324", "#e6f4ea"),
                       ("#7F4F12", "#fef7e0"),
                       ("#A02C2C", "#fce8e6")):
        fg = _blend(_hex(status), _hex("#262019"), 0.85)
        assert _ratio(fg, _hex(bg)) >= 4.5, status


def test_colour_vision_cues_at_first_paint():
    style = _read("css/style.css")
    # Non-colour cues eager, scoped per mode like the lazy
    # palette, so a cache miss still tells status apart by
    # edge style, not colour alone.
    for mode in ("deuteranopia", "protanopia", "tritanopia"):
        scope = f':root[data-colour-vision="{mode}"]'
        assert f"{scope} .toast.success" in style, mode
        assert f"{scope} .toast.warning" in style, mode
        assert f"{scope} .toast.error" in style, mode
        assert f"{scope} .toast.info" in style, mode
        assert f'{scope} [aria-invalid="true"]' in style, mode
    assert "border-left:4px dashed var(--warning)" in style
    assert "border-left:6px double var(--danger)" in style
    assert "outline:2px dashed var(--danger)" in style


def test_settings_search_beginner_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("music podcast video player music player songs",
                 "todo to do habit habits expense expenses",
                 "resume cv essay signature cover letter",
                 "maps navigation directions traffic route",
                 "photo editor edit photo document scan scanner",
                 "spam filter junk mail unsubscribe block sender",
                 "esim sd card usb storage memory card",
                 "keyboard layout thesaurus synonyms antonyms",
                 "password generator generate password strong password"):
        assert term in page, term


def test_interaction_css_deferred_chat_home_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".settings-import-dialog{",
                     ".diagnostics-dialog{",
                     ".settings-import-changes{",
                     ".kn-graph-wrap .sg-skeleton{",
                     ".kn-tabs-reserve{height:2.5rem",
                     ".kn-stats{flex:1 1 auto",
                     ".poster-guide{position:absolute",
                     ".slide-present-bar{flex-wrap:wrap",
                     ".slide-block:focus-visible{",
                     ".create-new-menu{max-width:",
                     ".palette-list:empty{",
                     ".hub-form input[type=\"time\"]",
                     ".wf-canvas-head>.settings-hint{",
                     "[data-email-list]:has(>p:only-child)",
                     "[data-about-body]:has(>p:only-child)"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    # Welcome/login/chat/home/composer stay eager.
    for selector in (".home-view", ".home-card{", ".composer{",
                     ".msg-action-btn{", ".auth-submit",
                     ".figure-card {", ".setup-panel"):
        assert selector in style, selector
    # Moved bases must not clobber later overrides that used
    # to win from surfaces.css: palette hint size and the
    # calendar prev/next width are re-asserted after the
    # moved bases, and the knowledge reserve coarse height
    # travels with its base.
    tail = surfaces[surfaces.index("RAQ-F: moved from eager"):]
    assert ".palette-hint{font-size:var(--text-xs)}" in tail
    assert '[data-cal="prev"],[data-cal="next"]' \
        "{min-width:40px}" in tail
    assert ".kn-tabs-reserve{height:2.75rem;}" in tail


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
<<<<<<< HEAD
    assert total == 421_455, total  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert total == 420_096, total  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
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
