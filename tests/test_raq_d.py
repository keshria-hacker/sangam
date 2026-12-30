"""Round AQ lane D: create journeys — stale/download/draft honesty,
fresh variants of the RAP-D area.

Defects reproduced before fixing:
- Writing: the reader Copy named stale words inside the copied
  report, but its button feedback still said a plain "Copied"
  (RAP-D gave every other Copy "Copied — earlier words").
- Data: operations/data edited while a run was running were
  named on download/insert, but the finish line still said a
  plain "Analysis finished" over results for the earlier run.
- Motion: the job title was read after the render POST
  returned, so a title typed while it started named the
  download/chat for a scene it was not rendered from.
- Slides: delete-slide read `current` after the confirm, so a
  slide change while deciding deleted a different slide than
  the one the confirm named (block delete was fixed in RAP-D).
- Spreadsheet import: edits made while the import uploaded
  were discarded when the imported sheet opened (the discard
  confirm only ran before the upload), and a second import
  pick could race the first.
- Documents: edits made while saving stayed unsaved (dirty),
  but the toast said a plain "Saved as version N" — the
  earlier version was never named (poster/diagram saves do).
- Research: Reject plan was refused when an edited search was
  over 500 characters, with words telling the person to
  shorten it then approve — rejecting must always work.
- Poster/diagram downloads: a failed download's toast gave
  the reason but never said nothing was downloaded, unlike
  every neighbouring download; poster delete also read the
  poster id/title only after the confirm.

Rejected with reasons (checked, not defects):
- Design-studio HTML download while refine words are typed:
  un-run refinement is not part of the design; RAM-D already
  refuses while a run rewrites it.
- Motion Send-to-chat for an earlier scene: the stale note
  beside the video already says it sends that earlier video.
- Polish editing back to the checked words: the cleared
  suggestions stay cleared and the status says check again;
  nothing stale stands as current.
- Research/design exports re-checked whole (report sections,
  double-check, guide stale words already named).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_writing_reader_copy_feedback_names_earlier_words():
    writing = _read("js/features/create/writing_studio.js")
    copy = writing.split("data-ws-reader-copy]')")[1]
    part = copy.split("copyText(")[1].split("});")[0]
    assert "staleNow" in part


def test_data_finish_line_names_earlier_run():
    data = _read("js/features/create/data_analysis.js")
    poll = data.split("async function pollRunOnce()")[1].split(
        "function buildSpec")[0] if "function buildSpec" in data.split(
        "async function pollRunOnce()")[1] else data.split(
        "async function pollRunOnce()")[1][:4000]
    assert "results below are for the earlier" in poll
    finish = poll.split("statusEl.textContent = run.status")[1][:800]
    assert "runStale()" in finish and "Analysis finished" in finish


def test_motion_job_title_is_the_submitted_title():
    motion = _read("js/features/create/motion.js")
    render = motion.split("renderBtn.addEventListener('click'")[1].split(
        "sendChatBtn.addEventListener")[0]
    assert "submittedTitle" in render
    # The job (download/chat name) carries the submitted title,
    # not whatever the title box says when the POST returns.
    assert "title: submittedTitle" in render
    assert "title: titleInput.value.trim() }" not in render


def test_slide_delete_deletes_the_confirmed_slide():
    slides = _read("js/features/create/slide_editor.js")
    delete = slides.split("act === 'delete-slide'")[1].split(
        "act === 'add-text'")[0]
    assert delete.index("const doomedSlide = slide()") < \
        delete.index("showConfirmDialog")
    assert "deck.slides.indexOf(doomedSlide)" in delete
    assert "deck.slides.splice(current, 1)" not in delete


def test_sheet_import_keeps_edits_made_while_uploading():
    hub = _read("js/features/create/hub.js")
    imp = hub.split("onImport: async (file) => {")[1].split(
        "wrap.querySelector('#ceLang')")[0]
    # One import at a time, and the revision at pick time is
    # re-checked after the upload before anything is discarded.
    assert "importingSheet" in imp
    assert "importRevision" in imp
    after = imp.split("const data = await res.json();")[1]
    assert "revision !== importRevision" in after
    assert "kept" in after.split("openEditor")[0]


def test_document_save_names_earlier_version_when_edited():
    hub = _read("js/features/create/hub.js")
    save = hub.split("saveBtn.addEventListener('click'")[1].split(
        "wrap.querySelector('#ceDelete')")[0]
    assert "newer changes are not saved yet" in save
    assert "revision !== savedRevision" in save.split(
        "showToast({ type: 'success'")[0] or \
        "a.dirty" in save.split("showToast({ type: 'success'")[1][:400]


def test_research_reject_plan_never_blocked_by_long_edit():
    research = _read("js/features/knowledge/research.js")
    decide = research.split("const decide = async (decision) => {")[1].split(
        "approveBtn.addEventListener")[0]
    too_long = decide.split("const tooLong")[1].split(
        "const blank")[0]
    assert "decision === 'approve'" in too_long


def test_poster_diagram_download_failure_says_nothing_downloaded():
    poster = _read("js/features/design/poster-canvas.js")
    download = poster.split("async function download(kind)")[1].split(
        "[data-poster-png]")[0]
    assert "Nothing was downloaded" in download.split("catch")[1]
    diagrams = _read("js/features/create/diagrams.js")
    standalone = diagrams.split("async function exportStandalone")[1].split(
        "brandCreate.addEventListener")[0]
    assert "Nothing was downloaded" in standalone.split("catch")[1]


def test_poster_delete_captures_poster_before_confirm():
    poster = _read("js/features/design/poster-canvas.js")
    delete = poster.split("$('[data-poster-delete]').addEventListener")[1].split(
        "// ------------------------------------------------------------ export")[0]
    assert delete.index("const deletedId = artifactId") < \
        delete.index("showConfirmDialog")
    assert delete.index("const deletedTitle = title") < \
        delete.index("showConfirmDialog")
