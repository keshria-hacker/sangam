"""Round AL lane F — speed/accessibility/phone.

Reproduced on the RAK seam tree (Chromium coarse pointer, both
sheets, 390/768/1024px; python contrast; settings terms grep):
- Sub-44 coarse targets the earlier floors missed: the whole
  .provider-key-input field family 38.8px (select 38) used in
  dozens of places, knowledge related/search rows 34.6/36.1,
  memory forget button 19x24, hub goal title 20, failed-reply
  button 26.6, markdown image-load 37.3, terminal search 34.8,
  runs prune-days / theme-token fields 38.8, visible file
  inputs 39, Import labels (label.btn-secondary) 31-36,
  popover Back 38, diagram/code-agent summaries 32, tune-row
  select ~20-32, model-tool checkbox rows 24, tool-tab fields
  40 (their label rows 32), bare range sliders 32.
- Disabled text under AA through opacity stacking, which the
  token-only checks missed: the deferred generic
  button/input/select/textarea:disabled opacity .55 also dims
  the send button (its disabled-token colour measured 2.09:1
  light / 2.39:1 dark effective) and bare fields (3.4:1
  light); .btn-primary/.btn-danger/auth-submit/followup-chip/
  clarify/toast/tool-picker/slide-move/msg-edit-save dimming
  likewise lands at 2.5-4.4:1, icon-only disabled at ~2:1
  (under even the 3:1 non-text floor).
- Settings search dead ends beside existing controls:
  "restore defaults", "sync devices"/"trusted device",
  "remote control", "voice input", "captions size",
  "dark mode schedule"/"automatic dark"/"sunset",
  "zoom level", "update app", "terms"/"privacy policy"/
  "licence"/"open source", "idle timeout"/"session timeout"/
  "auto logout"/"stay signed in", "calendar sync"/
  "email sync", "backup folder"/"file location",
  "gesture"/"mouse speed" (honest guide, no fake switch).
- Speed: composer-popover CSS (~4.8 KB raw; the popovers are
  hidden empty divs until a pointer/key interaction flips
  surfaces.css first) and diagram/code-agent canvas + preset
  preview CSS (~3 KB; tool surfaces only) still sit in eager
  style.css. The phone bottom-sheet popover override travels
  after the moved base; higher-specificity composer-more/RTL
  overrides keep winning from the eager sheet. Home/doctor,
  settings-label, modal-body and colour-vision first paint
  stay eager.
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


def test_coarse_44px_refloor_measured_controls():
    style = _read("css/style.css")
    block = style[style.rindex("RAL-F"):]
    assert "@media (pointer:coarse)" in block
    for selector in (".provider-key-input",
                     ".hub-goal-title",
                     ".chat-failed-turn",
                     ".md-image-load",
                     ".runs-prune-days",
                     ".theme-token-input",
                     'input[type="file"]',
                     'input[type="range"]',
                     "label.btn-secondary",
                     ".popover-back",
                     ".tool-tab-body input",
                     ".tool-tab-body select",
                     ".tool-tab-body label:has(> input[type=\"checkbox\"])"):
        assert selector in block, selector
    assert "min-height:44px" in block
    surfaces = _read("css/surfaces.css")
    sblock = surfaces[surfaces.rindex("RAL-F"):]
    assert "@media (pointer:coarse)" in sblock
    for selector in (".kn-related-btn",
                     ".kn-search-item",
                     ".memory-row .memory-del",
                     ".term-search",
                     ".diag-group summary",
                     ".ca-run-options summary",
                     ".tune-row select",
                     ".model-tool-selection label"):
        assert selector in sblock, selector
    assert "min-height:44px" in sblock
    assert "min-width:44px" in sblock


def test_popover_and_canvas_css_deferred():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".composer-popover{",
                     ".workspace-tune-panel{",
                     ".popover-option{",
                     ".popover-check{",
                     ".tune-row{",
                     ".model-tool-selection{",
                     ".diag-canvas{",
                     ".diag-stage{",
                     ".ca-explorer-grid{",
                     ".sg-preset-preview{",
                     ".writing-count-row{"):
        assert not re.search(r"^" + re.escape(selector), style,
                             re.M), selector
        assert selector in surfaces, selector
    # The phone bottom-sheet override travelled after the moved
    # base, in the sheet that loads last.
    base = surfaces.index(".composer-popover{")
    assert surfaces.index(
        ".composer-popover{position:fixed;", base) > base
    assert surfaces.index(
        ".workspace-tune-panel{left:12px;", base) > base
    # Can paint before/without interaction: stay eager.
    # RAO-F: .doctor-view left this list — its only caller is
    # the Settings Connection-check section, an interaction
    # that flips surfaces.css first (home.js renderDoctor).
    for selector in (".home-view", ".loading{"):
        assert selector in style, selector
    for selector in (".settings-label{", ".modal-body{", ".badge.cat-design{"):
        assert selector in surfaces, selector
    index = _read("index.html")
    assert "sangam:colour-vision" in index
    # Popovers still start hidden in the markup.
    assert 'class="composer-popover hidden" id="modePopover"' in index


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
    assert total < 424_615, total  # RAK seam pin; lane reclaims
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


def test_settings_search_plain_words_no_dead_ends():
    page = _read("js/features/settings/settings_page.js")
    for term in ("restore defaults",
                 "sync devices trusted device",
                 "remote control",
                 "voice input",
                 "captions size subtitle size",
                 "dark mode schedule automatic dark sunset",
                 "zoom level",
                 "update app",
                 "terms privacy policy licence license open source",
                 "idle timeout session timeout auto logout stay signed in",
                 "calendar sync email sync",
                 "backup folder file location",
                 "gesture swipe mouse speed"):
        assert term in page, term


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


def test_disabled_opacity_keeps_text_at_least_aa():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # (css, selector, [(text, elem_bg, page) light, dark], floor)
    cases = [
        # Generic bare button/field: primary text, transparent
        # or surface ground, worst page ground elevated-2.
        (surfaces, "textarea:disabled",
         [("#262019", "#E9DFCB", "#E9DFCB"),
          ("#EFE7D8", "#353027", "#353027")], 4.5),
        (style, ".btn-primary:disabled",
         [("#FFF9F0", "#8A4B12", "#F3EDE0"),
          ("#241A12", "#DFA66B", "#1C1A17")], 4.5),
        (style, ".btn-danger:disabled",
         [("#FFF9F8", "#A02C2C", "#F3EDE0"),
          ("#3A1515", "#F07F7F", "#1C1A17")], 4.5),
        (style, ".auth-submit:disabled",
         [("#FFF9F0", "#8A4B12", "#F3EDE0"),
          ("#241A12", "#DFA66B", "#1C1A17")], 4.5),
        (style, ".msg.user .msg-edit-save:disabled",
         [("#FFF9F0", "#8A4B12", "#EDE3CF"),
          ("#241A12", "#DFA66B", "#363026")], 4.5),
        (surfaces, ".chat-followup-chip:disabled",
         [("#5C5344", "#FCF9F1", "#F3EDE0"),
          ("#B4AA97", "#2A2620", "#1C1A17")], 4.5),
        (style, ".clarification-card .clarify-btn:disabled",
         [("#262019", "#F3EDE0", "#F3EDE0"),
          ("#EFE7D8", "#1C1A17", "#1C1A17")], 4.5),
        (style, ".toast-action:disabled",
         [("#262019", "#F8F3E8", "#F3EDE0"),
          ("#EFE7D8", "#23201B", "#1C1A17")], 4.5),
        (style, ".tool-picker-menu button[disabled]",
         [("#5C5344", "#FCF9F1", "#F3EDE0"),
          ("#B4AA97", "#2A2620", "#1C1A17")], 4.5),
        (surfaces, ".slide-thumb-move button:disabled",
         [("#5C5344", "#F8F3E8", "#F8F3E8"),
          ("#B4AA97", "#23201B", "#23201B")], 4.5),
        # Icon-only disabled: non-text floor.
        (style, ".icon-btn:disabled",
         [("#5C5344", "#F3EDE0", "#F3EDE0"),
          ("#B4AA97", "#1C1A17", "#1C1A17")], 3.0),
        (style, ".sidebar-search-filter:disabled",
         [("#5C5344", "#F3EDE0", "#F3EDE0"),
          ("#B4AA97", "#1C1A17", "#1C1A17")], 3.0),
    ]
    for css, selector, grounds, floor in cases:
        opacity = _opacity(css if selector in css else surfaces, selector)
        for text, elem_bg, page in grounds:
            assert _effective(_hex(text), _hex(elem_bg),
                              _hex(page), opacity) >= floor, \
                (selector, opacity, text, elem_bg)
    # The send button already carries the AA disabled-token
    # colour on elevated-2; no opacity may stack on it.
    assert _opacity(style, ".send-btn:disabled") == 1
    for colour, grounds in (
            ("#6A6051", ["#F3EDE0", "#F8F3E8", "#FCF9F1",
                         "#E9DFCB", "#EFE7D6", "#EDE3CF"]),
            ("#A29884", ["#1C1A17", "#23201B", "#2A2620",
                         "#353027", "#302B23", "#363026"])):
        assert colour in style, colour
        for bg in grounds:
            assert _ratio(_hex(colour), _hex(bg)) >= 4.5, \
                (colour, bg)
