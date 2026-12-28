"""Round AR lane F — speed/a11y/settings search.

Reproduced on the RAQ seam tree (CSS cascade audit at coarse
360/768/1024/1280 + python contrast + settings words absent):
- Coarse 44px floors silently lost to later same/higher
  specificity rules: .sp-subnav-chip 40 (surfaces, tablet+),
  calendar prev/next min-width 40 (RAQ re-assert), files /
  tool-tab summary 40 (surfaces beats style coarse floor),
  .tool-split-close 36 (later same-specificity beats .btn-sm
  coarse 44), split-composer .btn-secondary/select 36 at
  >=641px (0,3,0 beats coarse 0,1,0 — tablet coarse).
- Knowledge graph hit circle r=22 in a 480-tall viewBox
  rendered at min(480px,58vh): on a phone the meet scale
  (~0.73-0.85) shrinks the 44px hit disc to ~32-37px.
- Status words on their own soft tint under AA: token
  counter warning/danger, category badges, inv-auto/both,
  diff add/del and change-review ins/del put raw status on
  an 11-16% status tint (dark danger 3.87:1 worst ground,
  deuteranopia-dark success 3.88:1). Words mix 75% status
  + 25% primary (hue kept, worst 4.64:1).
- Colour-vision non-colour cues missing beyond toasts:
  model status dots (online/local/offline) and workflow
  node succeeded/failed/skipped were colour-only. Dots get
  shape cues eager (cache-miss first paint), wf nodes get
  border-style cues in the lazy sheet that owns them.
- Settings search dead ends: youtube/spotify/shopping/
  hotel/recipe/workout/meditation/call recording, cricket/
  stock/crypto/gold price/petrol, homework/timetable/
  attendance, poem/joke, gst/income tax/pan card/aadhaar/
  passport — honest guides, no fake switches or live data.
- Speed: chat instructions/find/history dialogs, file
  preview dialog, tool-picker menu and category badges sit
  in eager style.css although none can match welcome/
  login/chat/home first paint; they open only after
  sign-in + interaction, which flips surfaces.css first.
  Coarse floors for the moved bases re-asserted after them.

Rejected with reasons: density compact/roomy composer sizes
are pointer:fine only; .icon-btn.ghost 36 loses to coarse
min-width/min-height 44; chat-workspace attach/Send 36
width loses to coarse min-width 44; diff +/- prefixes and
ins/del underline/strike are already non-colour cues;
disabled send words on bg-elevated-2 stay 4.59-4.66:1;
disabled inputs primary at .9 on sunken stay AA; diagrams
preview is chat-reply content and stays eager; pair-card
is phone first paint and stays eager.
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


def test_coarse_floors_survive_later_rules():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # Eager surfaces: re-floor last in style.css.
    tail = style[style.rindex("RAR-F"):]
    assert "@media (pointer:coarse)" in tail
    assert ".tool-split-close{min-height:44px}" in tail
    assert ".chat-workspace .composer-controls .btn-secondary" in tail
    assert ".chat-workspace .composer-controls select" in tail
    # Lazy surfaces load after style.css, so their re-floors
    # must sit at the end of surfaces.css to win.
    stail = surfaces[surfaces.rindex("RAR-F"):]
    assert "@media (pointer:coarse)" in stail
    assert ".sp-subnav-chip{min-height:44px}" in stail
    assert '[data-cal="prev"],[data-cal="next"]{min-width:44px}' in stail
    assert ".files-workspace summary" in stail
    assert ".tool-tab-body summary" in stail


def test_knowledge_hit_disc_stays_44_on_screen():
    js = _read("js/features/knowledge/knowledge.js")
    # Hit radius compensates the viewBox meet scale instead
    # of a fixed r=22 that shrinks on short viewports.
    assert "hit.setAttribute('r', 22)" not in js
    assert "22 / scale" in js
    assert "clientHeight" in js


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


def test_status_words_on_soft_tint_keep_aa():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for cls, token in ((".token-counter.warning", "warning"),
                       (".token-counter.danger", "danger")):
        match = re.search(re.escape(cls) + r"\{([^}]*)\}", style)
        assert match, cls
        assert (f"color:color-mix(in srgb,var(--{token}) 75%,"
                "var(--text-primary))") in match.group(1), cls
    # Badge/inv/diff words moved to the lazy sheet with the
    # same 75% mix, never raw status on its own tint.
    for cls, token in ((".badge.cat-design", "danger"),
                       (".badge.cat-behavioral", "warning"),
                       (".badge.cat-productivity", "success"),
                       (".badge.cat-knowledge", "info"),
                       (".badge.cat-personal", "reasoning"),
                       (".inv-auto", "success"),
                       (".inv-both", "warning"),
                       (".ca-diff-add", "success"),
                       (".file-diff-add", "success"),
                       (".file-diff-del", "danger"),
                       (".change-review-text ins", "success")):
        bodies = re.findall(re.escape(cls) + r"\s*\{([^}]*)\}", surfaces)
        assert bodies, cls
        assert any(f"color:color-mix(in srgb,var(--{token}) 75%,"
                   "var(--text-primary))" in body for body in bodies), cls
    palettes = [
        ({"success": "#176324", "warning": "#7F4F12",
          "danger": "#A02C2C", "info": "#235A90",
          "reasoning": "#6240B0"}, "#262019", "#E9DFCB"),
        ({"success": "#54C07E", "warning": "#E2A13E",
          "danger": "#F07F7F", "info": "#6EA8E6",
          "reasoning": "#B094FC"}, "#EFE7D8", "#353027"),
        ({"success": "#0B3D91", "warning": "#5C6200",
          "danger": "#A43450", "info": "#7B2D8B",
          "reasoning": "#00695F"}, "#262019", "#E9DFCB"),
        ({"success": "#4DA3FF", "warning": "#FFD166",
          "danger": "#FF8A5C", "info": "#C9A8E0",
          "reasoning": "#5FD4C4"}, "#EFE7D8", "#353027"),
        ({"success": "#004D5E", "warning": "#5C6200",
          "danger": "#A43450", "info": "#6A3FA0",
          "reasoning": "#0B3D91"}, "#262019", "#E9DFCB"),
        ({"success": "#5FD4C4", "warning": "#FFE066",
          "danger": "#FF8A5C", "info": "#D0A2F7",
          "reasoning": "#4DA3FF"}, "#EFE7D8", "#353027"),
        ({"success": "#176324", "warning": "#78563C",
          "danger": "#7F1D1D", "info": "#923A90",
          "reasoning": "#5B3A8E"}, "#262019", "#E9DFCB"),
        ({"success": "#35BE5C", "warning": "#FFB26B",
          "danger": "#FF7D5A", "info": "#E879C6",
          "reasoning": "#C9A8E0"}, "#EFE7D8", "#353027"),
    ]
    for stats, primary, ground in palettes:
        for status in stats.values():
            fg = _blend(_hex(status), _hex(primary), 0.75)
            bg = _blend(_hex(status), _hex(ground), 0.16)
            assert _ratio(fg, bg) >= 4.5, status


def test_colour_vision_shape_cues():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # Status dots: shape, not colour alone, eager so a
    # palette-cache-miss first paint already differs.
    for mode in ("deuteranopia", "protanopia", "tritanopia"):
        scope = f':root[data-colour-vision="{mode}"]'
        assert f"{scope} .status-dot.local" in style, mode
        assert f"{scope} .status-dot.offline" in style, mode
    assert "transform:rotate(45deg)" in style  # local = diamond
    # Workflow nodes: border style per outcome in lazy sheet.
    assert '[data-colour-vision] .wf-node-succeeded' in surfaces
    assert '[data-colour-vision] .wf-node-failed' in surfaces
    assert '[data-colour-vision] .wf-node-skipped' in surfaces


def test_settings_search_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("youtube spotify shopping hotel recipe workout",
                 "meditation call recording",
                 "cricket stock market bitcoin crypto gold price petrol",
                 "homework timetable attendance",
                 "poem joke",
                 "gst income tax pan card aadhaar passport"):
        assert term in page, term


def test_interaction_css_deferred_chat_home_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".chat-instructions-dialog label",
                     ".chat-find-dialog[open]",
                     ".chat-history-filter-dialog form",
                     ".file-preview-dialog{width:",
                     ".tool-picker-menu{",
                     ".badge.cat-design{",
                     ".clarification-card{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    for selector in (".home-view", ".composer{", ".msg-action-btn{",
                     ".auth-submit", ".pair-card-page",
                     ".mermaid-diagram .diagrams-preview"):
        assert selector in style, selector
    # Moved bases must not clobber the eager coarse floors:
    # dialog fields and tool-picker rows re-asserted after.
    tail = surfaces[surfaces.index("RAR-F: moved from eager"):]
    assert ".chat-instructions-dialog :is(textarea,select" in tail
    assert ".tool-picker-menu button{min-height:44px}" in tail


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
