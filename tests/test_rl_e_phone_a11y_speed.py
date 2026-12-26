"""Round L lane E: phone Back, residual tiny targets, speed.

Real-Chromium evidence (isolated backend, phone 390x844 touch,
360/320px, desktop 1366): every main screen (chat, drawer, tab
picker, Overview/Work/Create/Knowledge/Library/Settings/Documents/
Automations/Email/Calendar/Image/Files, composer More, model
picker, notifications, profile) scanned for sub-44px targets and
unnamed controls — clean except the defects below; keyboard Tab
order/focus rings clean. Genuine defects reproduced and fixed:

1. Phone Back left Sangam from any overlay on the first history
   entry (fresh open -> drawer/picker/More/model/notifications/
   palette/sign-in -> Back -> about:blank). RI-E only handled Back
   when an earlier in-app entry existed. Opening an overlay now
   pushes one history entry; Back closes only the top overlay
   (nested drawer+profile verified), manual close consumes the
   entry on the next tick (synchronous consumption truncates a
   tab entry pushed by choosing a destination — measured), and
   choosing a destination replaces the overlay entry so no dead
   Back remains. Focus returns to each trigger.
2. At <=340px composer targets were 40px (320px measured). The row
   now wraps at 44px for everyone, as accessibility mode already
   did; Send lands bottom-right, no overflow at 320px.
3. Speed: first open with setup owed fired /models and /providers
   4x each (boot probe + setup re-probes per trigger). Setup now
   trusts the boot catalogue state and single-flights rechecks
   (measured 2x each; the second is the stale-catalogue recheck).
   First-load reclaim: settings/open.js, artwork_core.js and
   knowledge/project_sources.js lazy-load on use instead of riding
   first load, offsetting the overlay-history wiring — first load
   stays exactly 453,382/455,000 B gz, budget and pins unchanged.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


CSS = _read("css/style.css")
TRAP = _read("js/shared/focus_trap.js")
TABS = _read("js/features/tabs/tabs.js")


def test_overlay_history_helper_contract():
    assert "export function pushOverlayHistory(close)" in TRAP
    assert "export function popOverlayHistory(close)" in TRAP
    assert "export function overlayHistoryBack()" in TRAP
    # One entry per overlay, carrying the current tab.
    assert "sangamOverlay: 1" in TRAP
    # Manual close consumes on the next tick, never synchronously
    # (a destination choice replaces the entry first). RM-E: one
    # entry for the whole nested stack, so no dead Back remains.
    assert "let entryLive = false;" in TRAP
    assert "consumeTimer ??= setTimeout" in TRAP
    # Tabs own popstate and ask the helper first.
    assert "if (overlayHistoryBack()) return;" in TABS
    # Choosing a destination replaces the overlay entry.
    assert "history.replaceState({ sangamTab: tabId }, '');" in TABS


def test_every_main_overlay_registers_for_back():
    wiring = {
        "js/features/sidebar/sidebar.js":
            "pushOverlayHistory(closeMobileSidebar)",
        "js/features/tabs/tabs.js":
            "pushOverlayHistory(closePickerForBack)",
        "js/features/models/models.js":
            "pushOverlayHistory(closeModelForBack)",
        "js/features/chat/chat.js":
            "pushOverlayHistory(closeComposerMore)",
        "js/features/auth/auth.js":
            "pushOverlayHistory(hideProfilePopup)",
        "js/features/notifications/notifications.js":
            "pushOverlayHistory(close)",
        "js/features/palette/palette.js":
            "pushOverlayHistory(closePalette)",
        "js/features/auth/welcome.js":
            "pushOverlayHistory(back)",
    }
    for rel, needle in wiring.items():
        assert needle in _read(rel), rel
    # Sources picker too, and sign-in's entry is spent on login.
    chat = _read("js/features/chat/chat.js")
    assert "pushOverlayHistory(closeNotebookSourcePicker)" in chat
    assert "sangam:auth-hidden" in _read("js/features/auth/auth.js")
    assert "sangam:auth-hidden" in _read("js/features/auth/welcome.js")


def test_composer_44px_wraps_at_340_for_everyone():
    block = CSS.split("/* 2. <=380px:", 1)[1].split("/* 3.", 1)[0]
    assert "@media (max-width:340px){" in block
    assert ".composer-controls:has(>[data-format-toggle])" \
        "{flex-wrap:wrap;}" in block
    assert "width:44px;min-width:44px;height:44px;min-height:44px;" \
        in block
    assert "width:40px" not in block
    # The later <=340px refinement must not re-shrink More either.
    assert ".composer-more-btn{\n    min-width:40px" not in CSS


def test_setup_trusts_boot_catalogue_and_single_flights():
    setup = _read("js/features/setup/setup.js")
    assert "function readyFromState()" in setup
    assert "getModelCatalogState() === 'loading'" in setup
    assert "_rechecking ??=" in setup


def test_lazy_reclaims_stay_off_first_load():
    app = _read("js/app.js")
    auth = _read("js/features/auth/auth.js")
    appearance = _read("js/features/settings/appearance.js")
    chat = _read("js/features/chat/chat.js")
    assert "from './features/settings/open.js'" not in app
    assert "import('./features/settings/open.js')" in app
    assert "from '../settings/open.js'" not in auth
    assert "import('../settings/open.js')" in auth
    assert "from '../../shared/artwork_core.js'" not in appearance
    assert "import('../../shared/artwork_core.js')" in appearance
    # Only a chosen scene/devotional background fetches artwork.
    assert "/^(scene|god)-/.test(bgId)" in appearance
    assert "from '../knowledge/project_sources.js'" not in chat
    assert "await import('../knowledge/project_sources.js')" in chat
