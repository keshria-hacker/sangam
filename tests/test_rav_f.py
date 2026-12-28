"""Round AV lane F — speed/accessibility/settings search.

Reproduced on the RAU seam tree (Chromium coarse fixtures at
360/768/1280 with real ancestors + python contrast + settings
search word probe):
- Coarse 44px floors missed at every width: settings sp-check
  rows 40 and privacy-overview checkbox labels 40 (the eager
  coarse floor loses to the later surfaces base, same
  specificity), chat-instructions saved-memory label 22,
  poster-group summary 32 (its 2rem base beats the generic
  summary floor), skills-search input 36.8 in its padded wrap.
- Disabled words: icon-btn (secondary) and the sidebar search
  filter (tertiary) at opacity .85 fall to 4.15:1 light /
  4.34:1 dark on an elevated-2 ground; .9 keeps AA both
  themes on their real grounds. Primary/secondary-button, toast,
  branch, clarify and send disabled words already keep AA.
- Colour-vision first paint: the model status dot
  (online/local/offline) was colour only beside the model
  name. Shape now differs too in the eager sheet (filled
  circle / square / hollow ring), and every palette dot
  keeps the 3:1 non-text floor on its real grounds.
- Settings search dead ends: calculators (age/bmi/sip/emi/
  cgpa), birth/marriage certificate + rent agreement, job
  search/scholarship/admission + mock test/typing/spoken
  english, birthday/good-morning wishes + photo editing/
  ppt/poster/invitation makers — honest guides, no fake
  switches, no promise of filing, paying or live data.
- Speed: slash/trigger menus, approval strip, profile
  popup, notebook source picker and the chat-compare /
  chat-panel / chat-budget / artifact-share / project-source
  / citation-passage dialogs sit in eager style.css although
  they only render after sign-in + interaction, which flips
  surfaces.css first; none can match welcome/login/chat/home
  first paint. The [hidden]/.hidden guards stay eager.
- Cold start: eager import graph and index link/script
  count pinned so boot requests cannot regress silently.

Rejected with reasons: chat-item-menu and chat-group-export
already 44 coarse; copy-LaTeX 44 via copy-code-btn; sheet
checks 44 inside the tool body; segmented class dead;
summary variants (lib/revision/md-image/tool/tweaks) 44 via
the generic floor; auth-link, tab-picker, memory-del,
ctx-menu, sp-reset, error-detail, load-older, citation and
toggle-pill floored by their real classes/ancestors;
disabled primary/danger/auth/send/branch/toast/clarify/
followup words AA on real grounds in both themes, every
accent and colour-vision palette; setup wizard may paint
for a first-run user before the flip and stays eager;
artifact/figure/chart/citation reply content stays eager.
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


def test_coarse_floors_settings_dialog_poster_skills():
    surfaces = _read("css/surfaces.css")
    tail = surfaces[surfaces.rindex("RAV-F"):]
    assert "@media (pointer:coarse)" in tail
    for sel in (".sp-check",
                ".privacy-overview-grid label",
                ".chat-instructions-dialog [data-chat-memory] label",
                ".poster-group summary",
                ".skills-search-wrap input"):
        assert sel in tail, sel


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


def test_disabled_icon_words_keep_aa_both_themes():
    style = _read("css/style.css")
    for sel in (r"\.icon-btn:disabled\{opacity:([0-9.]+)",
                r"\.sidebar-search-filter:disabled\{opacity:([0-9.]+)"):
        opacity = float(re.search(sel, style).group(1))
        assert opacity >= 0.9, (sel, opacity)
        # secondary (light = tertiary) / tertiary words on
        # their real grounds, both themes.
        for fg, grounds in (
                ("#5C5344", ("#F3EDE0", "#F8F3E8", "#FCF9F1",
                             "#E9DFCB", "#EFE7D6")),
                ("#B0A58F", ("#1C1A17", "#23201B", "#2A2620",
                             "#353027", "#302B23"))):
            for ground in grounds:
                eff = _blend(_hex(fg), _hex(ground), opacity)
                assert _ratio(eff, _hex(ground)) >= 4.5, (fg, ground)


def test_colour_vision_status_dot_shapes_eager_and_aa():
    style = _read("css/style.css")
    assert "[data-colour-vision] .status-dot.local" in style
    assert "[data-colour-vision] .status-dot.offline" in style
    # success / warning / tertiary dots on composer + dropdown
    # grounds: base themes plus every colour-vision palette.
    palettes = [
        ("#176324", "#7F4F12", "#5C5344", "#FCF9F1"),
        ("#54C07E", "#E2A13E", "#B0A58F", "#2A2620"),
        ("#0B3D91", "#5C6200", "#5C5344", "#FCF9F1"),
        ("#4DA3FF", "#FFD166", "#B0A58F", "#2A2620"),
        ("#004D5E", "#5C6200", "#5C5344", "#FCF9F1"),
        ("#5FD4C4", "#FFE066", "#B0A58F", "#2A2620"),
        ("#176324", "#78563C", "#5C5344", "#FCF9F1"),
        ("#35BE5C", "#FFB26B", "#B0A58F", "#2A2620"),
    ]
    for success, warning, tertiary, ground in palettes:
        for colour in (success, warning, tertiary):
            assert _ratio(_hex(colour), _hex(ground)) >= 3.0, \
                (colour, ground)


def test_settings_search_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("age bmi sip emi cgpa calculator",
                 "birth certificate marriage certificate rent agreement",
                 "job search scholarship admission mock test typing spoken english",
                 "birthday wishes good morning photo editing ppt poster invitation"):
        assert term in page, term


def test_dialog_menu_css_deferred_guards_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".slash-menu { position: absolute",
                     ".trigger-menu{position:absolute",
                     ".approval-strip{display:flex",
                     ".nb-source-picker{max-height:",
                     ".chat-compare-dialog{",
                     ".chat-panel-dialog{max-width:",
                     ".chat-budget-dialog ul{",
                     ".artifact-share-dialog input{",
                     ".project-source-settings-dialog form{",
                     ".citation-passage-dialog .passage-view mark{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    # RAV seam supersession: profile-popup base+coarse floor
    # re-added eager (browser-caught 24px target).
    assert ".profile-popup-item{min-height:36px;}" in style
    assert "@media (pointer:coarse){.profile-popup-item{min-height:44px;}}" in style
    for selector in (".slash-menu.hidden { display: none; }",
                     ".approval-strip[hidden]{display:none;}",
                     ".artifact-share-dialog [hidden]{display:none;}",
                     ".chat-compare-bar[hidden]",
                     ".home-view", ".composer{",
                     ".token-counter.warning{"):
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
    assert total <= 419_074, total  # RAW-F re-pin, budget unchanged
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
