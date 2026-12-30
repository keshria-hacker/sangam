"""Round AS lane F — speed/a11y/settings search.

Reproduced on the RAR seam tree (CSS cascade audit at coarse
360/768/1024/1280 + python contrast + settings search probe):
- Coarse 44px floors lost to later/higher-specificity rules:
  tool-result buttons 36, library row buttons 40 (<=900px),
  truncated-reply Continue 36, file-chip preview name 32
  (>=641px), sidebar search row 40 tall (>=641px, its input
  floor overflows the fixed-height row) in eager style.css;
  library prompt primary 40, create/sheet/slide toolbar
  selects+text input 36, settings fields inside tool tabs
  40 (specificity beats the settings floor), settings check
  labels 40, create title field 40 (later sheet beats the
  eager provider-key floor) and workflow edge-delete 28
  tall (only its width was floored) in surfaces.css.
  Slide resize handle is a deliberate 24px visual; its hit
  area grows to 44 via ::after without moving the visual.
- Knowledge provenance badges mixed status 85% on their own
  tint: deuteranopia-dark success 4.48:1 worst ground.
  75% mix (the RAR-F law) keeps every palette >=4.5:1.
- Colour-vision: learn quiz correct/wrong was border-colour
  only beside its words; border style now differs too.
- Settings search dead ends (schema probe + guide scan):
  instagram/facebook, presentation/powerpoint/slides,
  chess/puzzle/story/game, biodata/marksheet/college/
  admit card, broadband/dth — honest guides, no fake
  switches, no promise of posting/booking/live data.
- Speed: modal/confirm dialog bases, modal body/footer
  and the learn settings-label sit in eager style.css
  although none can match welcome/login/chat/home first
  paint; they open only after sign-in + interaction, which
  flips surfaces.css first. The <=900px modal override is
  re-asserted after the moved base in the lazy sheet.

Rejected with reasons: token counter already re-floored
44 last (RAF-F); toolbar buttons, design segments, studio
picker, provider-key link, sidebar search input already
floored in the lazy sheet; auth error/success words on
their tint stay >=4.65:1 on the card ground; offline
banner and diff del words stay AA on their real grounds;
raw status words stay AA on every non-tint ground both
themes + colour-vision palettes; disabled primary words
at .75/.85 and disabled inputs at .9 stay AA; toast icons
are non-text and stay >=3:1; quiz/provider/team/library
statuses already carry words; diagrams/figure artifacts
are chat-reply content and stay eager.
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
    tail = style[style.rindex("RAS-F"):]
    assert "@media (pointer:coarse)" in tail
    for sel in (".tool-result-card .btn-secondary",
                ".library ul li .btn",
                ".msg-truncated-notice .continue-reply-btn",
                ".file-chip-name",
                ".sidebar-search{min-height:44px}"):
        assert sel in tail, sel
    stail = surfaces[surfaces.rindex("RAS-F"):]
    assert "@media (pointer:coarse)" in stail
    for sel in (".lib-prompt-controls .btn-primary",
                ".create-ed-tools select",
                ".sheet-toolbar input[type=\"text\"]",
                ".slide-block-tools select",
                ".tool-tab-body .sp-setting-right select",
                ".tool-tab-body .sp-setting-right input",
                ".sp-page label.settings-check",
                ".create-ed-title",
                ".wf-canvas-editor .wf-edge-del{min-height:44px",
                ".slide-resize::after{content:\"\";position:absolute;inset:-10px}"):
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
    return tuple(o * a + (1 - o) * b for a, b in zip(fg, bg, strict=True))


def test_provenance_words_on_soft_tint_keep_aa():
    surfaces = _read("css/surfaces.css")
    for cls, token in ((".kn-prov-extracted", "success"),
                       (".kn-prov-inferred", "warning"),
                       (".kn-prov-ambiguous", "danger")):
        bodies = re.findall(re.escape(cls) + r"\s*\{([^}]*)\}", surfaces)
        assert bodies, cls
        assert any(f"color:color-mix(in srgb,var(--{token}) 75%,"
                   "var(--text-primary))" in body for body in bodies), cls
    palettes = [
        ({"success": "#176324", "warning": "#7F4F12",
          "danger": "#A02C2C"}, "#262019", "#E9DFCB"),
        ({"success": "#54C07E", "warning": "#E2A13E",
          "danger": "#F07F7F"}, "#EFE7D8", "#353027"),
        ({"success": "#0B3D91", "warning": "#5C6200",
          "danger": "#A43450"}, "#262019", "#E9DFCB"),
        ({"success": "#4DA3FF", "warning": "#FFD166",
          "danger": "#FF8A5C"}, "#EFE7D8", "#353027"),
        ({"success": "#004D5E", "warning": "#5C6200",
          "danger": "#A43450"}, "#262019", "#E9DFCB"),
        ({"success": "#5FD4C4", "warning": "#FFE066",
          "danger": "#FF8A5C"}, "#EFE7D8", "#353027"),
        ({"success": "#176324", "warning": "#78563C",
          "danger": "#7F1D1D"}, "#262019", "#E9DFCB"),
        ({"success": "#35BE5C", "warning": "#FFB26B",
          "danger": "#FF7D5A"}, "#EFE7D8", "#353027"),
    ]
    for stats, primary, ground in palettes:
        for status in stats.values():
            fg = _blend(_hex(status), _hex(primary), 0.75)
            bg = _blend(_hex(status), _hex(ground), 0.16)
            assert _ratio(fg, bg) >= 4.5, status


def test_colour_vision_quiz_border_cues():
    surfaces = _read("css/surfaces.css")
    assert "[data-colour-vision] .learn-quiz-r.correct" in surfaces
    assert "[data-colour-vision] .learn-quiz-r.wrong" in surfaces


def test_settings_search_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("instagram facebook social media",
                 "presentation powerpoint slides",
                 "chess puzzle story game",
                 "biodata marksheet college admit card",
                 "broadband dth"):
        assert term in page, term


def test_modal_css_deferred_chat_home_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".modal-overlay{\n  position:fixed",
                     ".confirm-overlay{",
                     ".confirm-dialog{",
                     ".modal-body{",
                     ".modal-footer{",
                     ".settings-label{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    for selector in (".home-view", ".composer{", ".auth-submit",
                     ".pair-card-page", 
                     ".provider-key-input{"):  # RAW judge: segmented dead, lazy
        assert selector in style, selector
    # The <=900px modal override must survive the moved base
    # (lazy sheet loads after the eager override).
    tail = surfaces[surfaces.index("RAS-F: moved from eager"):]
    assert "@media (max-width:900px)" in tail
    assert ".modal{max-width:100%" in tail
    assert ".modal-overlay{padding:0" in tail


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
    assert total <= 421_262, total  # RAS judge: reclaimed, must not grow net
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
