"""Round AX lane F — speed/accessibility/settings search.

Reproduced on the RAW seam tree (Chromium coarse fixtures with
real ancestors at 390/768/1024/1280 + python contrast +
settings search word probe), fresh beyond AW:
- Coarse 44px width floor missed (heights already 44):
  composer query-mode toggle "Web" 43.1 wide at every coarse
  width, model-provider filter "All" 34.7 wide, sheet tab
  "S1" 40.6 / "+" 33.4 wide. Language-picker search field
  42.8 tall.
- Selected-row AA / colour-vision: spreadsheet selected
  cells and the active column/row head sat ink text on the
  strong accent-soft ground (1.91:1 light, 1.37:1 dark);
  on-accent words measure 8.08/10.12 and every accent
  variant pair stays AA. The code-block More menu's pressed
  row (Wrap lines) was a bg-hover tint + weight only and
  missing from the FIX11 inset-line list.
- Settings search dead ends: visa/forex/airport/holiday,
  cibil/kyc/nominee/zero-balance, ac/geyser/purifier/washing
  repair, tailor/salon/gym/tuition/tally — honest guides,
  no fake switches, no promise of booking, filing or paying.
- Speed: language-picker CSS (Settings language section
  only; the welcome picker is .auth-lang-*) sat in eager
  style.css although it cannot match welcome/login/chat/home
  first paint; surfaces.css flips on first interaction/idle
  after sign-in, before Settings can render. Guards stay
  eager: .auth-lang-option (welcome), .settings-hint,
  composer/home rules.

Rejected with reasons: auth link buttons, sidebar toggle,
continue-reply (truncated + code-incomplete), artifact-share
link field, code-agent/compare/design/email/hub/library
fields with real ancestors/tool-tab-body, overlay label
buttons (btn-sm), mode popover options (two-line rows),
calendar/library/chat-panel tabs and accent-border selected
rows (accent >=4.45:1 on every ground, both themes),
skill-card CSS (no live markup; already in the lazy sheet),
code/chart/figure/diagram CSS (restored-history paint).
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


def test_coarse_width_floors_and_lang_search():
    style = _read("css/style.css")
    tail = style[style.rindex("RAX-F"):]
    assert "@media (pointer:coarse)" in tail
    assert ".query-mode-toggle{min-width:44px}" in tail
    surfaces = _read("css/surfaces.css")
    stail = surfaces[surfaces.rindex("RAX-F"):]
    assert "@media (pointer:coarse)" in stail
    assert ".sheet-tab{min-width:44px}" in stail
    assert ".model-provider-filters button{min-width:44px}" in stail
    assert ".lang-picker-search{min-height:44px}" in stail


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


def test_sheet_selected_words_aa_and_code_more_line():
    surfaces = _read("css/surfaces.css")
    assert ".sheet-selected{background:var(--accent-soft);" \
           "color:var(--on-accent);}" in surfaces
    assert ".sheet-head-active{background:var(--accent-soft);" \
           "color:var(--on-accent);}" in surfaces
    # on-accent on accent-soft: default + every accent variant
    # + high-contrast + colour-vision leaf/blue/teal remaps.
    for fg, bg in (("#FFF9F0", "#74400F"), ("#241A12", "#EBC08D"),
                   ("#FFFFFF", "#1F4A81"), ("#101B2F", "#B4D6FF"),
                   ("#FFFFFF", "#00564E"), ("#122520", "#A2EEDC"),
                   ("#FFFFFF", "#274E30"), ("#14231A", "#B2D8BA"),
                   ("#FFFFFF", "#4C2F5C"), ("#241631", "#DCC2EE"),
                   ("#FFFFFF", "#83311F"), ("#2B1710", "#F2C2AC"),
                   ("#000000", "#B8ECFF")):
        assert _ratio(_hex(fg), _hex(bg)) >= 4.5, (fg, bg)
    style = _read("css/style.css")
    fix11 = style[style.index("FIX11-UI: selected"):]
    fix11 = fix11[:fix11.index("box-shadow:inset")]
    assert '.code-more-menu .copy-code-btn[aria-pressed="true"]' in fix11
    # border-control inset line on menu grounds, both themes.
    for fg, grounds in (
            ("#7D6E52", ("#F3EDE0", "#F8F3E8", "#FCF9F1",
                         "#E9DFCB", "#EFE7D6")),
            ("#978A72", ("#1C1A17", "#23201B", "#2A2620",
                         "#353027", "#302B23"))):
        for ground in grounds:
            assert _ratio(_hex(fg), _hex(ground)) >= 3.0, (fg, ground)


def test_settings_search_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("visa forex airport holiday honeymoon tour package",
                 "cibil kyc nominee zero balance account credit card bill",
                 "ac service geyser purifier washing machine repair",
                 "tailor salon haircut gym tuition coaching tally dance"):
        assert term in page, term


def test_lazy_css_deferred_guards_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".lang-picker{max-width:",
                     ".lang-picker-search{width:100%",
                     ".lang-picker-list{display:grid",
                     ".lang-picker-item{display:flex",
                     ".lang-picker-item.is-current{",
                     ".lang-picker-native{",
                     ".lang-picker-coverage{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    for selector in (".auth-lang-option{display:flex",
                     ".auth-lang-btn{width:100%",
                     ".settings-hint{font-size:",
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
    assert total <= 419_884, total  # RAX judge re-pin, budget unchanged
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
