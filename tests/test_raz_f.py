"""Round AZ lane F — speed/accessibility/settings search.

Reproduced on the RAY seam tree (Chromium coarse-media-forced
fixtures with real ancestors at 390/768/1024/1280 + python
contrast + settings search word probe), fresh beyond AY:
- Coarse 44px: the tweaks panel (diagram viewer / artifact
  preview, chat surface — no tool-tab-body floor) select
  measured 38 tall at every coarse width; its checkbox row
  is a 16px box in a text-height label row.
- AA / non-text contrast: the custom unchecked checkbox
  (composer More, query-mode toggle, popover-check) boundary
  was --border-strong at 1.57-2.10:1 on paper/ink grounds,
  under the 3:1 form-control floor FIX11 set for fields
  (checkbox/radio/range were excluded there). The
  border-control line measures >=3:1 on every ground.
- Colour-vision: pressed Speak (message actions) changed
  only to danger red and the selected poster layer row
  changed only its border to accent — no weight, line or
  shape named either state. The FIX11 inset border-control
  line names both (>=3:1 both themes, RAY-F pairs).
- Settings search dead ends: backlog/semester/sgpa,
  counselling/cutoff/merit list, bijli/pani, cyber crime/
  consumer forum, mehndi/makeup artist/banquet/caterer,
  recipe/paneer/biryani, widow pension/ladli behna/yojana,
  trademark/udyam/msme/fssai — honest guides, no fake
  switches, no promise of filing, booking or paying.
- Speed: field-stack, setting-row, advanced-section,
  search-overlay, project-plan, sg-skeleton/sg-empty and
  the flex/w-full/font-mono utilities sat in eager
  style.css although they only render in tool/settings
  surfaces after sign-in + interaction, which flips
  surfaces.css first. Guards stay eager: .sg-panel (home
  landing), .sg-card, .home-view, .composer, .auth-kicker.

Rejected with reasons: calendar prev/next (44x44 in the
tool body), studio colour picker (135 wide, 44 tall),
create-doc outline item (stretch row, full width),
skill-card selected (dead CSS, no markup), artwork/preset
accent ring and slide-thumb/sheet-tab accent line (a line
already names the state, accent >=4.4:1 on their grounds),
image-overlay tool (btn-secondary pressed inset already),
habit Done (words + tick change), auth link buttons
(44 in their real rows), welcome language select (hidden
native select, picker button 44), chart select/filter
(provider-key-input coarse 44), outline/sp-cat/chat-item
rows (full width), builder-step (a span, weight 600),
status On words (text names the state), md-link/citation
host and calendar weekday/email snippet opacity (primary,
>=5.5:1), disabled primary/danger words (.85 stays
>=4.65:1), sending send icon (non-text, 3.75:1 >= 3:1),
colour-vision palette + accent variants (AA on the
standard grounds), placeholder tertiary (AA), code/chart/
figure/diagram CSS (restored-history paint), setup and
home sg-panel/sg-skel CSS (first paint after sign-in).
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


def test_coarse_tweaks_panel_floor():
    surfaces = _read("css/surfaces.css")
    tail = surfaces[surfaces.rindex("RAZ-F"):]
    assert "@media (pointer:coarse)" in tail
    assert ".tweaks-row select{min-height:44px}" in tail
    assert ".tweaks-row{min-height:44px}" in tail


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


def test_checkbox_boundary_and_pressed_inset_line():
    style = _read("css/style.css")
    # Custom unchecked checkbox boundary uses border-control.
    block = style[style.index(".composer-more input[type=\"checkbox\"],"
                              ".query-mode-toggle input,"):]
    block = block[:block.index("}")]
    assert "border:1.5px solid var(--border-control" in block
    # Old border-strong boundary was under 3:1; new line is not.
    for fg, grounds in (
            ("#C4B28F", ("#F3EDE0", "#FCF9F1", "#E9DFCB")),
            ("#554E3E", ("#1C1A17", "#2A2620", "#353027"))):
        assert min(_ratio(_hex(fg), _hex(g)) for g in grounds) < 3.0
    for fg, grounds in (
            ("#7D6E52", ("#F3EDE0", "#F8F3E8", "#FCF9F1",
                         "#E9DFCB", "#EFE7D6")),
            ("#978A72", ("#1C1A17", "#23201B", "#2A2620",
                         "#353027", "#302B23"))):
        for ground in grounds:
            assert _ratio(_hex(fg), _hex(ground)) >= 3.0, (fg, ground)
    # Pressed Speak + selected poster layer row get the inset
    # line in the lazy sheet (interaction flips it first).
    surfaces = _read("css/surfaces.css")
    tail = surfaces[surfaces.rindex("RAZ-F"):]
    for selector in ('.speak-msg-btn[aria-pressed="true"]',
                     ".poster-layer-row.is-selected"):
        assert selector in tail, selector
    assert "box-shadow:inset 0 0 0 1px var(--border-control" in tail


def test_settings_search_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("backlog semester sgpa counselling cutoff merit list",
                 "bijli pani cyber crime consumer forum court case",
                 "mehndi makeup artist banquet caterer recipe paneer biryani",
                 "widow pension ladli behna yojana trademark udyam msme fssai"):
        assert term in page, term


def test_lazy_css_deferred_guards_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".flex-row-gap-wrap{", ".w-full{width:100%",
                     ".font-mono{font-family:",
                     ".field-stack label{display:block",
                     ".setting-row{display:flex",
                     ".advanced-section{border:1px",
                     ".search-overlay-row{display:flex",
                     ".search-overlay-card{",
                     ".project-plan-actions{display:flex",
                     ".sg-skeleton{display:flex",
                     "\n.sg-skeleton-line{",
                     ".sg-empty{"):
        assert selector not in style, selector
    for selector in (".flex-row-gap-wrap{", ".w-full{width:100%",
                     ".font-mono{font-family:",
                     ".field-stack label{display:block",
                     ".setting-row{display:flex",
                     ".advanced-section{border:1px",
                     ".advanced-section{border-radius:var(--panel-radius)",
                     ".search-overlay-row{display:flex",
                     ".search-overlay-card{",
                     ".project-plan-actions{display:flex",
                     ".sg-skeleton{display:flex",
                     "\n.sg-skeleton-line{",
                     ".sg-empty{"):
        assert selector in surfaces, selector
    for selector in (".sg-panel{", "@keyframes sg-skeleton-pulse",
                     ".sg-card{content-visibility:auto",
                     ".home-view", ".composer{", ".auth-kicker"):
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
    assert total == 420_933, total  # Centered chat, 455,000 B budget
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
