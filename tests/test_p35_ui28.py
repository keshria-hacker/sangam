"""P35-UI28 round-28 pins: canvas editors tell the truth.

Surfaces: poster canvas, slide editor, diagrams (the canvas-editor
deep round left over from rounds 26-27). Classes: fake-saved edits
made while a save was in flight, contradictory sibling buttons
racing one artifact, words lost to a layout change / silent table
truncation / an async picture landing on the wrong slide, a
download marking a diagram saved, stale preview exported as
current, dead-end load errors, backend caps discovered only at
save time, validation without a field, focus dropped on re-render.
Behaviour is proven by the Chromium probe in the batch record;
these pins stop regression. All three modules are lazy, so
first-load holds.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_poster_operations_fire_once_and_save_snapshot_is_exact():
    s = _read("js/features/design/poster-canvas.js")
    # Save/Open/New/Delete/Downloads each guarded only themselves, so
    # Open during Save let the late save re-point artifactId at the
    # old poster while the new one was on screen.
    assert "opBusy" in s
    # A title typed while saving was marked saved though the server
    # received the earlier title.
    assert "savedTitle = snapshotTitle" in s
    assert "newer changes are not saved yet" in s
    # Opening fetched, then replaced words typed during the fetch.
    assert "changed while that poster was opening" in s
    # A corrupt saved design crashed renderAll over the live page.
    assert "isUsableDesign" in s
    # Saved-list load failure was a dead end; the 50 cap was silent.
    assert "data-poster-open-retry" in s
    assert "newest 50" in s


def test_poster_validation_caps_and_focus():
    s = _read("js/features/design/poster-canvas.js")
    # Custom size was toast-only and accepted fractions; exact
    # position accepted 0/blank and made the layer vanish.
    assert "markInvalid" in s
    assert "whole numbers" in s
    # Backend holds at most 100 layers; the editor found out at save.
    assert "at most 100 layers" in s
    # Moving the front layer forward pushed a no-op undo entry.
    assert "already at the front" in s
    # Re-render dropped keyboard focus from layer/property buttons.
    assert "restoreButtonFocus" in s
    # An upload finishing after a layout change landed on the new page.
    assert "designEpoch" in s
    assert "not added to this poster" in s


def test_slides_layout_and_table_keep_words():
    s = _read("js/features/create/slide_editor.js")
    # Changing layout silently dropped every text block past the
    # second, and every shape.
    assert "kept your other blocks" in s
    assert "texts.slice(2)" in s
    # Table edit silently truncated past 12 rows / 8 cells / 200
    # chars, and clearing a table resurrected the old words.
    assert "nothing was cut off" in s
    assert ".slice(0, 12)" not in s
    # Escape committed the edit instead of cancelling it.
    assert "cancelled" in s
    # Delete slide/block had no undo and no confirmation.
    assert "showConfirmDialog" in s
    # Backend caps (200 slides / 100 blocks) found only at save.
    assert "at most 200 slides" in s
    assert "at most 100 blocks" in s


def test_slides_async_picture_lands_where_asked():
    s = _read("js/features/create/slide_editor.js")
    # Artwork/picture loads added to whichever slide was current
    # when they finished; double-clicks added twice; Present could
    # stack two overlays.
    assert "targetSlideId" in s
    assert "pictureBusy" in s
    assert "presenting" in s
    assert "That slide is gone" in s


def test_diagrams_save_snapshot_and_download_honesty():
    s = _read("js/features/create/diagrams.js")
    # Edits during save were marked saved; the name field was
    # overwritten with the submitted name.
    assert "savedSource = snapshot" in s
    assert "newer changes are not saved yet" in s
    # Save / Save-as-new / Open / Copy raced each other.
    assert "opBusy" in s
    # Downloading the source marked the diagram saved in Sangam.
    assert "not saved in Sangam yet" in s
    export_src = s.split("data-diag-export-source")[1].split("});")[0]
    assert "savedSource = editor.value" not in export_src
    # SVG/PNG export shipped the stale preview as the current diagram.
    assert "previewSource" in s
    assert "preview has not caught up" in s


def test_diagrams_dead_ends_and_import_races():
    s = _read("js/features/create/diagrams.js")
    # Catalogue / type chooser / saved list failures had no retry.
    assert "data-diag-catalogue-retry" in s
    assert "data-diag-saved-retry" in s
    # Paste import replaced words typed while it ran.
    assert "changed while importing" in s
    # Adding the same box/arrow twice duplicated lines silently.
    assert "already in the diagram" in s
