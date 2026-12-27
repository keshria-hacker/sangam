"""Lane G5: settings/design customisation + phone navigation +
accessibility regressions.

Measured in real Chromium against the real backend (desktop 1280 +
phone 390 touch, fresh account):

- Phone/browser Back from Settings (or any tool tab) left Sangam
  entirely — no history entries existed, so Back exited the app
  instead of returning to Chat. Forward landed on the welcome.
- A custom accent with unreadable accent-as-text (white on Paper,
  1.17:1) warned only ~5,500px below the accent control on a
  phone, while the chip beside the control said "readable".
- Settings search listed the one place twice when a control carried
  its section's exact name ('background' -> Background artwork x2,
  'about' -> About Sangam x2); 'english' found nothing.
- A settings change made offline exhausted its retries in seconds
  and never retried on reconnect — the change was lost on reload
  unless the person hunted for the retry button.

Verified good at base (no change): theme/accent/colour-vision apply
whole-app and persist server-side across reload and a fresh phone
context; preset contrast AA in Paper/Ink/High contrast/OLED and all
accent presets; every settings category at 390px has 44px targets
and no horizontal overflow; drawer Escape/backdrop and profile-menu
Escape return focus.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_tab_switch_is_a_history_entry_so_back_stays_in_sangam():
    tabs = _read("js/features/tabs/tabs.js")
    # Root entry seeded; each real tab change pushes one entry.
    assert "history.replaceState({ sangamTab: activeTabId }, '');" in tabs
    # RL-E/RM-E: a destination chosen from an overlay replaces the
    # overlay entry; any other real tab change pushes one entry.
    assert "if (changed && !historyNav) {" in tabs
    assert "history.replaceState({ sangamTab: tabId }, '');" in tabs
    assert "history.pushState({ sangamTab: tabId }, '');" in tabs
    # Back/Forward switch tabs without pushing a fresh entry, and a
    # since-closed tab lands on Chat instead of a dead entry.
    assert "addEventListener('popstate'" in tabs
    assert "const open = id === 'main' || openTabs.some((t) => t.id === id);" in tabs
    assert "switchTab(open ? id : 'main');" in tabs
    # URL cleanups must not wipe the tab state off the entry.
    assert "replaceState(window.history.state" in _read("js/app.js")
    assert "replaceState(window.history.state" in _read(
        "js/features/polish/polish.js")


def test_contrast_warning_sits_beside_the_accent_control():
    design = _read("js/features/settings/theme_tokens.js")
    # Two warning homes: beside Accent and by the fine-tune editor.
    assert design.count('data-contrast-warnings role="status"') == 2
    accent = design.split("data-accent-section", 1)[1]
    assert "data-contrast-warnings" in accent.split("data-design-groups", 1)[0]
    # Both homes always say the same thing.
    assert "wrap.querySelectorAll('[data-contrast-warnings]')" in design
    assert "for (const el of warningEls) { el.hidden = false; el.textContent = warningText; }" in design


def test_settings_search_never_lists_the_one_place_twice():
    page = _read("js/features/settings/settings_page.js")
    # A named section is still suppressed when its matched control
    # already carries the section's exact name.
    assert "&& !controls.some(({ section: s, control }) =>" in page
    assert "s.id === section.id && control[0] === section.label" in page
    # 'english' reaches Language like every other language name.
    assert "answer language english hindi" in page


def test_settings_save_retries_itself_on_reconnect():
    store = _read("js/shared/settings_store.js")
    assert "window.addEventListener('online', retrySettingsSave);" in store


def test_first_load_budget():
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
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
