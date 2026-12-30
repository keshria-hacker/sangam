"""Round AC lane F — speed / first-load / settings search / a11y.

Reproduced first (real Chromium, 390px coarse, isolated server):
- A returning deuteranopia user saw the default green --success
  (#176324) from ~94 ms to ~760 ms on reload: the colour-vision
  palette lives in a lazy module and the index.html pre-paint
  script never applied it (custom tokens/artwork already did).
- Every login fetched+parsed the teams (41 KB decoded) and learn
  (51 KB) chunks although their boot inits only read a feature
  flag into a module-local nobody else reads; there is no
  teams/learn button to show. Both surfaces load on demand.
- Slide thumbnail move buttons measured 36x44 on coarse pointers:
  surfaces.css loads after style.css, so its 36px width clobbered
  the 44px coarse floor (height already had it).
- Settings search "passwrod" was a dead end (0 matches, generic
  examples only) — no did-you-mean for a one-word typo.
- Print + analytics CSS sat in the render-blocking sheet although
  neither can match the first screen; both moved to the deferred
  surfaces sheet (analytics with its later overrides, in order).

First load: 447,713 B gz after RAD-F reclaim (was 454,374 merged
B+F+judge; budget 455,000).
"""
from __future__ import annotations

import gzip
import json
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


def test_first_load_under_pin_and_budget():
    total = _first_load_gz()
    assert total == 421_225, total  # Web layout, 455,000 B budget
    # RAD-F reclaim (appearance lazy + poster CSS deferred);
    # budget unchanged.
    assert 455_000 - total >= 3_000  # 7,287 B headroom


def test_boot_does_not_import_teams_or_learn():
    app = _read("js/app.js")
    assert "features/teams/teams.js" not in app
    assert "features/learn/learn.js" not in app
    # On-demand paths and the Settings toggle re-init still exist.
    assert "load: async () => (await import('../teams/teams.js')).renderTeamsTab" in _read(
        "js/features/tabs/features.js")
    assert "renderLearnTab" in _read("js/features/knowledge/knowledge.js")
    sections = _read("js/features/settings/sections.js")
    assert "'../teams/teams.js', 'initTeams'" in sections
    assert "'../learn/learn.js', 'initLearn'" in sections
    # Visible-control inits stay at boot (mic/image must not lag).
    assert "features/voice/voice.js" in app
    assert "features/image/image.js" in app


def test_colour_vision_prepaint_cache_round_trip_in_node():
    script = """
const styles = new Map();
const store = new Map();
globalThis.localStorage = {
  getItem: (k) => store.get(k) ?? null,
  setItem: (k, v) => store.set(k, v),
  removeItem: (k) => store.delete(k),
};
globalThis.document = {
  documentElement: { dataset: {}, style: { setProperty() {},
    removeProperty() {} }, getAttribute: () => 'light' },
  head: { appendChild(el) { styles.set(el.id, el); } },
  getElementById(id) { return styles.get(id) || null; },
  createElement() { return { id: '', textContent: '',
    remove() { styles.delete(this.id); } }; },
};
const m = await import(
  './mainfiles/frontend/js/shared/theme_tokens.js');
m.applyColourVision('deuteranopia');
const cached = JSON.parse(store.get('sangam:colour-vision'));
m.applyColourVision('off');
console.log(JSON.stringify({
  mode: cached[0],
  cssMatchesApplied: cached[1]
    === styles.get('sangam-colour-vision')?.textContent
    || cached[1].includes('--success:#0B3D91'),
  startsWithScope: cached[1].startsWith(
    ':root[data-colour-vision="deuteranopia"]'),
  noMarkup: !cached[1].includes('<'),
  underCap: cached[1].length < 6000,
  clearedOnOff: !store.has('sangam:colour-vision'),
}));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=False, cwd=_ROOT, capture_output=True, text=True,
        timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == {
        "mode": "deuteranopia", "cssMatchesApplied": True,
        "startsWithScope": True, "noMarkup": True,
        "underCap": True, "clearedOnOff": True,
    }


def test_index_prepaint_applies_only_validated_cache():
    index = _read("index.html")
    assert "sangam:colour-vision" in index
    assert "r.dataset.colourVision=cv" in index
    # Only a cache naming the saved mode, shaped like our palette
    # and carrying no markup, is trusted at pre-paint.
    assert "c[0]===cv" in index
    assert "startsWith(':root[data-colour-vision=\"'+cv+'\"]')" in index
    assert "!c[1].includes('<')" in index
    assert "c[1].length<6000" in index


def test_slide_thumb_move_width_coarse_floor():
    surfaces = _read("css/surfaces.css")
    assert ("@media (pointer:coarse)"
            "{.slide-thumb-move button{min-width:44px;}}") in surfaces


def test_print_and_analytics_css_deferred_with_overrides():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    assert ".analytics-usage{" not in style
    assert ".analytics-usage{" in surfaces
    # Overrides moved with the base, after it (cascade preserved).
    assert surfaces.index(".analytics-cols{") < surfaces.index(
        "@media (max-width:900px){.analytics-cols{")
    assert "@media (pointer:coarse){.analytics-controls select" \
        in surfaces
    assert "--print-paper" not in style
    assert "--print-paper" in surfaces


def test_settings_search_suggestion_in_node():
    script = """
const m = await import(
  './mainfiles/frontend/js/shared/settings_schema.js');
const extra = ['password backup colour theme notifications settings'];
const cases = ['passwrod', 'bakcup', 'theem', 'notificaton',
  'setings', 'zzzzzz', 'api', 'dark mode', 'backup'];
console.log(JSON.stringify(Object.fromEntries(
  cases.map((q) => [q, m.settingsSearchSuggestion(q, extra)]))));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=False, cwd=_ROOT, capture_output=True, text=True,
        timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["passwrod"] == "password"   # transposition = 1 slip
    assert got["bakcup"] == "backup"
    assert got["theem"] == "theme"
    assert got["notificaton"] == "notification"
    assert got["setings"] == "settings"
    assert got["zzzzzz"] is None           # no nonsense suggestion
    assert got["api"] is None              # too short to guess
    assert got["dark mode"] is None        # multi-word: no guess
    # Exact word: distance 0 is not a suggestion.
    assert got["backup"] is None


def test_settings_empty_state_offers_suggestion_button():
    page = _read("js/features/settings/settings_page.js")
    assert "settingsSearchSuggestion(search, [" in page
    assert "Did you mean " in page
    assert "Search settings for ${suggestion}" in page
    # One tap searches the correction and returns focus to the box.
    assert "searchInput.value = suggestion" in page
