"""Round AG lane F — speed/a11y/first-load, stale pins, cold start.

Reproduced in Chromium (coarse pointer, both sheets loaded) at
390/768/1024px on the RAF seam tree:
- chat-group export 40x40, design-control segments 40 tall,
  announcement close 40x40 at tablet widths (its 44px rule is
  phone-width only), chat-panel tabs 37 tall, palette mode
  buttons 40 tall at tablet widths, Tune popover Reset 36 tall
  at tablet widths, settings custom-section small buttons 40
  tall (specificity beats the coarse .btn-sm floor), colour
  picker 32x40, poster layer pick 40 tall, slide Present 36
  tall, create editor-bar small buttons 40 tall, settings
  search-clear 40 wide, and the slide resize handle 14x14 —
  style.css's coarse 24px rule loses to surfaces.css's later
  14px base (the sheet-order bug class, WCAG 2.5.8 floor is 24).
- Speed: the Calendar+Email CSS block (~6.0 KB raw, ~900 B gz)
  still sits in eager style.css although no calendar/email
  selector can match the first screen (welcome/login/chat);
  both surfaces open only after sign-in, by which time app.js
  has flipped surfaces.css to media="all".
- Stale pins: AGENTS.md still quoted RAF-F's lane-local
  428,387/26,613 while the seam measured 428,650/26,350, and
  the exact-pin comments kept the old 26,613 headroom.
- Contrast measured, not assumed: accent-text links, the
  0.75-opacity link-host suffix and the 0.68/0.75-opacity
  calendar/email text are >=4.5:1 in both themes; pinned so
  they cannot drift silently (guard, passing before the fix).
- Cold start guard (passing before): importing backend.main
  loads 779 modules and none of the heavy optional stacks
  (httpx/PIL/numpy/playwright/...); ceiling pinned at 790 so a
  new eager heavy import is caught in this lane's scope.
"""
from __future__ import annotations

import gzip
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_coarse_44px_refloor_covers_measured_sub44_controls():
    style = _read("css/style.css")
    # The re-floor must come last so the min-width/tablet and
    # higher-specificity desktop rules measured above cannot
    # silently win it back on coarse pointers.
    refloor = style.rindex("RAG-F")
    assert refloor > style.rindex("RAF-F")
    block = style[refloor:]
    assert "@media (pointer:coarse)" in block
    surfaces = _read("css/surfaces.css")
    deferred = surfaces.split("/* RAV-F: coarse floors", 1)[1].split("/* RAW-F:", 1)[0]
    assert "@media (pointer:coarse)" in deferred and "min-height:44px" in deferred
    block += deferred
    for selector in (".chat-group-export-btn",
                     ".design-control .sg-segment",
                     ".announcement-banner button",
                     ".chat-panel-tabs [role=\"tab\"]",
                     ".palette-modes button.btn-sm",
                     ".composer-more .composer-popover .btn-sm",
                     ".sp-custom-section .btn-sm",
                     ".sp-custom-section .studio-picker"):
        assert selector in block, selector
    assert block.count("44px") >= 4


def test_surfaces_coarse_floors_win_sheet_order():
    surfaces = _read("css/surfaces.css")
    refloor = surfaces.rindex("RAG-F")
    block = surfaces[refloor:]
    assert "@media (pointer:coarse)" in block
    for selector in (".poster-layer-pick",
                     ".slide-present-btn",
                     ".create-ed-bar .btn-sm",
                     ".sp-search-clear"):
        assert selector in block, selector
    # Resize handle: intended coarse size is 24px (WCAG 2.5.8 AA
    # floor; Alt+arrow keys are the non-drag path), restored in
    # the sheet that loads last so the 14px base cannot win.
    assert ".slide-resize{width:24px;height:24px}" in block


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


def test_calendar_email_css_deferred_and_first_load_reclaimed():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # Calendar/Email open only after sign-in; their base rules
    # leave the render-blocking sheet for the deferred one.
    for selector in (".calendar-page{display:flex", ".calendar-grid{",
                     ".email-page{display:flex", ".email-layout{display:grid",
                     ".email-row-snippet{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    # The coarse email-checkbox margin rule must travel with the
    # block: in style.css it would lose to the moved base rule.
    moved = surfaces.index(".email-row-wrap input[type=\"checkbox\"]")
    assert surfaces.index(
        ".email-row-wrap input[type=\"checkbox\"]{margin-top:0}",
        moved) > moved
    total = _first_load_gz()
    assert total < 428_650, total  # seam pin; lane must reclaim
    assert total <= 455_000  # budget unchanged, never raised


def test_stale_first_load_pins_tell_the_truth():
    total = _first_load_gz()
    headroom = 455_000 - total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{headroom:,} B headroom" in agents, headroom
    # Every exact pin in the suite carries the measured value
    # and a headroom comment that matches its own arithmetic.
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"== (42\d_\d+)", text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
        if "headroom 26,613" in text and headroom != 26_613:
            stale.append((path.name, "headroom 26,613"))
    assert stale == [], stale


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


def _blend(fg, bg, alpha):
    return tuple(round(a * alpha + b * (1 - alpha))
                 for a, b in zip(fg, bg, strict=True))


def test_accent_text_and_opacity_text_contrast_at_least_aa():
    # accent-text = color-mix(accent 30%, text-primary); the
    # link-host suffix renders it at 0.75 opacity; calendar
    # weekdays / email snippet are text-primary at 0.75 and
    # dim calendar cells at 0.68. Grounds: base/surface/elevated.
    themes = {
        "light": ("#8A4B12", "#262019",
                  ["#F3EDE0", "#F8F3E8", "#FCF9F1"]),
        "dark": ("#DFA66B", "#EFE7D8",
                 ["#1C1A17", "#23201B", "#2A2620"]),
    }
    style = _read("css/style.css")
    assert "--accent-text:color-mix(in srgb,var(--accent) 30%," \
        "var(--text-primary))" in style
    for theme, (accent, primary, grounds) in themes.items():
        accent_text = _blend(_hex(accent), _hex(primary), 0.30)
        for ground in grounds:
            bg = _hex(ground)
            assert _ratio(accent_text, bg) >= 4.5, (theme, ground)
            host = _blend(accent_text, bg, 0.75)
            assert _ratio(host, bg) >= 4.5, (theme, ground, "host")
            for alpha in (0.75, 0.68):
                faded = _blend(_hex(primary), bg, alpha)
                assert _ratio(faded, bg) >= 4.5, \
                    (theme, ground, alpha)


def test_cold_start_import_stays_light():
    code = (
        "import sys, backend.main\n"
        "heavy = [m for m in ('httpx', 'httpcore', 'PIL', 'numpy',"
        " 'pandas', 'playwright', 'reportlab', 'openpyxl', 'pptx',"
        " 'docx', 'fitz', 'torch', 'transformers',"
        " 'sentence_transformers', 'chromadb', 'faiss', 'cv2',"
        " 'backend.llm', 'backend.providers', 'backend.websearch')"
        " if m in sys.modules]\n"
        "print(heavy)\n"
        "print(len(sys.modules))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT / "mainfiles",
        capture_output=True, text=True, timeout=300, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = proc.stdout.splitlines()
    assert lines[0] == "[]", proc.stdout
    assert int(lines[1]) <= 790, proc.stdout
