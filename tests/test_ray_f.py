"""Round AY lane F — speed/accessibility/settings search.

Reproduced on the RAX seam tree (Chromium coarse fixtures with
real ancestors at 390/768/1024/1280 + python contrast +
settings search word probe), fresh beyond AX:
- Coarse 44px width floor missed (heights already 44): a short
  goal title ("AI") as .hub-goal-title measured 13.5 wide and
  the same title as a task's .hub-goal-link 34.3 wide ("Open"
  probe; the link text is the goal title itself).
- Colour-vision: pressed Keep/Undo (change review), pressed
  Favourite (conversation overview) and the pressed Voice /
  Temporary toggle pills changed only accent border/text
  colour — no weight, line or shape named the pressed state,
  and all three were missing from the FIX11 inset-line list.
  The inset border-control line measures >=3:1 on every
  ground both themes (RAX-F pairs).
- Settings search dead ends: assignment/viva/hall ticket,
  carpenter/painter/maid/shifting, jewellery/gift/flowers/
  cake, lawyer/contract/property registry — honest guides,
  no fake switches, no promise of filing, booking or paying.
- Speed: library/knowledge section panels, hub header/grid,
  lib-kind/sp-quick-label/sp-row-group duplicate fragments,
  calendar day-number and slide-move duplicate bases and
  the lib-card
  content-visibility reserve sat in eager style.css although
  they cannot match welcome/login/chat/home first paint;
  surfaces.css flips on first interaction/idle after sign-in,
  before a tool or Settings can render. Guards stay eager:
  .auth-kicker (welcome), .sg-card, .home-view, .composer.

Rejected with reasons: library-tab Code/Data (51.9/50.1 wide),
calendar chip/more (cell-wide / 58.7), file-chip name (44),
version pager (44x44), chat-panel tabs (role=tab, coarse 44
already), queue Put back/Steer/Cancel, popover options
(two-line rows), auth-lang options (full-width names),
outline/kn-graph/sp-cat rows (full width), artwork None and
slide thumb (grid/preview sized), citation Open source,
auth link buttons, accent-border tab rows and sheet-tab
accent line (accent >=5.8:1 on their grounds), status text
on tint grounds (AA), disabled .btn/.btn-secondary words
(primary on elevated-2 at .75 stays >=5.8:1), calendar
weekday/more and email snippet opacity (primary, >=6.2:1),
code/chart/figure/diagram CSS (restored-history paint),
CLS reserves with a later surfaces override (liveRuns etc).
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


def test_coarse_hub_goal_width_floor():
    surfaces = _read("css/surfaces.css")
    tail = surfaces[surfaces.rindex("RAY-F"):]
    assert "@media (pointer:coarse)" in tail
    assert ".hub-goal-title,.hub-goal-link{min-width:44px}" in tail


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


def test_pressed_rows_inset_line_colour_vision():
    style = _read("css/style.css")
    fix11 = style[style.index("FIX11-UI: selected"):]
    fix11 = fix11[:fix11.index("box-shadow:inset")]
    for selector in (
            '.change-review-card-head [aria-pressed="true"]',
            '.chat-overview-card [aria-pressed="true"]',
            '.toggle-pill.active'):
        assert selector in fix11, selector
    # border-control inset line on button/card grounds, both themes.
    for fg, grounds in (
            ("#7D6E52", ("#F3EDE0", "#F8F3E8", "#FCF9F1",
                         "#E9DFCB", "#EFE7D6")),
            ("#978A72", ("#1C1A17", "#23201B", "#2A2620",
                         "#353027", "#302B23"))):
        for ground in grounds:
            assert _ratio(_hex(fg), _hex(ground)) >= 3.0, (fg, ground)


def test_settings_search_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("assignment viva hall ticket practical exam",
                 "carpenter painter maid cook shifting packers movers",
                 "jewellery jewelry gift flowers cake birthday party",
                 "lawyer legal notice contract agreement property registry"):
        assert term in page, term


def test_lazy_css_deferred_guards_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".lib-section,.kn-section{\n  background",
                     ".lib-section .lib-section,.kn-section .kn-section,",
                     ".hub-header{flex-wrap:wrap",
                     ".hub-grid>.settings-hint{",
                     ".tool-tab-body .hub-form label.popover-check{",
                     ".lib-kind,.sp-quick-label,.auth-kicker{",
                     ".sp-row-group{font-size:var(--text-meta);font-weight:650;}",
                     ".calendar-daynum{min-width:36px",
                     ".slide-thumb-move button{min-width:36px; min-height:36px; cursor:pointer;}",
                     ".lib-card,.sg-card{content-visibility:auto"):
        assert selector not in style, selector
    for selector in (".lib-section,.kn-section{",
                     ".hub-header{flex-wrap:wrap",
                     ".lib-kind{font-size:", ".sp-quick-label{font-size:",
                     ".sp-row-group{font-size:", ".calendar-daynum{text-align:center}",
                     ".slide-thumb-move button{min-width:36px",
                     ".lib-card{content-visibility:auto"):
        assert selector in surfaces, selector
    for selector in (".auth-kicker{\n  font-size:",
                     ".sg-card{content-visibility:auto",
                     ".home-view", ".composer{"):
        assert selector in style, selector


def _eager_files():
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
    return list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_boot_request_count_not_regressed():
    assert len(_eager_files()) <= 37  # RAU judge pin, unchanged
    index = _read("index.html")
    assert index.count("<link") <= 14
    assert index.count("<script") <= 6
    assert 'id="surfaceStyles" rel="stylesheet" ' \
           'href="css/surfaces.css?v=1" media="print"' in index


def test_first_load_reclaimed_and_pins_truthful():
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in _eager_files())
    assert total <= 419_958, total  # RAY judge re-pin (seam merge sat above the lane bound), budget unchanged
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
        for match in re.finditer(r"== (41\d_\d+|42\d_\d+)", text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
    assert stale == [], stale
