"""Round AP lane F — speed/a11y.

Reproduced on the RAO seam tree (CSS cascade audit + python
contrast + settings words absent from schema/sections/guides):
- Coarse floors: the approval-strip option label and the
  agent plan "Skip this step" label are bare checkbox rows
  (~23px) outside .tool-tab-body, so the tool-body coarse
  label floor never reaches them. The sheet fill handle is a
  9x9 drag target with no coarse hit-area expansion (the
  workflow port-out already expands to 44px).
- AA through opacity: workflow nodes marked skipped /
  pending / reuse sit at opacity .6/.7/.75; their tertiary
  status words fall to 2.73-4.38:1 and the skipped title to
  4.11:1 light. State must read from border style + words,
  not dimming.
- AA + colour-vision: knowledge search group headings are
  11px bold text in raw TYPE_COLORS hex (1.94-4.41:1 across
  themes), and the graph/chip type colours ignore the
  colour-vision mode entirely (code green vs chat amber vs
  file teal under deuteranopia). Headings take the AA
  secondary text colour with a colour dot; type colours
  follow the mode palette like status colours do.
- Settings search dead ends beside honest guides / real
  homes: "screensaver", "gaming mode", "frame rate",
  "second screen", "calculator", "default app", "open
  with", "startup apps", "task manager", "drivers",
  "firmware", "bios", "microphone test", "speaker test",
  "stylus", "smartwatch", "step counter", "sleep
  tracking", "screen time", "app timer", "child lock",
  "offline mode", "flight mode", "private folder",
  "vault", "speed test", "proxy server", "port
  forwarding", "static ip", "work mode", "exam mode",
  "backup codes", "security key", "trusted devices",
  "free up space", "disk usage", "trash can".
- Speed: tab-picker menu, disclosure rows and Library
  tab/form/details CSS still sits in eager style.css
  although none can match welcome/login/chat/home; they
  open only after sign-in + interaction, which flips
  surfaces.css first. Home/chat/composer stay eager.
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


def test_coarse_checkbox_rows_and_fill_handle_44px():
    surfaces = _read("css/surfaces.css")
    block = surfaces[surfaces.rindex("RAP-F"):]
    assert "@media (pointer:coarse)" in block
    for selector in (".approval-option", ".ca-plan-skip"):
        assert selector in block, selector
    assert "min-height:44px" in block
    # 9px handle + 18px expansion each side = 45px hit area.
    assert ".sheet-fill-handle::after" in block
    assert "inset:-18px" in block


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


def test_workflow_node_words_keep_aa():
    surfaces = _read("css/surfaces.css")
    # Node ground --bg-secondary (=--bg-surface) over canvas
    # --bg-elevated; title primary, status span tertiary.
    cases = [("#262019", "#F8F3E8", "#FCF9F1"),
             ("#5C5344", "#F8F3E8", "#FCF9F1"),
             ("#EFE7D8", "#23201B", "#2A2620"),
             ("#B0A58F", "#23201B", "#2A2620")]
    for state in ("skipped", "pending", "reuse"):
        match = re.search(
            r"\.wf-node-" + state + r"\s*\{([^}]*)\}", surfaces)
        assert match, state
        opacity_match = re.search(r"opacity:\s*([0-9.]+)",
                                  match.group(1))
        opacity = (float(opacity_match.group(1))
                   if opacity_match else 1.0)
        for text, card, page in cases:
            blend = lambda fg, bg, opacity=opacity: tuple(  # noqa: E731
                opacity * a + (1 - opacity) * b
                for a, b in zip(fg, bg, strict=True))
            assert _ratio(blend(_hex(text), _hex(page)),
                          blend(_hex(card), _hex(page))) >= 4.5, \
                (state, text, opacity)
    # State still reads without colour: border style differs.
    assert re.search(r"\.wf-node-skipped\s*\{[^}]*dashed",
                     surfaces)
    assert re.search(r"\.wf-node-pending\s*\{[^}]*dotted",
                     surfaces)


def test_knowledge_type_words_aa_and_colour_vision():
    knowledge = _read("js/features/knowledge/knowledge.js")
    surfaces = _read("css/surfaces.css")
    # Heading words are AA secondary text; the type colour is
    # only the dot, never the 11px heading itself.
    assert 'style="color:${TYPE_COLORS' not in knowledge
    assert "--chip-color:${typeColor(type)}" in knowledge
    heading = re.search(r"\.kn-search-type\{([^}]*)\}", surfaces)
    assert heading and "color:var(--text-secondary)" \
        in heading.group(1)
    for text, ground in (("#5C5344", "#FCF9F1"),
                         ("#B4AA97", "#2A2620")):
        assert _ratio(_hex(text), _hex(ground)) >= 4.5
    # Every type-colour site follows the colour-vision mode;
    # the raw map is only the mode-off fallback inside
    # typeColor.
    assert "TYPE_COLOR_VISION" in knowledge
    for mode in ("deuteranopia", "protanopia", "tritanopia"):
        assert mode in knowledge, mode
    # Only the definition and the mode-off fallback read the
    # raw map; every render site goes through typeColor.
    assert knowledge.count("TYPE_COLORS") == 2
    assert knowledge.count("typeColor(") >= 10


def test_settings_search_beginner_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("screensaver screen saver",
                 "gaming mode game mode frame rate fps",
                 "second screen extended display dual monitor",
                 "calculator calculate unit converter",
                 "default app open with file association",
                 "startup apps background apps task manager",
                 "drivers driver update firmware bios uefi",
                 "microphone test camera test speaker test",
                 "stylus pen drawing tablet",
                 "smartwatch smart watch wearables fitness tracker",
                 "health data step counter heart rate sleep tracking",
                 "screen time app timer child lock kids mode",
                 "offline mode flight mode",
                 "private folder hidden folder folder lock vault",
                 "speed test network speed internet speed ping",
                 "proxy server port forwarding static ip dns server",
                 "work mode study mode exam mode",
                 "backup codes security key trusted devices",
                 "free up space disk usage trash can recycle bin"):
        assert term in page, term


def test_interaction_css_deferred_chat_home_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".sg-disclosure{", ".sg-disclosure > summary{",
                     ".tab-picker-menu{", ".tab-picker-search{display:flex",
                     ".tab-picker-list{overflow-y:auto",
                     ".tab-picker-group:first-child{",
                     ".library-tab{min-height:40px",
                     ".lib-subhead{", ".lib-form{display:flex",
                     ".lib-form label{display:flex; flex-direction:column", ".lib-details{",
                     ".lib-details summary{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    # Welcome/login/chat/home/composer stay eager.
    for selector in (".home-view", ".home-card{", ".composer{",
                     ".msg-action-btn{", ".auth-submit"):
        assert selector in style, selector
    # Moved bases must not clobber the coarse 44px floors that
    # used to win from style.css (equal specificity, this
    # sheet last): re-asserted after the bases.
    tail = surfaces[surfaces.index("RAP-F: moved from eager"):]
    assert "@media (pointer:coarse)" in tail
    for selector in (".library-tab", ".tab-picker-search input",
                     ".tab-picker-menu .tab-picker-list button",
                     ".sg-disclosure > summary",
                     ".lib-form input"):
        assert selector in tail, selector
    assert tail.count("min-height:44px") >= 2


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
    assert total < 422_667, total  # RAO seam pin; lane reclaims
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
