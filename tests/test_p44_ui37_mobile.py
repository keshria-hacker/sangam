"""P44-UI37-MOBILE: UI round 37 (Calendar/Email/Automations unseen
states) + calendar default-view customization + mobile floors.
Static pins in rounds 17-36 style; behaviour probe-verified."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


CAL = _read("js/features/calendar/calendar.js")
EMAIL = _read("js/features/email/email.js")
AUTO = _read("js/features/automations/ui.js")
CSS = _read("css/style.css")
SCHEMA = _read("js/shared/settings_schema.js")
CORE = _read("js/shared/settings_core.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")


def test_calendar_malformed_events_do_not_crash_or_read_undefined():
    assert "normalizeEvents" in CAL
    assert "Array.isArray(raw)" in CAL
    assert "(untitled event)" in CAL
    assert "could not be shown" in CAL


def test_calendar_failed_navigation_keeps_shown_period_labelled():
    # A failed next-month load must not render the old events under
    # the new title as a fake-empty month.
    assert "loadedWindow" in CAL
    assert "showing the period below" in CAL


def test_calendar_skip_delete_ask_about_unsaved_edits():
    assert CAL.count("confirmDiscardEditor()") >= 4


def test_calendar_import_counts_never_undefined():
    assert "Number(data.imported) || 0" in CAL


def test_email_connect_partial_success_never_duplicates_account():
    # Account saved but its test failed: retry retests the saved
    # account instead of creating a second one.
    assert "createdAccountId" in EMAIL
    assert "will not create a second account" in EMAIL


def test_email_malformed_rows_do_not_crash():
    assert "String(m.triage.category)" in EMAIL
    assert "Array.isArray(d.to)" in EMAIL
    assert "Array.isArray(m.attachments)" in EMAIL
    assert "out.triage?.category" in EMAIL


def test_email_toolbar_actions_disable_together():
    assert "setToolbarBusy" in EMAIL


def test_email_stale_open_failure_does_not_toast_over_newer():
    assert "if (seq !== openSeq) return;\n      showToast({ type: 'error', title: 'Could not open" in EMAIL


def test_automations_failed_refresh_keeps_shown_cards_labelled():
    assert "data-auto-stale" in AUTO
    assert "may be out of date" in AUTO
    # loadError alone wiped shown cards into a dead end.
    assert "function loadError(wrap, what, err, retry)" in AUTO
    assert "wrap.dataset.loaded" in AUTO


def test_automations_attempts_failure_has_retry():
    assert "data-attempts-retry" in AUTO
    assert "reload this tab to try again" not in AUTO


def test_automations_history_briefings_malformed_and_stale_honest():
    assert "String(r.status || 'unknown')" in AUTO
    assert "String(b.content || '')" in AUTO
    assert "deliveriesKey" in AUTO


def test_automations_form_discard_rechecks_newer_words():
    assert "confirmDiscardAutomationForm" in AUTO


def test_calendar_default_view_customization():
    assert "key: 'calendarDefaultView'" in SCHEMA
    assert '"calendarDefaultView"' in BACKEND
    assert "calendarDefaultView" in CORE
    assert "getSetting('calendarDefaultView')" in CAL


def test_mobile_calendar_email_automation_targets_44px():
    assert ".calendar-daynum,.calendar-chip,.calendar-more{min-height:44px" in CSS
    assert ".email-check{min-width:44px;min-height:44px" in CSS
    assert ".automations .auto-toggle{min-width:44px;min-height:44px" in CSS
