"""P31-UI24 round-24 pins: unseen states tell the truth.

Surfaces earlier rounds had not carried: Home + Doctor, the
notifications panel, the Inspector, Usage analytics, Shortcuts
settings, and Setup presets. Classes: fake-empty offline loads,
dead-end errors, stale responses overwriting newer ones, focus
dropped by re-renders, uncapped lists, duplicate downloads,
capture-mode keyboard hijack, and jargon/wrong fix commands.
Behaviour is proven by the Chromium probe in the batch record;
these pins stop regression. All touched modules are lazy, so the
first-load budget holds.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_home_offline_is_not_fake_empty_and_loads_do_not_block_each_other():
    s = _read("js/features/home/home.js")
    # A failed chats load said "Nothing yet"; a failed providers load
    # silently implied a model was connected; suggestions vanished.
    assert "data-home-recent-retry" in s
    assert "Could not load your recent chats" in s
    assert "Could not check whether a model is connected" in s
    assert "data-home-suggestions-retry" in s
    # Sequential awaits: one slow leg blocked every section below it.
    assert "Promise.allSettled" in s
    # Dismissing a suggestion dropped keyboard focus to <body>, and
    # the list was uncapped with no showing-note.
    assert "nextDismiss" in s
    assert "Showing the first" in s
    # Invalid/future timestamps rendered "NaNd ago" / negative ages.
    assert "Number.isFinite(ts)" in s


def test_doctor_is_honest_and_recheckable():
    s = _read("js/features/home/home.js")
    # Hardcoded paths from another machine, an always-warning disk
    # check, and no way to re-run after fixing anything.
    assert "~/workspace/projects/sangam" not in s
    assert "data-doctor-recheck" in s
    assert "Not checked here." in s  # P51B89-C: plainer
    # A server check with no detail rendered the word "undefined".
    assert "c.detail ||" in s


def test_notifications_stale_focus_and_retry():
    s = _read("js/features/notifications/notifications.js")
    # Reopening showed the old list as current while loading, a slow
    # earlier load could overwrite a newer one, and a failure left
    # the stale list with no retry.
    assert "loadSeq" in s
    assert "data-notifications-retry" in s
    assert "aria-busy" in s
    # Mark-read removed the focused button and dropped focus.
    assert "nextMark" in s
    # Cross-link import failures were unhandled rejections after the
    # panel had already closed.
    assert "Could not open briefing deliveries" in s
    assert "Could not open push notification settings" in s
    # Long unbroken titles/bodies could overflow the 320px panel.
    assert "overflowWrap" in s


def test_inspector_no_model_dead_ends_and_caps():
    s = _read("js/features/inspector/inspector.js")
    # No model selected rendered a blank overview (no-provider state).
    assert "No model selected yet" in s
    # Live-runs failure was a dead end; a slow earlier load could
    # overwrite a newer open.
    assert "data-insp-runs-retry" in s
    assert "liveRunsSeq" in s
    # Proof ledger failed silently and export double-clicks
    # downloaded twice with unhandled rejections on failure.
    assert "Could not load the proof ledger" in s
    assert "button.disabled = true" in s
    # Tool calls / citations / artifacts / jobs were uncapped.
    assert "Showing the first" in s
    # The 300-character preview never said it was cut.
    assert "Preview cut" in s


def test_analytics_disabled_error_and_long_lists():
    s = _read("js/features/analytics/analytics.js")
    # Disabled was a dead end with no route to turn it on; a failed
    # load had no in-place retry; arena failure likewise.
    assert "data-analytics-enable" in s
    assert "data-analytics-retry" in s
    assert "data-arena-retry" in s
    # Leaderboard / by-type / top-models were uncapped, the arena
    # table had no scroll region (mobile overflow), and a missing
    # win_rate rendered NaN%.
    assert "Showing the first" in s
    assert s.count("analytics-table-scroll") >= 3
    assert "Number.isFinite(r.win_rate)" in s


def test_shortcuts_capture_and_focus():
    s = _read("js/features/settings/shortcuts.js")
    # Save/reset/cancel re-rendered the rows and dropped focus.
    assert "restoreFocus" in s
    # Capture stayed armed after clicking elsewhere, hijacking the
    # next keypress anywhere; starting a second capture left the
    # first button reading "Press keys…".
    assert "onCapturePointer" in s
    assert "aria-pressed" in s
    # Reset-all wiped every custom binding with no confirmation.
    assert "showConfirmDialog" in s


def test_setup_presets_retry_empty_and_focus():
    s = _read("js/features/setup-presets/setup_presets.js")
    # Load failure was a dead end; zero presets rendered a blank grid.
    assert "data-presets-retry" in s
    assert "No setup presets are available" in s
    # Apply/undo re-rendered the whole grid and dropped focus; the
    # preview result was never announced or focused.
    assert "restorePresetFocus" in s
    assert 'role="status"' in s
    # Busy state was aria-only; write controls now truly disable.
    assert "presetBusyDisabled" in s
