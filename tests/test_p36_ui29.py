"""P36-UI29 round-29 pins: Create tools tell the truth.

Surfaces: Design studio, Writing studio, Data analysis (not carried
by rounds 21-28). Classes: typed words overwritten by examples/file
picks, stale results presented as current after edits during/after
an async run, duplicate submits, confirmation carried to edited
operations, a run racing a second run/load, poll failure as a dead
end, validation without a field, focus dropped on re-render.
Behaviour is proven by the Chromium probe in the batch record;
these pins stop regression. All three modules are lazy, so
first-load holds.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_design_words_not_overwritten_and_guide_stale_export_blocked():
    s = _read("js/features/design/design-studio.js")
    # Example buttons and guide file pick replaced typed words silently.
    assert "Replace the brief you typed?" in s
    assert "Replace the design guide you typed?" in s
    # Words typed while the confirm dialog was open were then wiped.
    assert "changed while you were deciding" in s
    # Export downloaded the earlier saved guide as if it were current.
    assert "savedGuideText" in s
    assert "Save the guide again before downloading" in s
    # Guide check/save/export guarded invisibly; buttons stayed live.
    assert "syncGuideBusy" in s
    # New prompted to discard the guide, then kept it (contradiction).
    assert "Your design guide stays" in s
    # A failed run left the old preview presented as the new design.
    assert "still shows the previous design" in s


def test_writing_duplicate_submit_and_stale_results():
    s = _read("js/features/create/writing_studio.js")
    # Reader pass, clean, citation and polish had no busy guard.
    assert "readerBusy" in s
    assert "purgeBusy" in s
    assert "citeBusy" in s
    assert "polishBusy" in s
    # Results for earlier words were presented as current.
    assert "earlier words" in s
    # Editing the draft after a polish check left stale offsets live.
    assert "checkedText" in s
    assert "Draft changed" in s
    # Accept overwrote words typed while the fix was applying.
    assert "newer words were kept" in s
    # Citation year range was in the markup but never enforced.
    assert "between 1000 and 2100" in s


def test_data_run_races_stale_dataset_and_poll_retry():
    s = _read("js/features/create/data_analysis.js")
    # Editing the CSV after load ran the old dataset as if current.
    assert "loadedCsv" in s
    assert "Load the dataset again before running" in s
    # Run re-enabled while polling, so a second run raced the first.
    assert "runActive" in s
    # Confirmation for a large run carried to operations edited after.
    assert "pendingRun" in s
    assert "changed since the confirmation" in s
    # One poll failure stopped checking forever, with jargon.
    assert "data-da-poll-retry" in s
    assert "Could not poll" not in s
    # Silent drops: claim/fill values with no column vanished.
    assert "Pick the column to check" in s
    assert "Pick the column to fill" in s
    # Insert could be re-created enabled by the next poll re-render.
    assert "insertedRunId" in s
