"""P20-UI13 round-13 pins: unseen states beyond P18/P19.

Fresh-eyes audit (data-filled/empty/error/loading/long/narrow/dark/
high-contrast/keyboard/mobile) found, beyond rounds 1-12: the last
copy paths with no failure word (keyboard copy-last, palette
copy-last, citation copy-paragraph, writing-studio fallback claiming
"Copied" when execCommand returned false, home copyText throwing when
the clipboard API is absent on plain-HTTP LAN, spreadsheet copy
silently not reaching the system clipboard, auth token copy selecting
without saying so), warning toasts rendered as info (no icon, colour
or alert role), blocked window.open calls doing nothing (design
preview, artifact download), the one-shot install prompt staying
clickable after use, lazy sections failing to a blank area (home
everyday, agent group chat, library tools panel, startup modules),
workflow external disconnect swallowing failure, slide Present mode
letting Tab escape behind the overlay and dropping focus on stop,
100vh shell/modal heights under mobile browser chrome, and 32px
touch targets on coarse pointers. Behaviour is proven by the
Chromium probe in the batch record; these pins stop regression.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_copy_never_silent_or_fake():
    app = _read("js/app.js")
    assert "Last response could not be copied" in app
    palette = _read("js/features/palette/palette.js")
    assert "Last response could not be copied" in palette
    assert "No assistant message to copy" in palette
    msg = _read("js/features/chat/message_view.js")
    assert "could not be copied" in msg
    assert "could not be copied`, message: 'Select it and copy it manually.'" in msg
    writing = _read("js/features/create/writing_studio.js")
    # Lane V: copy routes through the LAN-safe helper; no raw
    # execCommand/clipboard bypass remains outside the helper.
    assert "copyTextToClipboard(text)" in writing
    assert "document.execCommand('copy')" not in writing
    assert "Copy failed" in writing
    home = _read("js/features/home/home.js")
    assert "navigator.clipboard?.writeText(text)\n    .then" not in home
    sheet = _read("js/features/create/spreadsheet.js")
    assert "paste inside Sangam still works" in sheet
    auth = _read("js/features/auth/auth.js")
    assert "Selected — press Ctrl+C" in auth


def test_warning_toast_is_a_warning():
    constants = _read("js/shared/constants.js")
    assert "WARNING: 'warning'" in constants
    assert "warning: 'fa-triangle-exclamation'" in constants
    toast = _read("js/shared/toast.js")
    assert "type === 'error' || type === 'warning'" in toast
    css = _read("css/style.css")
    assert ".toast.warning{border-color:color-mix(in srgb, var(--warning)" in css
    assert ".toast.warning .toast-icon{color:var(--warning); background:var(--warning-soft);}" in css
    assert "toast-bar" not in css  # refine B: no countdown line


def test_blocked_windows_and_install_prompt_say_so():
    design = _read("js/features/design/design-studio.js")
    assert design.count("Preview window blocked") >= 1
    assert "window.open(url, '_blank', 'noopener,noreferrer');\n  setTimeout" not in design
    runs = _read("js/features/runs/runs.js")
    assert "Download window blocked" in runs
    pair = _read("js/features/auth/pair.js")
    assert "Install was not started" in pair


def test_lazy_sections_fail_honestly_not_blank():
    home = _read("js/features/home/home.js")
    assert "Notes and activity could not load" in home
    hub = _read("js/features/agents/hub.js")
    assert "Group chat could not load" in hub
    lib = _read("js/features/library/library.js")
    assert "Tool servers could not load" in lib
    app = _read("js/app.js")
    assert "Some parts of Sangam could not load" in app
    wf = _read("js/features/workflows/workflows.js")
    assert "Could not disconnect" in wf


def test_present_mode_traps_and_restores_focus():
    slides = _read("js/features/create/slide_editor.js")
    assert "overlay.setAttribute('aria-modal', 'true')" in slides
    assert "e.key === 'Tab'" in slides
    assert "restoreFocus" in slides
    assert ".slide-present-bar{flex-wrap:wrap;justify-content:center;}" in SURFACES


def test_mobile_dvh_and_coarse_targets():
    css = _read("css/style.css")
    assert ".app-shell{display:flex; height:100vh; height:100dvh; overflow:hidden; overflow:clip; position:relative;}" in css  # P23 toggle anchor
    assert ".app-shell{height:calc(100vh - 52px);height:calc(100dvh - 52px);}" in css
    assert ".modal{max-width:100%;max-height:100vh;max-height:100dvh;" in css
    assert "@media (pointer:coarse){.toast-close,.tab .tab-close,.poster-layer-btn,.chat-group-export-btn{width:40px;height:40px;min-width:40px;min-height:40px;}}" in css
    assert "@media (pointer:coarse){.tab{min-height:44px;}.td-tight .tab{min-width:44px;}.tab-add{width:44px;height:44px;}}" in css  # P51B89-C: tabs grew to 44
