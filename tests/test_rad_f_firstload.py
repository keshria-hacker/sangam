"""Round AD lane F — first-load reclaim (local only).

Reproduced first at base f00e6312b: first-load pin 454,374/455,000
B gz (626 B headroom). Two non-first-paint costs sat in the eager
graph:

- settings/appearance.js (6,450 B gz) was a static import of
  app.js, so app boot waited on fetching+parsing it although the
  index.html pre-paint script already paints the saved look
  (theme/accent/colour-vision/font/scale/artwork/banner/custom
  CSS) from cache before first paint. It now loads in parallel
  at boot (single-flight); startApplication still awaits it
  before applying the server-loaded appearance, and the theme
  toggle shares the same loader.
- The Create > Poster canvas CSS block (1,746 B gz standalone)
  sat in render-blocking style.css although no poster selector
  can match the first screen (welcome/login/chat); it moved to
  the deferred surfaces.css, inserted before the existing
  surfaces poster overrides so they still win, with its later
  coarse-pointer rules (poster-check / summary / inputs 44px)
  relocated after it so the moved base cannot clobber them.

Budget unchanged at 455,000 B gz; target >= 3,000 B headroom.
"""
from __future__ import annotations

import gzip
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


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


def test_first_load_headroom_at_least_3kb_budget_unchanged():
    total = _first_load_gz()
<<<<<<< HEAD
    assert total == 421_455, total
=======
    assert total == 420_096, total
>>>>>>> rau/f
    assert 455_000 - total >= 3_000, total


def test_appearance_not_in_eager_graph_but_still_applied():
    app = _read("js/app.js")
    # No static import drags appearance.js into first load.
    assert "from './features/settings/appearance.js'" not in app
    # Single-flight parallel load at boot wires the toggles,
    # settings sync and preferences (initAppearance unchanged).
    # RAD judge: init rides the first successful load, so a
    # failed boot load cannot leave the toggles dead.
    assert "appearanceInited" in app and "m.initAppearance()" in app
    # After server settings load, appearance is awaited and
    # applied before the rest of startApplication proceeds.
    start = app.index("export async function startApplication()")
    awaited = app.index("await loadAppearance()", start)
    applied = app.index("appearance?.applyAppearance()", start)
    assert start < awaited < applied
    # Theme shortcut shares the loader (retry after a failed load).
    assert "loadAppearance().then((m) => m?.toggleTheme())" in app
    # Global namespace applySettings routes through the loader
    # (a bare applyAppearance reference here page-errored on
    # sign-in in Chromium before this was caught).
    assert "applySettings: () => loadAppearance()" in app
    assert "applySettings: applyAppearance" not in app
    # Mic/image visible-control inits stay wired at boot.
    assert "import('./features/voice/voice.js')" in app
    assert "import('./features/image/image.js')" in app


def test_poster_css_deferred_with_cascade_and_coarse_floors():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    assert ".poster-studio{" not in style
    assert ".poster-studio{" in surfaces
    # Moved base sits before the pre-existing surfaces poster
    # overrides, so those overrides still win (cascade kept).
    assert surfaces.index(".poster-studio{") < surfaces.index(
        ".poster-layer-btn{width:36px;height:36px;}")
    assert surfaces.index(".poster-studio{") < surfaces.index(
        ".poster-swatch{width:44px;height:44px;}")
    # Later coarse rules that used to beat the base in style.css
    # were relocated after it: 44px check row, summary, inputs.
    base = surfaces.index(".poster-studio{")
    for rule in (
            ".poster-check{min-height:44px;display:inline-flex;",
            ".poster-studio summary{min-height:44px;",
            ".poster-studio :is(select,input"):
        assert surfaces.index(rule) > base, rule
        assert rule not in style, rule
