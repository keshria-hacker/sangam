"""Round P lane E — phone Back closes the top overlay only.

Reproduced in real Chromium (390px and 320px, isolated backend,
mock provider) on base a605a4766: several chat-first overlays were
never registered with the overlay-history stack (focus_trap.js),
so phone Back either left Sangam entirely (Chat tools menu,
Format bar, slash menu, @/#/$ trigger menu, tab actions menu) or
closed two layers at once (More > Mode/Tools/Tune drill-in: Back
closed the sub-popover AND More, while Escape correctly closed
only the sub-popover). Drafts typed before Back were lost with
the page. Fixes register each overlay on open and unregister on
every close path, mirroring Escape, with focus restored to the
owning button / message box. Also: slash-command and workspace
open failures showed raw error text; now plain words + next step.

Verified after the fix in Chromium at 390px and 320px: Back
closes Mode/Tools/Tune keeping More open (focus on its button),
second Back closes More; slash/trigger/format/chat-tools/tab
actions each close on Back staying in Sangam with the draft kept;
slash delete-and-reopen, outside tap, and Chat tools -> Find
dialog -> Back all behave with no dead Back entry.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_sub_popovers_are_top_overlay_for_back():
    pop = _read("js/features/composer/popovers.js")
    assert "pushOverlayHistory(closeSubPopoverForBack)" in pop
    assert pop.count("pushOverlayHistory(closeSubPopoverForBack)") == 3
    # Every close path unregisters (toggle, outside click, Escape,
    # option select, settings/model change all funnel here).
    assert "popOverlayHistory(closeSubPopoverForBack)" in pop
    # Back refocuses the drill-in's own button, More stays open.
    assert "modePopover: 'modeBtn'" in pop
    assert "export function closeComposerPopovers()" in pop
    chat = _read("js/features/chat/chat.js")
    # Closing More never strands an open drill-in inside it.
    assert chat.count("closeComposerPopovers();") == 2


def test_chat_tools_and_format_bar_back():
    chat = _read("js/features/chat/chat.js")
    assert "pushOverlayHistory(closeToolsForBack)" in chat
    assert "popOverlayHistory(closeToolsForBack)" in chat
    fmt = _read("js/features/composer/format_toolbar.js")
    assert "pushOverlayHistory(closeForBack)" in fmt
    assert "popOverlayHistory(closeForBack)" in fmt


def test_slash_and_trigger_menus_back_keep_draft():
    for rel in ("js/features/composer/slash.js",
                "js/features/composer/triggers.js"):
        src = _read(rel)
        assert "pushOverlayHistory(close)" in src, rel
        assert "popOverlayHistory(close)" in src, rel
        # Abort (composer teardown) unregisters too.
        assert "close();\n    menu.remove();" in src, rel


def test_tab_actions_menu_back():
    tabs = _read("js/features/tabs/tabs.js")
    assert "pushOverlayHistory(closeForBack)" in tabs
    assert "popOverlayHistory(closeForBack)" in tabs
    assert "const closeForBack = () => close(true);" in tabs


def test_plain_errors_no_raw_text():
    slash = _read("js/features/composer/slash.js")
    assert "err?.message" not in slash
    assert "could not finish" in slash
    assert "Your message is kept" in slash
    pop = _read("js/features/composer/popovers.js")
    assert "Could not open the selected workspace" in pop
    assert "message: error.message" not in pop


def test_first_load_within_budget():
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
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    # 452,694 + 421 Back registration (RP-E) + 113 shell title/clip
    # (RP-A) in eager chat/tabs/popovers; budget never raised.
<<<<<<< HEAD
    assert total == 421_455, total  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert total == 420_096, total  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert total <= 455_000
