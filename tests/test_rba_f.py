"""Round BA lane F — speed/accessibility/settings search.

Reproduced on the AZ seam tree (Chromium coarse-media-forced
fixtures with real ancestors at 320/390/768/1024 + settings
search word probe), fresh beyond AZ:
- Coarse 44px: the chat-panel model tab (multi-model
  answers) measured 34.7px wide with a short model name at
  every coarse width — its height was floored, its width
  never was (sheet-tab S1 / provider All pattern).
- Colour-vision / forced colours: aria-current places
  (settings sub-nav chip, slide thumb/block, workflow node,
  knowledge node, create version row, section More tab)
  name the current place only by filled-accent/tint colour;
  forced-colors strips that and the inset shadow, and the
  eager forced block outlines aria-selected/pressed/checked
  but never aria-current. A Highlight outline names it.
- Settings search dead ends: placement/aptitude/hackathon/
  seminar/diploma/mentor/principal/teacher/university,
  vaccine/pregnancy/fever/diabetes/thyroid/anxiety/
  depression, farmer/fertilizer/pesticide/irrigation/
  tractor/drought/soil/fasal/mausam/barish, rti/embassy/
  immigration/election/voting — honest guides, no fake
  switches, no filing/booking/paying/live data, health
  words land on doctor/emergency first.
- Speed: the composer format bar (hidden until the Format
  toggle is clicked/keyed, which flips surfaces.css first)
  and the artifact navigation-blocked notice (only inside
  an opened artifact) sat in eager style.css although
  neither can match welcome/login/chat/home first paint.
  Guards stay eager: .composer, .pill-control, the
  reduced-motion list.

Rejected with reasons: sheet-import label (btn-secondary
btn-sm in the tool body, 44), sidebar-empty hint link
(real words, 44 tall), settings search result (title +
description rows taller than 44), share-review/archived
label rows (RAT-F floor), sp-subnav chip "You" 51.5 wide,
library tab (icon + words), calendar chip/more/daynum,
follow-up "Yes" 44.3, compare remove-model cross
(btn-sm min-width 44), wf edge delete (icon-btn floor),
toggle-pill/change-review/chat-overview/palette/model/
popover/slash/create-new selected (FIX11 inset line),
tab-active (aria-selected outline in forced colours),
poster layer pick (aria-pressed), lang-picker current
(aria-selected), status dots (shape in colour-vision),
syntax tokens (>=5.2:1 both code grounds), primary
opacity text (>=5.2:1), native range/colour/radio
(accent-color), chat-attachment-view and sg-empty/
sg-prose CSS (restored-tab / home first paint), home/
sidebar/auth CSS (first paint).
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


def test_coarse_chat_panel_tab_width_floor():
    surfaces = _read("css/surfaces.css")
    tail = surfaces[surfaces.rindex("RBA-F"):]
    assert "@media (pointer:coarse)" in tail
    assert '.chat-panel-tabs [role="tab"]{min-width:44px}' in tail


def test_forced_colours_aria_current_outline():
    surfaces = _read("css/surfaces.css")
    tail = surfaces[surfaces.rindex("RBA-F"):]
    assert "@media (forced-colors:active)" in tail
    assert '[aria-current]:not([aria-current="false"])' in tail
    assert "outline:2px solid Highlight" in tail
    # The eager block already outlines selected/pressed;
    # current was the missing state.
    style = _read("css/style.css")
    assert '[aria-selected="true"]' in style


def test_settings_search_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in (
            "placement aptitude hackathon seminar diploma mentor "
            "principal teacher university",
            "vaccine pregnancy fever diabetes thyroid anxiety depression",
            "farmer fertilizer pesticide irrigation tractor drought "
            "soil fasal mausam barish",
            "rti embassy immigration election voting"):
        assert term in page, term


def test_lazy_css_deferred_guards_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".format-bar{display:flex",
                     ".format-bar[hidden]{display:none",
                     ".format-bar-btn{display:inline-flex",
                     ".format-bar-btn:hover{",
                     ".format-bar-btn:focus-visible{",
                     ".format-bar{padding-inline:var(--space-4);}",
                     ".format-bar{padding-block:var(--space-1);}",
                     ".artifact-nav-blocked{border:1px dashed"):
        assert selector not in style, selector
    for selector in (".format-bar{display:flex",
                     ".format-bar[hidden]{display:none",
                     ".format-bar-btn{display:inline-flex",
                     ".format-bar-btn:hover{",
                     ".format-bar-btn:focus-visible{",
                     ".format-bar{padding-inline:var(--space-4);}",
                     ".format-bar{padding-block:var(--space-1);}",
                     ".artifact-nav-blocked{border:1px dashed"):
        assert selector in surfaces, selector
    # Coarse/fine format-button sizes re-asserted in the
    # lazy sheet after the moved base.
    tail = surfaces[surfaces.rindex("RBA-F"):]
    assert ".format-bar-btn{min-width:44px;min-height:44px;}" in tail
    assert ".format-bar-btn{min-width:32px;min-height:32px" in tail
    for selector in (".composer{", ".pill-control{",
                     ".home-view", ".auth-kicker"):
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
    assert total == 421_494, total  # RBA judge re-pin (budget 455,000, headroom 33,506 B)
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
