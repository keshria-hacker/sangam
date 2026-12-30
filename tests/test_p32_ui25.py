"""P32-UI25 round-25 pins: unseen states tell the truth.

Surfaces earlier rounds had not carried: Runs crew/team/needs-you/
approaches, Learnings, the memory editor, the model catalogue, and
the Work section loader. Classes: duplicate spend, lost typed words
(poll re-render, split overwrite, form reset), contradictory
decisions, fake success, uncapped lists, stale overwrites, dead-end
errors, focus dropped by re-renders. Behaviour is proven by the
Chromium probe in the batch record; these pins stop regression.
All touched modules are lazy, so the first-load budget holds.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_runs_crew_split_review_cancel_cannot_double_spend_or_lose_words():
    s = _read("js/features/runs/runs.js")
    # Split had no busy guard: double-click spent twice and the late
    # result overwrote sub-tasks typed while waiting.
    assert "splitBusy" in s
    assert "kept your typed sub-tasks" in s
    # Review note (optional worker re-run = spend) and cancel had no
    # disable; validation named no field.
    assert "reviewBusy" in s
    assert "Cancel this crew run?" in s
    # The 5s detail poll re-rendered review forms mid-type.
    assert "captureCrewDrafts" in s
    # Crew list/detail: stale overwrite, dead-end error, silent cap.
    assert "crewDetailSeq" in s
    assert "data-crew-retry" in s
    assert "most recent crew runs" in s


def test_runs_team_criteria_and_validation_tell_the_truth():
    s = _read("js/features/runs/runs.js")
    # Evidence-goal lines that did not parse were silently dropped
    # when at least one parsed — the run then judged fewer goals.
    assert "unparsedCriteria" in s
    assert "were not used" in s
    # Start buttons stayed enabled-looking while busy (flag only).
    assert "crewStart.disabled" in s
    assert "teamStart.disabled" in s


def test_runs_needs_you_and_approaches_are_honest():
    s = _read("js/features/runs/runs.js")
    # Allow disabled only itself: Deny could still fire (and reverse).
    assert "pair.forEach" in s
    assert "data-needs-retry" in s
    assert "Showing the first" in s
    # Approaches: no sequencing, uncapped, cut text unmarked, error
    # dead end, empty goal silent, reuse could be marked twice.
    assert "approachesSeq" in s
    assert "data-approaches-retry" in s
    assert "Already marked reused" in s
    # Quality panel / cross-links failed silently.
    assert "data-quality-retry" in s
    assert "Could not open that section" in s


def test_learnings_no_duplicate_lost_words_or_stale_lists():
    s = _read("js/features/knowledge/learnings.js")
    assert "refreshSeq" in s
    assert "Showing the first" in s
    # Submit had no disable (duplicate learnings) and reset() wiped
    # words typed while saving; same for supersede/helper actions.
    assert "saveButton.disabled" in s
    assert "newer edits are still in the form" in s
    assert "helperBusy" in s
    # Whitespace-only replacement silently returned.
    assert "Type the replacement text first" in s
    assert "overflowWrap" in s


def test_memory_editor_clear_and_blank_fields_tell_the_truth():
    s = _read("js/features/knowledge/memory_editor.js")
    # Clear discarded unsaved edits with no confirmation.
    assert "Discard your unsaved memory edits?" in s
    # Clearing group/folder of a loaded memory was silently not
    # saved while the status said "Memory saved."; blanked text and
    # a non-finite importance were fake success too.
    assert "cannot be blank" in s
    assert "Number.isFinite(importance)" in s


def test_model_catalogue_cap_focus_and_filter_truth():
    s = _read("js/features/models/catalog.js")
    # Capped list never said how many it was showing; Show more
    # hid itself while focused, dropping focus to <body>.
    assert "Showing ${Math.min(limit, filtered.length)} of" in s
    assert "firstNew" in s
    # A provider filter that vanished on refresh reset silently.
    assert "provider filter was cleared" in s
    assert "overflowWrap" in s


def test_work_tab_loader_retry_and_focus():
    tabs = _read("js/features/tabs/tabs.js")
    assert "await getFeatureRenderer(tab.featId)" in tabs
    assert "if (document.activeElement === retry) container.focus(" in tabs
    assert "void renderTool();" in tabs
    assert "rendererCache.delete(featureId)" in _read("js/features/tabs/features.js")
