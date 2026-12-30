"""Round V lane E — phone Back for Work editors, settings-search
state words, drawer breakpoint focus.

Reproduced in real Chromium (390px coarse touch + desktop 1280,
isolated backend, mock provider) on base d58d44b78:

- Work > Automations: Back from New automation / New trigger /
  New connection switched tab to Chat and left the form open
  unseen; same for Work > Email Compose / Connect account.
  Back is now each form's Cancel: clean closes only the form
  (focus back on its New/Compose/Connect button), dirty asks
  the same discard question as Cancel (keep-editing keeps the
  typed words and re-arms Back), a save in flight refuses.
  Verified after the fix, including no dead Back afterwards
  (next Back returns to Chat, chat draft kept).
- Settings search: "on" was a filler word but "off" was not,
  so "sound off", "notifications off", "enable dark mode",
  "disable animations", "stop notifications" and "allow
  notifications" dead-ended while "turn on …" twins worked.
  "cookies", "tracking", "permissions", "spellcheck",
  "autocorrect", "offline" and "do not disturb" also found
  nothing, and "feedback" led with Haptic feedback (vibrate).
  Each now lands on its one honest place; spellcheck says
  plainly there is no Sangam switch (device keyboard/browser).
- Drawer breakpoint: focus on the desktop sidebar toggle fell
  to <body> when the window shrank 1280 -> 390 (and the phone
  toggle's focus on the way back). It now lands on the toggle
  the new layout shows, both ways.

Audited clean in the same runs (no change made): chat, drawer
(Tab trapped, Escape returns focus, draft kept), Work/Create/
Knowledge/Library subsections, Settings categories and Design
at 390px and 320px — no document horizontal overflow, no
sub-44px phone targets, no unnamed visible controls (label-
wrapped inputs excluded); text/status contrast >= 4.5:1 in
Paper/Ink/OLED/high-contrast across off/deuteranopia/
protanopia/tritanopia; tool switches ~0.31s and Settings open
~1.5-1.6s on this shared VM (no speed claim beyond that).
"""
from __future__ import annotations

import gzip
import re
import shutil
import subprocess
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_automation_forms_back_is_cancel():
    src = _read("js/features/automations/ui.js")
    assert "import { popOverlayHistory, pushOverlayHistory }" in src
    # One shared arming helper; all three forms use it.
    assert src.count("armFormBack(wrap,") == 4  # definition + 3 forms
    assert "confirmDiscardForm(wrap, 'trigger')" in src
    assert "confirmDiscardForm(wrap, 'connection')" in src
    assert "confirmDiscardAutomationForm(form)" in src
    # Busy save refuses Back and stays armed; manual closes disarm.
    assert "form.getAttribute('aria-busy') === 'true'" in src
    assert "function disarmFormBack(wrap)" in src
    assert "closeFormWrap(wrap, bodyEl.querySelector('#trgNew'))" in src
    assert "closeFormWrap(wrap, bodyEl.querySelector('#intgNew'))" in src


def test_email_editor_and_connect_back_is_cancel():
    src = _read("js/features/email/email.js")
    assert "import { popOverlayHistory, pushOverlayHistory }" in src
    assert "pushOverlayHistory(closeEditorForBack)" in src
    assert "pushOverlayHistory(closeConnectForBack)" in src
    assert "popOverlayHistory(closeEditorForBack)" in src
    assert "popOverlayHistory(closeConnectForBack)" in src
    # Dirty Back asks exactly as Cancel does; busy refuses.
    assert "if (await confirmDiscardEditor()) closeEditor(true);" in src
    assert "if (await confirmDiscardConnect()) closeConnect(true);" in src
    assert src.count("submit.disabled") >= 2


def test_settings_search_state_words_and_honest_landings():
    node = shutil.which("node")
    assert node, "node is required for the settings-search harness"
    script = r"""
const m = await import(process.argv[1]);
const check = (name, cond) => {
  if (!cond) throw new Error('FAIL ' + name);
  console.log('ok', name);
};
check('sound off', m.searchSettings('sound off')[0]?.key
  === 'notificationSound');
check('notifications off finds rows',
  m.searchSettings('notifications off').length > 0);
check('disable animations matches Reduce motion control',
  m.matchesSettingsQuery('disable animations',
    ['Reduce motion', 'fewer animations', 'animation motion off']));
check('enable dark mode matches Theme control',
  m.matchesSettingsQuery('enable dark mode',
    ['Theme (Paper or Ink)', 'dark Ink', 'theme dark mode']));
check('stop notifications matches',
  m.matchesSettingsQuery('stop notifications',
    ['Push notifications', 'alerts', 'notifications alerts']));
check('do not disturb matches telling',
  m.matchesSettingsQuery('do not disturb',
    ['Telling you things', 'quiet hours', 'quiet disturb dnd']));
check('gibberish still misses', m.searchSettings('zzzzqq').length === 0);
"""
    result = subprocess.run(
        [node, "--input-type=module", "-e", script,
         str(_FE / "js/shared/settings_schema.js")],
        capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    page = _read("js/features/settings/settings_page.js")
    for term in ("cookies tracking tracker", "permissions permission",
                 "offline install download app application pwa", "disturb dnd mute",
                 "['Send feedback'", "['Spellcheck & autocorrect'",
                 "There is no spellcheck switch in Sangam"):
        assert term in page, term


def test_drawer_breakpoint_focus_lands_on_visible_toggle():
    src = _read("js/features/sidebar/sidebar.js")
    seg = src[src.index("function onSidebarBreakpoint()"):]
    seg = seg[:seg.index("const handle = elements.sidebarResize;")]
    assert "const before = document.activeElement;" in seg
    assert "active.closest?.('[inert]')" in seg
    assert "before && before !== document.body && lost" in seg
    assert "visibleSidebarToggle()?.focus()" in seg
    assert "phoneLayout.matches ? elements.mobileSidebarToggle : elements.sidebarToggle" in src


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
    assert total <= 455_000, total
