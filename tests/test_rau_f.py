"""Round AU lane F — speed/accessibility/settings search.

Reproduced on the RAT seam tree (Chromium coarse fixtures at
360/768/1280 with real ancestors + python contrast + settings
search word probe):
- Coarse 44px floors missed: notification-channel event
  checkbox labels 20 (the Gotify twin is floored), chat
  Ask-other-models model checkbox labels 25.3, Tune sampling
  number inputs 38.8 in the composer popover, plan-step
  comment text inputs 38.8 in the chat plan card.
- The external-link glyph sat at opacity .5: 2.77:1 light on
  chalk paper, under the 3:1 non-text floor (dark 3.96:1).
  At .75 it keeps >=4.5:1 both themes.
- Colour-vision: token-counter warning vs danger was tint
  and border colour only (the words are counts, no state
  word). Border style now differs too, in the eager sheet
  so the cue paints with the composer at first paint; the
  75% status mix keeps AA on its soft tint in both themes
  and every colour-vision palette.
- Settings search dead ends: video editing/reels/thumbnail/
  logo, pdf merge/split/compress + passport photo/resize,
  shayari/suvichar/meme/stylish name, debate/current
  affairs/gk — honest guides, no fake switches, no promise
  of editing, filing or live news.
- Speed: artifact-pages/files-workspace/privacy/artifact-
  filters/results/file-row CSS sits in eager style.css
  although it only renders in tool/settings surfaces after
  sign-in + interaction, which flips surfaces.css first;
  none can match welcome/login/chat/home first paint. The
  [hidden] guard and chat/home/composer stay eager.
- Cold start: eager import graph and index link/script
  count pinned so boot requests cannot regress silently.

Rejected with reasons: telling quiet-hours time inputs
already 44 via the sp-setting-right coarse floor; compare
synthesis select and life bare fields floored inside the
tool-tab body; preset-picker select floored in the composer
popover; ca-plan-skip 44 in its real plan-step ancestor;
segmented/auth-back/sheet-ref dead or non-interactive;
artwork/gallery/slide thumbs carry media height; disabled
.btn/.btn-secondary/branch/toast/clarify words at .75 and
files-busy tertiary at .85 stay AA on their real grounds;
send-sending glyph non-text >=3:1; email priority and
calendar chip carry their state in words; diagrams/figures
and message artifacts are chat-reply content and stay eager.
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


def test_coarse_floors_channel_panel_tune_plan():
    surfaces = _read("css/surfaces.css")
    tail = surfaces[surfaces.rindex("RAU-F"):]
    assert "@media (pointer:coarse)" in tail
    for sel in ("label:has(>input[data-channel-event])",
                ".chat-panel-models label",
                ".composer-more input[data-sampling]",
                ".ca-plan-step input[type=\"text\"]"):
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


def test_external_link_glyph_keeps_aa():
    style = _read("css/style.css")
    match = re.search(
        r"assistant-response a\[href\^=\"http\"\][^{]*:after \{([^}]*)\}",
        style)
    assert match
    opacity = float(re.search(r"opacity:\s*([0-9.]+)",
                              match.group(1)).group(1))
    assert opacity >= 0.75, opacity
    # accent-text = 30% accent + 70% text-primary, on paper/ink
    # and elevated grounds, both themes.
    for accent, primary, ground in (
            ("#8A4B12", "#262019", "#F3EDE0"),
            ("#8A4B12", "#262019", "#FCF9F1"),
            ("#DFA66B", "#EFE7D8", "#1C1A17"),
            ("#DFA66B", "#EFE7D8", "#2A2620")):
        fg = _blend(_hex(accent), _hex(primary), 0.3)
        eff = _blend(fg, _hex(ground), opacity)
        assert _ratio(eff, _hex(ground)) >= 4.5, (accent, ground)


def test_colour_vision_token_counter_cues_eager_and_aa():
    style = _read("css/style.css")
    for sel in ("[data-colour-vision] .token-counter.warning",
                "[data-colour-vision] .token-counter.danger"):
        assert sel in style, sel
    # warning, danger, text-primary, composer ground: base
    # themes plus every colour-vision palette.
    palettes = [
        ("#7F4F12", "#A02C2C", "#262019", "#FCF9F1"),
        ("#E2A13E", "#F07F7F", "#EFE7D8", "#2A2620"),
        ("#5C6200", "#A43450", "#262019", "#FCF9F1"),
        ("#FFD166", "#FF8A5C", "#EFE7D8", "#2A2620"),
        ("#FFE066", "#FF8A5C", "#EFE7D8", "#2A2620"),
        ("#78563C", "#7F1D1D", "#262019", "#FCF9F1"),
        ("#FFB26B", "#FF7D5A", "#EFE7D8", "#2A2620"),
    ]
    for warning, danger, primary, ground in palettes:
        for colour in (warning, danger):
            fg = _blend(_hex(colour), _hex(primary), 0.75)
            bg = _blend(_hex(colour), _hex(ground), 0.14)
            assert _ratio(fg, bg) >= 4.5, (colour, ground)


def test_settings_search_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("video editing reels thumbnail logo",
                 "pdf merge split compress passport photo resize",
                 "shayari suvichar meme stylish",
                 "debate current affairs gk general knowledge"):
        assert term in page, term


def test_tool_surface_css_deferred_guards_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".artifact-pages{display:flex",
                     ".files-workspace label{",
                     ".privacy-archive-review{",
                     ".artifact-filters{display:flex",
                     "[data-artifact-results] ul{",
                     ".file-row-name{",
                     "#runHistory [data-history-retry]"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    for selector in (".artifact-pages[hidden]{display:none;}",
                     ".home-view", ".composer{",
                     ".token-counter.warning{",
                     ".response-outline{",
                     ".segmented button{"):
        assert selector in style or selector in surfaces, selector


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
    assert len(_eager_files()) <= 37  # RAU judge re-pin
    index = _read("index.html")
    assert index.count("<link") <= 14
    assert index.count("<script") <= 6
    assert 'id="surfaceStyles" rel="stylesheet" ' \
           'href="css/surfaces.css?v=1" media="print"' in index


def test_first_load_reclaimed_and_pins_truthful():
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in _eager_files())
    assert total <= 421_494, total  # RBA-B re-pin, budget unchanged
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
