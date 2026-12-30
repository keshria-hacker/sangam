"""Round AT lane D: create journeys — formerly blocked RAI-D/RAR-D
scopes integrated fresh on the RAS seam (owner approved 2026-12-28).

Defects reproduced before fixing (fresh variants, not repeats):
- Writing: an empty rewrite / comment-rewrite from the model showed
  a blank result with a Copy button that copied nothing and said a
  plain "Copied".
- Data: Insert-into-document minted no idempotency key, so a lost
  response retried into a second document (sheet import, RAS-D,
  already keeps its key).
- Motion: a history pick with no stored title read the title box
  after the fetch, so a title typed while it loaded named the
  download for a render it was not rendered from.
- Diagram: the type chooser loaded its catalogue and confirmed
  without the snapshot its chip twin (RAS judge) takes, so edits
  made while loading/deciding were discarded; Copy cleared the
  saved search and re-pointed the pick after the copy, wiping a
  search/pick made while copying.
- Poster: Delete/New/Open set the one-operation guard only after
  the discard confirm, so a double-click opened two confirms
  (media/document deletes, RAS-D, guard before it); the first
  save created the poster with no idempotency key, so a lost
  response retried into a copy.
- Research: refreshing past research reset the pick to "Choose a
  job", losing a pick made while it refreshed (poster RAS-D twin);
  the saved report document was created with no idempotency key.
- Media: result/picture downloads carried no filename, so they
  landed under the server path name beside the title on the card
  (motion/poster/research downloads carry the person's title).
- Podcast: Create/Generate read their words after the discard
  confirm, so edits made while deciding joined unnamed or were
  discarded with the earlier script; the rendered-audio download
  landed in silence, unlike neighbouring downloads.
- Slides: delete-slide/delete-block confirms had no double-click
  guard, so two confirms opened for one delete.
- Document: the source-file export downloaded an empty file with
  an "Exported" success (format exports refuse empty plainly).
- Sheet: the local CSV import committed an empty file over the
  sheet in silence (the hosted import refuses empty plainly).

Rejected with reasons (checked, not defects):
- Research Word/PDF export: apiFetch throws on an error reply, so
  no error body is ever saved as the file; empty is refused too.
- Media provider key: password-typed, excluded from the kept
  draft, cleared once the job starts (RAS-D reject, re-checked).
- Diagram source/SVG export and podcast/media blob downloads are
  synchronous local files; a second deliberate click is a second
  download, not a raced duplicate.
- Sheet/document/slides exports: the backend refuses empty
  content and names dropped notes/links/sheets in the export
  note (probed every format); sources/notes ride whole.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_writing_empty_result_refused_plainly():
    writing = _read("js/features/create/writing_studio.js")
    rewrite = writing.split("[data-ws-rewrite-run]")[1].split(
        "[data-ws-cite-run]")[0]
    assert "rewritten_text" in rewrite
    assert "came back empty" in rewrite
    assert rewrite.index("came back empty") < rewrite.index(
        "data-ws-rewrite-copy")
    comments = writing.split("[data-ws-comments-run]")[1].split(
        "Writing polish")[0]
    assert "came back empty" in comments
    assert comments.index("came back empty") < comments.index(
        "data-ws-comments-copy")


def test_data_insert_document_keeps_one_intent():
    data = _read("js/features/create/data_analysis.js")
    insert = data.split("insertBtn.addEventListener")[1].split(
        "async function pollRun")[0]
    assert "pendingInsertKey" in insert
    assert "idempotency_key: pendingInsertKey" in insert
    # Cleared only once the document is known to exist.
    assert insert.index("artifact?.id") < insert.index(
        "pendingInsertKey = null")


def test_motion_history_pick_title_captured_before_fetch():
    motion = _read("js/features/create/motion.js")
    show = motion.split("const showJob = async (job)")[1].split(
        "const refreshHistory")[0]
    assert show.index("const pickedTitle") < show.index("apiGet")
    assert "job.title || titleInput.value" not in show.split(
        "renderResult")[1]


def test_diagram_type_chooser_keeps_edits_made_while_deciding():
    diagrams = _read("js/features/create/diagrams.js")
    chooser = diagrams.split("sel.addEventListener('change'")[1].split(
        "Type chooser could not be loaded")[0]
    assert chooser.index("const before = editor.value") < chooser.index(
        "loadCatalogue")
    assert "changed while you were deciding" in chooser
    assert "sel.value = currentChipId" in chooser


def test_diagram_copy_keeps_newer_search_and_pick():
    diagrams = _read("js/features/create/diagrams.js")
    copy = diagrams.split("querySelector('[data-diag-copy]')")[1].split(
        "function replaceSource")[0]
    # Search/pick as they stand when the copy lands win.
    assert "savedSearch.value === ''" in copy
    assert "savedSel.value === id" in copy


def test_poster_confirms_guarded_before_they_open():
    poster = _read("js/features/design/poster-canvas.js")
    for marker in ("[data-poster-open]", "[data-poster-new]",
                   "[data-poster-delete]"):
        part = poster.split(f"$('{marker}').addEventListener")[1]
        guard = part.index("setOpBusy(true)")
        confirm = min(
            i for i in (part.find("confirmDiscard"),
                        part.find("showConfirmDialog")) if i >= 0)
        assert guard < confirm, marker


def test_poster_first_save_keeps_one_intent():
    poster = _read("js/features/design/poster-canvas.js")
    save = poster.split("$('[data-poster-save]').addEventListener")[1].split(
        "$('[data-poster-open]').addEventListener")[0]
    assert save.count("idempotency_key: saveIntentKey") >= 2
    assert "saveIntentKey = null" in save.split(
        "apiPost('/artifacts'")[1]


def test_research_refresh_keeps_newer_pick():
    research = _read("js/features/knowledge/research.js")
    load = research.split("async function loadJobs")[1].split(
        "jobsRetry.addEventListener")[0]
    assert load.index("const chosenBefore = jobs.value") > load.index(
        "apiGet")
    assert "chosenBefore" in load.split("replaceChildren")[1]


def test_research_saved_document_keeps_one_intent():
    research = _read("js/features/knowledge/research.js")
    export = research.split("const makeButton")[1].split(
        "makeButton('Download report (Markdown)'")[0]
    assert "pendingSaveKey" in export
    assert "idempotency_key: pendingSaveKey" in export


def test_media_downloads_carry_the_card_title():
    media = _read("js/features/media/media.js")
    assert "downloadName" in media
    result = media.split("Download result</a>")[0].rsplit(
        "media-download-link", 1)[1]
    assert "download=" in result and "downloadName" in result
    picture = media.split("Download picture</a>")[0].rsplit(
        "media-download-link", 1)[1]
    assert "download=" in picture and "downloadName" in picture


def test_podcast_create_generate_snapshot_before_confirm():
    podcast = _read("js/features/polish/polish.js")
    create = podcast.split("[data-pod-create]")[1].split(
        "[data-pod-generate]")[0]
    assert create.index("const payload") < create.index(
        "confirmDiscardScript")
    assert "changed while you were deciding" in create
    generate = podcast.split("[data-pod-generate]")[1].split(
        "[data-pod-save-script]")[0]
    assert generate.index("const submittedScript") < generate.index(
        "confirmDiscardScript")
    assert "changed while you were deciding" in generate


def test_podcast_render_download_named():
    podcast = _read("js/features/polish/polish.js")
    render = podcast.split("[data-pod-render]")[1]
    assert "Downloaded ${base}.${format}" in render
    assert "earlier" in render.split("Downloaded ${base}")[1][:700]  # RAU-D widened: bed/format picks named too


def test_slides_delete_confirms_guarded():
    slides = _read("js/features/create/slide_editor.js")
    assert "deleteConfirmOpen" in slides
    slide_part = slides.split("act === 'delete-slide'")[1].split(
        "add-text")[0]
    assert slide_part.index("deleteConfirmOpen") < slide_part.index(
        "showConfirmDialog")
    block_part = slides.split("act === 'delete'")[1].split(
        "reset-crop")[0]
    assert block_part.index("deleteConfirmOpen") < block_part.index(
        "showConfirmDialog")


def test_document_source_export_refuses_empty():
    hub = _read("js/features/create/hub.js")
    source = hub.split(
        "querySelector('[data-export-source]')?.addEventListener")[1].split(
        "querySelectorAll('[data-export]')")[0]
    assert "nothing was downloaded" in source
    assert source.index("exportedContent.trim()") < source.index(
        "downloadText")


def test_sheet_local_import_refuses_empty():
    sheet = _read("js/features/create/spreadsheet.js")
    imp = sheet.split("'.sheet-import'")[1]
    assert "file.size === 0" in imp
    assert "empty" in imp.split("file.size === 0")[1][:300]
    assert imp.index("file.size === 0") < imp.index("parseWorkbook")
