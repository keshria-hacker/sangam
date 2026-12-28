"""Round AE lane F — first-load reclaim (local only).

Measured before at base 0a8aec77d: first load 447,713/455,000 B gz
(7,287 B headroom). sidebar.js (19,619 B gz; 20,017 B gz with
shared/search.js, which only it imports eagerly) was a static
import of app.js, so first paint waited on fetching+parsing the
whole chat-history/search/drawer module although the auth overlay
covers the inert app shell until sign-in and nothing in the
welcome/sign-in screen can touch it. It now loads in parallel at
boot (single-flight, init on first successful load — the RAD-F
appearance pattern); startApplication still awaits the chat list
through the same sidebarLoadChatList() call, and every global /
shortcut entry point delegates through the loader, so a failed
load retries on next use instead of leaving dead controls.
Budget unchanged at 455,000 B gz.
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


def test_first_load_reclaimed_budget_unchanged():
    total = _first_load_gz()
<<<<<<< HEAD
    assert total == 421_455, total  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert total == 420_096, total  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert 455_000 - total >= 20_000, total


def test_sidebar_not_in_eager_graph_but_still_wired():
    app = _read("js/app.js")
    # No static import drags sidebar.js (or search.js) into first load.
    assert "from './features/sidebar/sidebar.js'" not in app
    # Single-flight parallel load; init rides the first successful
    # load so a failed boot load cannot leave the controls dead.
    assert "sidebarInited" in app and "m.initSidebar()" in app
    assert "sidebarPromise = null" in app  # failure resets for retry
    # Boot kicks the parallel load off (init), before auth resolves.
    init = app.index("async function init()")
    assert "loadSidebar();" in app[init:]
    # startApplication still overlaps models + chat list, awaiting
    # the sidebar module through the same call shape as before.
    assert "await Promise.all([loadProvidersAndModels(), " \
        "sidebarLoadChatList()]);" in app
    # Shortcut + global namespace entry points delegate via loader.
    assert "sidebarResetHistoryView();" in app
    for name in ("openChat: sidebarOpenChat",
                 "deleteChat: sidebarDeleteChat",
                 "renderChatHistory: sidebarRenderChatHistory",
                 "openMobileSidebar,", "closeMobileSidebar,"):
        assert name in app, name
    for fn in ("function sidebarLoadChatList",
               "function sidebarResetHistoryView",
               "function sidebarOpenChat",
               "function sidebarDeleteChat",
               "function sidebarRenderChatHistory",
               "function openMobileSidebar",
               "function closeMobileSidebar"):
        assert fn in app, fn
    # A sidebar that cannot load at sign-in is said plainly and
    # the Retry path re-runs startApplication (loader retries).
    assert "chat list could not load" in app


def test_sidebar_module_behaviour_surface_unchanged():
    sidebar = _read("js/features/sidebar/sidebar.js")
    for export in ("export function initSidebar()",
                   "export async function loadChatList()",
                   "export function renderChatHistory(filter)",
                   "export function resetHistoryView()",
                   "export async function openChat(chatId",
                   "export async function deleteChat(chatId)",
                   "export function openMobileSidebar()",
                   "export function closeMobileSidebar()"):
        assert export in sidebar, export
