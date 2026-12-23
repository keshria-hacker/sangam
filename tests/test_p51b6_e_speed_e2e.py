"""P51 batch6-E: test entirely — speed/first-load regression.

Found by measuring the merged batch-5 tree (d676ad79) the way the
standing pins measure it: first load was 456,309 B gz, OVER the
455,000 B budget (the <=454,950 tripwires in test_p51_perf_mobile /
test_p26/p40/p43 perf suites could not pass; batch seams had run
only their new tests). Fix: the shortcut matcher
(shared/shortcuts.js, 3,245 B gz) and the offline banner
(shared/offline.js, 811 B gz) are not needed for the welcome/chat
first paint, so app.js lazy-loads both right after boot
(initGlobalListeners, pre-auth). Escape stays hard-coded, the
palette stub keeps the default Ctrl+P / Ctrl+Shift+F bindings
working while the matcher loads, and the shortcuts help modal
refreshes once the module lands. Measured after on the batch-6 seam tree (A-D merged): 453,394 B gz
(1,606 B headroom under the unchanged 455,000 budget; 457,008
before the fix on that tree). Agent E errored before committing;
the seam salvaged this uncommitted fix + test from its worktree.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
APP = (FRONTEND / "js/app.js").read_text(encoding="utf-8")


def _eager_files() -> list[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_back_under_budget():
    files = _eager_files()
    total_gz = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                     mtime=0)) for p in files)
    # Budget unchanged; measured 453,394 on the batch-6 seam tree
    # after the lazy-load fix (457,008 before it; 456,309 at base).
    assert total_gz < 455_000, total_gz
    assert total_gz <= 454_950, total_gz


def test_shortcut_matcher_and_offline_banner_are_lazy():
    eager = {p.name for p in _eager_files()}
    assert "shortcuts.js" not in eager
    assert "offline.js" not in eager
    # No static import of either in the boot module...
    assert "from './shared/shortcuts.js'" not in APP
    assert "from './shared/offline.js'" not in APP
    # ...but both load right after boot, pre-auth.
    assert "import('./shared/shortcuts.js')" in APP
    assert "import('./shared/offline.js')" in APP
    assert "loadShortcuts().then" in APP


def test_shortcuts_still_work_while_matcher_loads():
    # Escape is hard-coded, never gated on the matcher.
    assert "if (e.key === 'Escape')" in APP
    # Palette stub: default bindings work before the module lands.
    assert "'open-palette'" in APP and "'search-content'" in APP
    assert "!shortcutsModule" in APP
    # Help modal refreshes once the module arrives.
    assert "refreshShortcutsModal" in APP
    assert "shortcutsModule.getEffectiveShortcuts" in APP
    assert "shortcutsModule.bindingDisplayParts" in APP
    # Both key handlers go through the guarded matcher.
    assert APP.count("const action = matchShortcut(e)") == 2
