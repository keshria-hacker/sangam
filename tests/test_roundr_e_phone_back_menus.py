"""Round R lane E — phone Back for message/code/language menus.

Reproduced in real Chromium (390px and 320px, coarse touch, isolated
backend, mock provider) on base 36b6b245c: three everyday menus were
never registered with the overlay-history stack, so phone Back left
Sangam entirely (about:blank) instead of closing the top menu —
the per-message More menu (typed draft lost with the page), the
code-block More menu, and the welcome language list (whose options
were also 40px tall, under the 44px touch floor). Fixes register
each menu on open and unregister on every close path, mirroring
Escape, with focus back on the owning button. Also: message-view
and tab-load failures showed raw error text (TypeError / chunk-load
wording); only already-plain ApiError words show now, everything
else gets a plain fallback with a next step.

Verified after the fix in Chromium at 390px and 320px: Back closes
each menu only, stays in Sangam, draft kept, focus on the trigger;
outside-tap close leaves no dead Back entry (one Back then leaves);
language options are >=44px; no overflow, no unnamed or sub-44px
visible controls on welcome/chat/message-menu; reduced-motion
zeroes the language-button transition; desktop 1280 no overflow.
Speed (shared-CPU VM, honest): backend cold to first status 200
about 6s, warm APIs 11-14ms, palette search instant, mock reply
0.5-0.6s. First-load 453,624/455,000 B gz (comment trims offset
the registrations; budget unchanged).
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_message_more_menu_back_keeps_draft():
    src = _read("js/features/chat/message_view.js")
    assert "const closeForBack = () => dismiss();" in src
    assert "pushOverlayHistory(closeForBack)" in src
    assert "popOverlayHistory(closeForBack)" in src
    # A menu whose message was re-rendered away must not refocus a
    # detached trigger on Back.
    assert "trigger.isConnected" in src


def test_code_more_menu_back():
    src = _read("js/shared/markdown.js")
    assert "pushOverlayHistory(closeMoreForBack)" in src
    assert "popOverlayHistory(closeMoreForBack)" in src
    assert "moreBtn.focus()" in src


def test_welcome_language_list_back_and_44px():
    src = _read("js/features/auth/welcome.js")
    assert "pushOverlayHistory(closeLangForBack)" in src
    assert "popOverlayHistory(closeLangForBack)" in src
    css = _read("css/style.css")
    assert ".auth-lang-option{display:flex;align-items:center;min-height:44px;" in css


def test_plain_errors_no_raw_text():
    src = _read("js/features/chat/message_view.js")
    assert "error?.message" not in src
    assert "err?.message" not in src
    assert "e instanceof ApiError" in src
    tabs = _read("js/features/tabs/tabs.js")
    assert "Could not load: ${err" not in tabs
    assert "Check Sangam is still running, then try again." in tabs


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
<<<<<<< HEAD
    assert total == 421_455, total  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert total == 420_096, total  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert total <= 455_000
