"""Round Q lane A — create-hub Back, notification Open, phone/a11y sweep.

Reproduced in real Chromium (desktop 1280, phone 390/320 with a
coarse touch pointer, stubbed API) on base bad181e9e:

1. Create-hub menus (New blank, editor History, editor Export) and
   the section-strip More expansion were never registered with the
   overlay-history stack, so phone/browser Back left Create (or the
   editor) for Chat instead of closing the top menu only; focus
   landed in the message box. Fixes register one stable closer per
   surface (RP-E pattern): Back closes only the menu/expansion and
   returns focus to its button, drafts kept; every other close path
   (item pick, outside tap, Escape, focus-out, re-render, menu
   switch) unregisters, so no dead Back entry remains — verified:
   second Back then leaves to Chat, outside-tap close then Back
   leaves at once, History->Export switch Back closes Export only.
2. Decision notifications ("A typed decision needs you") had no
   Open button; they now open Work > Activity, where the waiting
   approval and its typed-decision panel live (verified navigating:
   "Needs you" section, title "Activity — Sangam"). Ingress
   notifications (sent in from outside Sangam) have no in-app
   destination, so they say so plainly with the source named
   instead of carrying a fake button.
3. Fresh sweep at 390/320 (coarse pointer): drawer, tab strip,
   composer, Create list/menus, editor, notifications panel — no
   horizontal overflow, no unnamed controls, every visible control
   >=44px, drawer focus lands on Close, Escape returns focus to the
   menu button, drawer Tab cycles inside, reduced-motion zeroes
   drawer/menu transitions, and sampled text contrast passes AA in
   light+dark x off/deuteranopia/protanopia/tritanopia. No genuine
   defect found there beyond (1)/(2); nothing changed for it.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_create_hub_menus_back_registered():
    hub = _read("js/features/create/hub.js")
    assert "pushOverlayHistory(closeMenusForBack)" in hub
    # New blank, keyboard-open, Export and History open sites.
    assert hub.count("pushOverlayHistory(closeMenusForBack)") == 4
    # Back closes only the open menu and refocuses its button.
    assert "document.querySelector('.create-new-menu:not(.hidden)')" in hub
    assert "btn?.focus({ preventScroll: true })" in hub
    # Every close path unregisters: closeAllMenus (outside tap, item
    # picks, menu switch, editor re-render) and both close() helpers
    # (Escape / focus-out for keyboard and History menus).
    assert hub.count("popOverlayHistory(closeMenusForBack)") == 3
    assert "closeAllMenus(); // RQ-A: a re-render" in hub
    # Item picks route through closeAllMenus, not a bare hide that
    # would strand the Back entry.
    assert "exportMenu.classList.add('hidden')" not in hub
    assert "menu.classList.add('hidden');\n        btn.setAttribute" not in hub


def test_section_more_expansion_back_registered():
    tabs = _read("js/shared/section_tabs.js")
    assert "pushOverlayHistory(closeForBack)" in tabs
    assert "popOverlayHistory(closeForBack)" in tabs
    # Back collapses only the expansion, focus back on More.
    assert "moreBtn.focus({ preventScroll: true })" in tabs


def test_decision_notification_opens_activity_ingress_honest():
    notes = _read("js/features/notifications/notifications.js")
    assert "decision: ['work', 'activity', 'Open activity']" in notes
    # Ingress: no fake Open; plain words naming the outside source.
    assert "note.source_type === 'ingress'" in notes
    assert "Sent in from outside Sangam" in notes
    assert "nothing to open here" in notes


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
    # RQ-A touched only lazy surfaces (create hub, section tabs,
    # notifications); first-load is unchanged from the Round P seam.
<<<<<<< HEAD
    assert total == 421_455, total  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert total == 420_096, total  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert total <= 455_000
