"""Round AP lane D: create journeys — stale/download/draft honesty,
fresh variants of the RAO-D area.

Defects reproduced before fixing:
- Writing: a polish check that found nothing left "No issues
  found" standing over newer edits (only a check *with*
  suggestions was cleared), and Copy on the rewrite/citation/
  comments/cleaned results copied the earlier words with a plain
  "Copied" — only the reader Copy named them earlier.
- Data: editing operations back to the run's own operations left
  "results are for the earlier operations" standing (a false
  stale word), and editing the CSV/name after a run never said
  the results below are the earlier run (operations edits did).
- Motion: the rendered-scene snapshot was taken after the render
  POST returned, so edits made while it started were folded into
  the snapshot and never named earlier; adding/removing a
  storyboard step (not typing in one) also skipped the
  earlier-scene note beside the shown video.
- Diagrams: a name typed while saving was not counted as newer,
  so the save toast said plain "saved" and the kept draft
  (holding that newer name) was forgotten — the name vanished
  on reload.
- Poster: deleting then undoing after editing the page marked
  those unsaved edits as saved (savedJson was re-pointed at the
  current page, not the restored one); a title-only change
  while downloading was named "earlier poster", never the
  earlier title the file actually carries.
- Research: plan edits that could not be kept on this device
  (storage full/unavailable) were silent, unlike poster/motion
  drafts; re-running the double-check left the earlier verdicts
  standing unlabelled while the new check ran.
- Media studio: generation words edited *after* the result
  landed never gained the earlier-words note (only edits during
  the minutes it ran were named at landing).
- Slides: a picture/artwork finishing loading onto a slide that
  had since filled to 100 blocks pushed past the cap in
  silence; block delete read the owning slide only after the
  confirm, so a slide change meanwhile deleted nothing yet
  said "Block deleted" (and Undo inserted a copy elsewhere).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_writing_polish_clean_result_and_stale_copies_named():
    writing = _read("js/features/create/writing_studio.js")
    # A clean check is a result too: editing afterwards clears
    # its word, not only a check with suggestions.
    polish_input = writing.split(
        "$('[data-ws-polish-input]').addEventListener('input', () => {"
    )[1].split("const polishKey")[0]
    assert "checkedText && polishSuggestions" not in polish_input
    assert "earlier words" in polish_input
    # Copy buttons name stale words in their feedback, like the
    # reader Copy already does in the copied text.
    assert "Copied — earlier words" in writing
    for marker in ("$('[data-ws-purge-copy]').addEventListener",
                   "querySelector('[data-ws-rewrite-copy]')",
                   "querySelector('[data-ws-cite-copy]')",
                   "querySelector('[data-ws-comments-copy]')"):
        part = writing.split(marker)[1]
        assert "Watcher" in part.split("});")[0] or \
            "stale" in part.split("});")[0].lower(), marker


def test_data_edit_back_clears_and_csv_edit_names_earlier_run():
    data = _read("js/features/create/data_analysis.js")
    ops = data.split("opsEl.addEventListener('input'")[1].split(
        "opsEl.addEventListener('change'")[0]
    # Editing back to the run's operations clears the word.
    assert "runStale()" in ops
    assert "match the results" in ops
    csv = data.split("['#daCsv', '#daName']")[1].split(
        "// Editing operations")[0]
    assert "results below are for the earlier" in csv
    assert "resultsShown" in csv


def test_motion_snapshot_before_post_and_step_add_remove_stale():
    motion = _read("js/features/create/motion.js")
    render = motion.split("renderBtn.addEventListener('click'")[1].split(
        "sendChatBtn.addEventListener")[0]
    # Snapshot before the POST, so edits while it starts count.
    assert render.index("submittedScene = sceneSnapshot()") < \
        render.index("apiPost('/media-jobs'")
    # Adding/removing a step names the earlier scene too.
    on_steps = motion.split("const onSteps = (next) => {")[1].split(
        "stepsBox.addEventListener")[0]
    assert "syncStaleNote()" in on_steps
    add = motion.split("[data-motion-add-step]")[1].split(
        "renderBtn.addEventListener")[0]
    assert "syncStaleNote()" in add


def test_diagram_name_typed_while_saving_is_kept_and_named():
    diagrams = _read("js/features/create/diagrams.js")
    save = diagrams.split("async function saveDiagram")[1].split(
        "[data-diag-save]")[0]
    assert "nameInput.value !== typedName" in save
    assert "earlier name" in save
    # The kept draft is forgotten only when nothing is newer,
    # name included.
    assert "else forgetFormDraft(bodyEl)" in save


def test_poster_delete_undo_and_title_only_download_honest():
    poster = _read("js/features/design/poster-canvas.js")
    delete = poster.split("$('[data-poster-delete]').addEventListener")[1].split(
        "// ------------------------------------------------------------ export")[0]
    assert "deletedJson" in delete
    assert "savedJson = deletedJson" in delete
    assert "savedJson = designJson()" not in delete
    download = poster.split("async function download(kind)")[1].split(
        "[data-poster-png]")[0]
    assert "earlier title" in download
    assert "titleChanged" in download


def test_research_plan_draft_keep_failure_and_check_rerun_named():
    research = _read("js/features/knowledge/research.js")
    sync = research.split("const syncLabel = () => {")[1].split(
        "card.addEventListener('input', syncLabel)")[0]
    assert "planKept" in sync
    assert "could not be kept on this device" in sync
    check = research.split("check.addEventListener('click'")[1].split(
        "results.append(check)")[0]
    assert "earlier check" in check


def test_studio_generation_edited_after_landing_named():
    studio = _read("js/features/media/studio.js")
    gen = studio.split("select('#genCreate').addEventListener")[1]
    assert "genResultDraft" in gen
    assert "data-gen-stale-note" in studio
    # The note is refreshed on later edits, not only at landing.
    sync = studio.split("const syncGenStaleNote")[1].split(
        "select('#genKind')")[0]
    assert "readGenDraft() !== genResultDraft" in sync
    assert "earlier" in sync


def test_slide_picture_full_slide_and_block_delete_owner():
    slides = _read("js/features/create/slide_editor.js")
    for marker in ("async function addArtwork",
                   "querySelector('[data-picture-file]').addEventListener"):
        part = slides.split(marker)[1]
        landing = part.split("target.blocks.push(block)")[0]
        assert "target.blocks.length >= 100" in landing, marker
        assert "not added" in landing, marker
    delete = slides.split("act === 'delete'")[1]
    # Owner captured before the confirm, not read after it.
    assert delete.index("const ownerSlide = slide()") < \
        delete.index("showConfirmDialog")
