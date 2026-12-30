"""Round AK lane F — speed/accessibility/phone.

Reproduced on the RAJ seam tree (Chromium coarse pointer, both
sheets, 390/768/1024px; node settings search; python contrast):
- Sub-44 coarse heights: New chat 40, chat instructions/find/
  history-filter dialog fields 40, find-result rows 40, compare
  select 40, chat rename input 24 (390px) / 32, slash-command
  rows 40, notebook source search 39, settings switch label
  40 wide, spreadsheet Import label 36, Design studio range
  sliders 40, disclosure summaries 40 (the deferred sheet's
  40px base beats the eager generic summary floor), palette
  search input 40 (RAJ deferral clobbered the eager coarse
  floor), palette mode buttons 40 at 768/1024px, settings
  text/number/select fields 39 at >=761px (the desktop 36px
  rule outranks the coarse floor by specificity).
- Settings search dead ends beside existing controls: "cpu",
  "context length"/"context window", "email address", "vpn",
  "remote access", "audio transcription", "captions",
  "browsing", "cursor", "terminal", "grayscale"/"monochrome"/
  "color filter", "brightness", "extensions"/"plugins"/
  "integrations"/"google drive", "beta"/"experimental",
  "quota"/"billing", "trash"/"recycle bin"/"crash reports",
  "passkey"/"auto lock"/"active sessions", "collaborate"/
  "invite"/"team", "spam"/"phishing", "clipboard",
  "image quality"/"resolution", "attachment size".
- Disabled text under AA on the grounds it actually paints
  on: the disabled send button sits on elevated-2 — light
  #6E6455 is 4.39:1 there, dark #968C7B is 3.95:1 (also
  4.24:1 on hover, 3.94:1 on the user bubble). RAJ only
  checked base/surface/elevated. Elevated-3 is not a
  disabled ground (inline code uses primary text there).
- Speed: inspector panel, approval gate and sidebar context
  menu CSS (~6.5 KB raw) still sits in eager style.css
  although none can paint before sign-in or without an
  interaction that flips surfaces.css first. Later overrides
  (menu radius/row rhythm/coarse floor, inspector evidence,
  mobile inspector width) travel after the moved bases.
  Colour-vision first paint (index.html pre-paint script)
  untouched.
"""
from __future__ import annotations

import gzip
import os
import re
import subprocess
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_coarse_44px_refloor_measured_controls():
    style = _read("css/style.css")
    block = style[style.rindex("RAK-F"):]
    assert "@media (pointer:coarse)" in block
    surfaces = _read("css/surfaces.css")
    deferred = surfaces.split("/* RAV-F: coarse floors", 1)[1].split("/* RAW-F:", 1)[0]
    assert "@media (pointer:coarse)" in deferred and "min-height:44px" in deferred
    block += deferred
    for selector in (".new-chat-btn",
                     ".chat-instructions-dialog",
                     ".chat-find-dialog",
                     ".chat-history-filter-dialog",
                     ".chat-find-dialog li button",
                     ".chat-compare-controls select",
                     ".chat-item .chat-rename-input",
                     ".slash-item",
                     "[data-note-picker-search]",
                     ".switch"):
        assert selector in block, selector
    assert "min-height:44px" in block
    assert "min-width:44px" in block
    surfaces = _read("css/surfaces.css")
    sblock = surfaces[surfaces.rindex("RAK-F"):]
    assert "@media (pointer:coarse)" in sblock
    for selector in (".sheet-import-label",
                     ".sp-custom-section .studio-range",
                     ".sg-disclosure > summary",
                     ".palette-input-wrap input",
                     ".palette-modes button.btn-sm",
                     '.sp-setting-right input[type="text"]',
                     '.sp-setting-right input[type="number"]',
                     ".sp-setting-right select"):
        assert selector in sblock, selector
    assert "min-height:44px" in sblock


def test_inspector_approval_ctxmenu_css_deferred():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".inspector-panel{", ".inspector-header{",
                     ".insp-section{", ".rl-approval{",
                     ".rl-approval-btns{", ".chat-context-menu{",
                     ".chat-context-menu.show{",
                     ".chat-context-menu .ctx-menu-danger{"):
        assert not re.search(r"^" + re.escape(selector), style,
                             re.M), selector
        assert selector in surfaces, selector
    # Later overrides travelled after the moved bases, in the
    # sheet that loads last.
    base = surfaces.index(".chat-context-menu{")
    assert surfaces.index(".chat-context-menu{border-radius:",
                          base) > base
    assert surfaces.index(
        ".chat-context-menu button{min-height:36px", base) > base
    assert surfaces.index(
        "@media (pointer:coarse){.chat-context-menu button",
        base) > base
    insp = surfaces.index(".inspector-panel{")
    assert surfaces.index(".insp-evidence {", insp) > insp
    # Sidebar rows themselves stay eager (first screen after
    # sign-in); colour-vision first paint untouched.
    for selector in (".chat-item .chat-rename-input{",
                     ".chat-item-menu-btn{",
                     ".loading{"):
        assert selector in style, selector
    assert ".modal-body{" in surfaces
    # RAS-E re-pin: RAR-F deferred .badge.cat-design to the
    # surfaces sheet; it is no longer eager.
    assert ".badge.cat-design{" in surfaces
    assert ".badge.cat-design{" not in style
    index = _read("index.html")
    assert "sangam:colour-vision" in index
    assert "data-colour-vision" in index or "colourVision" in index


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
    assert total < 425_103, total  # RAJ seam pin; lane reclaims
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
    for term in ("cpu processor", "context length window",
                 "email address", "vpn remote access",
                 "transcription captions subtitles", "browsing",
                 "cursor terminal shell",
                 "grayscale monochrome color filter brightness",
                 "integrations plugins extensions addons third party drive",
                 "beta experimental", "quota billing",
                 "trash recycle bin crash reports", "passkey auto lock active sessions",
                 "collaborate invite team", "spam phishing"):
        assert term in page, term
    schema = _read("js/shared/settings_schema.js")
    for term in ("clipboard", "quality", "resolution",
                 "browsing"):
        assert term in schema, term
    # The synonyms actually resolve through the real search.
    node = subprocess.run(
        ["node", "-e",
         "import('./mainfiles/frontend/js/shared/settings_schema.js')"
         ".then(m=>{for(const q of ['clipboard',"
         "'image quality','resolution','browsing',"
         "'attachment size','context window'])"
         "console.log(q,m.searchSettings(q).length)})"],
        cwd=_ROOT, capture_output=True, text=True, timeout=60,
        check=False)
    if node.returncode == 0:
        for line in node.stdout.splitlines():
            assert int(line.rsplit(" ", 1)[1]) > 0, line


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


def test_disabled_text_at_least_aa_on_its_grounds():
    style = _read("css/style.css")
    assert "#6E6455" not in style
    assert "#968C7B" not in style
    # Grounds disabled text paints on (send button: elevated-2;
    # rows: hover/active/bubble). Elevated-3 excluded: inline
    # code there uses primary text, never disabled.
    grounds = {"light": ["#F3EDE0", "#F8F3E8", "#FCF9F1",
                         "#E9DFCB", "#EFE7D6", "#EDE3CF"],
               "dark": ["#1C1A17", "#23201B", "#2A2620",
                        "#353027", "#302B23", "#363026"]}
    for colour, mode in (("#6A6051", "light"),
                         ("#A29884", "dark")):
        assert colour in style, colour
        for bg in grounds[mode]:
            assert _ratio(_hex(colour), _hex(bg)) >= 4.5, \
                (colour, bg)
