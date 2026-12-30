"""P33-UI26 round-26 pins: unseen states tell the truth.

Surfaces rounds 16-25 had not carried: Workflows (describe/templates/
external graph server/app form/bundle/history/runs live refresh),
Library developer Tools, and Privacy data overview. Classes: duplicate
spend/submit, lost typed words (poll/reload re-render), fake-empty
partial loads, fake success, contradictory toggles, dead-end errors,
uncapped lists, unmarked cuts, validation without a field. Behaviour
is proven by the Chromium probe in the batch record; these pins stop
regression. All touched modules are lazy, so first-load holds.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_workflows_describe_and_bundle_fire_once_and_keep_words():
    s = _read("js/features/workflows/workflows.js")
    # "Draft it for me" spent on a model with no disable; the late
    # draft could replace words typed while waiting, and "Open draft"
    # could create the workflow twice / fail as an unhandled rejection.
    assert "describeBusy" in s
    assert "kept your newer description" in s
    assert "openDraftBusy" in s
    # Bundle import had no guard: picking twice imported twice.
    assert "bundleImportBusy" in s
    # Create/preview/bulk validation named no field.
    assert "nameInput.focus()" in s
    assert "definitionInput.focus()" in s


def test_workflows_external_and_app_form_are_honest():
    s = _read("js/features/workflows/workflows.js")
    # Connect success re-rendered the section and wiped the typed
    # prompt graph; connect/disconnect/submit could double-fire;
    # the 60-poll budget ending looked like a stuck "Job running.".
    assert "captureExternalDraft" in s
    assert "externalBusy" in s
    assert "Disconnect your graph server?" in s
    assert "still running on your server" in s
    assert "submitted, but Sangam could not check" in s
    # App form: unsequenced loads, dead-end error, whitespace required.
    assert "appFormSeq" in s
    assert "data-wf-app-retry" in s
    assert "is required." in s
    # Templates: dead-end error, uncapped list.
    assert "data-wf-templates-retry" in s
    assert "Showing the first" in s


def test_workflows_runs_poll_never_wipes_typed_words():
    s = _read("js/features/workflows/workflows.js")
    # The 3s live refresh re-rendered runs and wiped a human-input /
    # redirect answer being typed (and dropped focus).
    assert "captureRunDrafts" in s
    # Poll budget/error ended silently with a stale status.
    assert "Still running" in s
    assert "Could not check this run" in s
    # History restore / bundle / delete could double-fire.
    assert "historyBusy" in s
    assert "deleteBusy" in s


def test_library_tools_no_lost_words_or_contradictory_toggles():
    s = _read("js/features/library/tools.js")
    # Every toggle/import reloaded the whole panel, wiping the typed
    # program and import form; loads were unsequenced and one failed
    # half blanked the other (fake-empty).
    assert "captureToolsDrafts" in s
    assert "toolsLoadSeq" in s
    assert "allSettled" in s
    # Import could double-submit; empty spec named no field; a reload
    # failure after a real import reported "Import failed".
    assert "importBusy" in s
    assert "Paste a spec or give its URL first" in s
    assert "imported, but the list could not refresh" in s
    # Toggles stayed in the wrong state on failure; test/delete
    # could double-fire; whitespace program was sent as-is.
    assert "cb.checked = !cb.checked" in s
    assert "testBusy" in s
    assert "Write a program first" in s
    assert "Showing the first" in s


def test_privacy_partial_loads_and_archive_tell_the_truth():
    s = _read("js/features/settings/privacy.js")
    # One failed ledger call blanked catalogue/events/calibration
    # (fake-empty) with only the summary admitting anything.
    assert "allSettled" in s
    assert "Could not load the network-use list." in s
    assert "Could not load recent egress." in s
    assert "Could not load calibration." in s
    # Archive open failure was an unhandled rejection; refresh
    # buttons looked idle while loading.
    assert "Could not open that conversation." in s
    assert "refresh.disabled = true" in s
    # A bad expiry rendered "Expires Invalid Date".
    assert "Invalid Date" not in s
    assert "Number.isFinite(expires.getTime())" in s
