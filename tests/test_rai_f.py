"""Round AI lane F — speed/accessibility/phone.

Reproduced in Chromium (coarse pointer, real app, isolated
backend) on the RAH seam tree:
- Composer More checkbox rows measured 38px tall at 768/1024px
  coarse (390px was 44): the .composer-more
  .settings-hint:has(>input) 38px rule outranks the coarse
  .composer-more .query-mode-toggle 44px floor, and the 44px
  phone rule is max-width:640px only. The Chat tools button in
  the compare bar measured 36px at 1024px coarse:
  .chat-compare-bar .chat-tool-btn (36px, >=641px) outranks the
  coarse .chat-tools-btn 44px floor.
- Settings search dead ends (measured "No settings match"):
  "ist", "india time", "local time", "date format", "24 hour"
  (the Timezone field exists in Telling), "qr scanner",
  "take photo", "selfie" (camera guide + pairing QR exist),
  "microphone permission", "notification permission",
  "location permission" (no honest guide, unlike camera).
- Telling timezone refused plain spellings the calendar and
  automations already read: "IST", "India",
  "India Standard Time", "asia/kolkata", "Asia / Kolkata"
  all raised "could not be recognised" while quiet hours are
  the one place a beginner types a zone by hand.
- Speed: the Learn / Library-skill / Agent-hub / Routes CSS
  block (~14.3 KB raw) still sits in eager style.css although
  none of those surfaces can paint before sign-in; surfaces.css
  flips to media="all" after sign-in. The later
  .lib-skill-md transparent override travels with it so the
  moved base cannot clobber it; .modal-body/.settings-label
  stay eager (modals can paint pre-sign-in).
- Guards (passing before): 390px doc width == viewport and no
  sub-44 visible controls across every feature section and
  settings category/group at 390/768 coarse (empty states);
  colour-vision palette contrast (RAH-F) plus diff/quiz status
  colours riding the palette tokens, never hard-coded hex.
"""
from __future__ import annotations

import gzip
import os
import re
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_coarse_checkbox_rows_and_chat_tools_refloor():
    style = _read("css/style.css")
    refloor = style.rindex("RAI-F")
    assert refloor > style.rindex("RAH-F")
    block = style[refloor:]
    assert "@media (pointer:coarse)" in block
    # Specificity must beat the 38px :has() rule and the 36px
    # compare-bar rule, not just repeat the losing selectors.
    assert '.composer-more .settings-hint:has(>input[type="checkbox"])' \
        in block
    assert ".composer-more .model-tool-selection label" in block
    assert ".chat-compare-bar .chat-tool-btn" in block
    assert "min-height:44px" in block


def test_learn_library_hub_routes_css_deferred():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".learn-outline-list{", ".learn-quiz-r.correct{",
                     ".learn-scene-grid{", ".learn-mention-item{",
                     ".lib-skill-detail{", ".lib-risks{",
                     ".agent-hub{", ".hub-card{", ".hub-form{",
                     ".routes-view{", ".route-row{",
                     ".skill-import-modal{"):
        # Base rule at line start; higher-specificity overrides
        # (.tool-tab-body .hub-form{...}) may stay eager.
        assert not re.search(r"^" + re.escape(selector), style,
                             re.M), selector
        assert selector in surfaces, selector
    # The transparent-preview override travelled after the base,
    # in the sheet that loads last, so the elevated background
    # cannot win back.
    base = surfaces.index(".lib-skill-md{")
    override = surfaces.index(".lib-skill-md{background:transparent;",
                               base)
    assert override > base
    assert ".lib-skill-md{background:transparent;" not in style
    # Modals and settings labels can paint before sign-in.
    assert ".modal-body{" in style
    assert ".settings-label{" in style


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
    assert total < 427_671, total  # RAH seam pin; lane reclaims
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
        if "headroom 27,329" in text and headroom != 27_329:
            stale.append((path.name, "headroom 27,329"))
    assert stale == [], stale


def test_settings_search_plain_time_camera_permission_words():
    page = _read("js/features/settings/settings_page.js")
    telling = page.split("telling: [")[1].split("\n  ],")[0]
    for term in ("ist", "india time", "local time", "date format",
                 "24 hour"):
        assert term in telling, term
    assert "'[data-telling-timezone]'" in page
    # Camera guide answers the words people type for it.
    privacy = page.split("'privacy-overview': [")[1].split("\n  ],")[0]
    for term in ("qr scanner", "take photo", "selfie",
                 "microphone permission", "notification permission"):
        assert term in privacy, term
    # Location has a real control in Make Sangam yours.
    assert "location permission" in page
    assert "'[data-p-location]'" in page


def test_telling_timezone_reads_plain_spellings():
    from backend.telling import validate_prefs

    for typed in ("IST", "India", "India Standard Time",
                  "asia/kolkata", "Asia / Kolkata", "Kolkata",
                  "Asia/Kolkata"):
        prefs = validate_prefs({"timezone": typed})
        assert prefs["timezone"] == "Asia/Kolkata", typed
    assert validate_prefs({"timezone": "UTC"})["timezone"] == "UTC"
    assert validate_prefs(
        {"timezone": "london"})["timezone"] == "Europe/London"
    with pytest.raises(ValueError):
        validate_prefs({"timezone": "Not/AZone"})
    with pytest.raises(ValueError):
        validate_prefs({"timezone": "  "})


def test_colour_vision_status_rides_palette_tokens():
    surfaces = _read("css/surfaces.css")
    # Diff add/remove must follow the palette, not fixed hex.
    assert ".ca-diff-add{display:block;background:var(--success-soft)" \
        in surfaces
    # RAS-E re-pin: AA color-mix of the same danger token.
    assert (".file-diff-del{color:color-mix(in srgb,"
            "var(--danger) 75%,var(--text-primary))") in surfaces
    # Quiz correct/wrong borders ride the tokens wherever the
    # Learn block lives (eager or deferred sheet).
    both = _read("css/style.css") + surfaces
    assert ".learn-quiz-r.correct{border-color:var(--success);}" in both
    assert ".learn-quiz-r.wrong{border-color:var(--danger);}" in both
    tokens = _read("js/shared/theme_tokens.js")
    for cue in (".toast.success{border-left:4px solid",
                ".toast.warning{border-left:4px dashed",
                ".toast.error{border-left:6px double",
                ".toast.info{border-left:4px dotted"):
        assert cue in tokens, cue
