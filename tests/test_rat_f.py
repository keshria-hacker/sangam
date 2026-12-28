"""Round AT lane F — speed/a11y/settings search.

Reproduced on the RAS seam tree (Chromium coarse fixtures at
360/768/1280 with real ancestors + python contrast + settings
search probe):
- Coarse 44px floors missed checkbox label rows outside the
  tool body: chat share-review 25.2, chat-history archived
  filter 23.2, home telemetry kn-toggle 22 (tool-tab rows
  already floored), single-line popover-check 43.2 (composer
  strong+small rows measure 54.5 and stay), notebook/watched/
  note source-picker rows 26.6 in chat.
- Diff delete words used raw danger-strong on their soft
  tint: 4.08:1 light / 4.44:1 dark on an elevated-2 ground
  (3.58/3.98 on elevated-3). The 75% status mix the add
  side and file-diff already use keeps >=4.5:1 on the real
  surface-raised and elevated-2 grounds, both themes and
  every colour-vision palette.
- Colour-vision: library risk levels were colour-only
  beside one shared warning icon (the client scan words do
  not name the level); poster selected layer was border
  colour only. Border style/width now differ too.
- Settings search dead ends: kundli/panchang/mantra/puja,
  watermark, zip/unzip, torrent, driving licence, leave
  application — honest guides, no fake switches, no
  promise of prediction, filing or downloading.
- Speed: voice/dictation caption CSS sits in eager
  style.css although the caption, timer and cancel only
  appear after the mic is pressed, which flips
  surfaces.css first; none can match welcome/login/chat/
  home first paint (all start hidden).

Rejected with reasons: profile row 60.3 and settings
search result 58 with real content; auth back/forgot,
tab-picker-all, memory-del, term-search, studio picker/
range, sheet-check, cmp-blind, ca-lifecycle, lib-tools
and search-depth radios already floored in their real
ancestors; wf-port visual 14 with a 44 coarse hit area;
artwork/gallery/slide thumbs carry media height; msg
actions already min-width 44 in .msg-actions; disabled
primary/danger/auth words at .85 and disabled inputs at
.9 stay AA, disabled icon glyphs are non-text >=3:1;
toast icons non-text on tint >=3:1; status words (run
board, team, provider, learn, library) already carry
their state in words; calendar today already 2px border;
email snippet / md-link host / calendar dim opacity words
stay AA on their real grounds; diagrams/figures are
chat-reply content and stay eager.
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


def test_coarse_checkbox_label_rows_outside_tool_body():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    tail = style[style.rindex("RAT-F"):]
    assert "@media (pointer:coarse)" in tail
    assert ".nb-source-picker label.settings-hint" in tail
    stail = surfaces[surfaces.rindex("RAT-F"):]
    assert "@media (pointer:coarse)" in stail
    for sel in (".chat-share-dialog .chat-share-review",
                ".chat-history-filter-dialog "
                "label.chat-history-filter-archived",
                ".kn-toggle",
                ".popover-check"):
        assert sel in stail, sel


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


def test_diff_delete_words_on_soft_tint_keep_aa():
    surfaces = _read("css/surfaces.css")
    bodies = re.findall(r"\.ca-diff-del\s*\{([^}]*)\}", surfaces)
    assert bodies
    assert any("color:color-mix(in srgb,var(--danger) 75%,"
               "var(--text-primary))" in body for body in bodies)
    # danger, text-primary, surface-raised, elevated-2 grounds:
    # base themes plus every colour-vision palette.
    palettes = [
        ("#A02C2C", "#262019", "#FCF9F1", "#E9DFCB"),
        ("#F07F7F", "#EFE7D8", "#2A2620", "#353027"),
        ("#A43450", "#262019", "#FCF9F1", "#E9DFCB"),
        ("#FF8A5C", "#EFE7D8", "#2A2620", "#353027"),
        ("#7F1D1D", "#262019", "#FCF9F1", "#E9DFCB"),
        ("#FF7D5A", "#EFE7D8", "#2A2620", "#353027"),
    ]
    for danger, primary, raised, elev2 in palettes:
        for ground in (raised, elev2):
            fg = _blend(_hex(danger), _hex(primary), 0.75)
            bg = _blend(_hex(danger), _hex(ground), 0.13)
            assert _ratio(fg, bg) >= 4.5, (danger, ground)


def test_colour_vision_risk_and_poster_selected_cues():
    surfaces = _read("css/surfaces.css")
    for sel in ("[data-colour-vision] .lib-risk-high",
                "[data-colour-vision] .lib-risk-medium",
                "[data-colour-vision] .lib-risk-low",
                "[data-colour-vision] .poster-layer-row.is-selected"):
        assert sel in surfaces, sel


def test_settings_search_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("kundli panchang mantra puja",
                 "watermark",
                 "zip unzip archive torrent",
                 "driving licence leave application"):
        assert term in page, term


def test_voice_caption_css_deferred_chat_home_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".voice-caption{", ".voice-caption-text{",
                     ".voice-caption-actions{", ".dict-caption{",
                     ".dict-timer{", ".dict-cancel{",
                     ".speak-msg-btn.speaking{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    for selector in (".home-view", ".composer{", ".auth-submit",
                     ".pair-card-page", ".switch-track{",
                     ".segmented button{", ".provider-key-input{",
                     ".icon-btn.recording{"):
        assert selector in style, selector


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
    assert total <= 421_262, total  # RAS seam: must not grow net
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
