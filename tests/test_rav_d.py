"""Round AV lane D: create journeys — fresh variants beyond AU.

Defects reproduced before fixing:
- Writing: a polish fix (one or all) whose reply carried no
  text replaced the whole draft with that empty text and
  said "Applied" (empty rewrite/citation twins, RAT/RAU-D).
- Guarded downloads: a 200 HTML/JSON error page (ended
  sign-in behind a proxy) still saved under the file name
  from diagram standalone, document format, tracked-Word,
  research Word/PDF and poster exports, became the podcast
  player/download, and became the studio generated
  video/music player/download. RAU-D/judge closed the
  guarded-link, data and downloads.js exports only.
- Double confirms: document Back-to-list, leaving Documents
  for another Create tab, switching past research with plan
  edits, and phone Back on the research plan each opened a
  second discard confirm on a double press; switching past
  research also discarded plan words typed while deciding,
  unnamed.
- Keys never stored: a kept service address stripped
  ?api_key=/?token= (RAU-D) but kept client_secret,
  refresh_token, id_token, session and private-key parts.
- Sheet print named other sheets/cell notes (RAU-D) but
  silently left out hidden/filter-hidden rows and columns
  and every cell outside the saved print areas.
- Document print of an earlier viewed version carried no
  word that it was not the current version (the format
  export beside it names the version).

Rejected with reasons (checked, not defects):
- Create-from-blank/template and Use-reviewed-text: the
  one-operation/button guard is set before their confirms.
- Document page size/margin picks that cannot be kept:
  picks, not words; they reset to A4/Normal beside the kept
  draft, nothing typed is lost.
- Media/studio provider key: password-typed, out of the
  kept draft, cleared once the job starts (re-checked).
- HTML/JSON document exports are real formats, so an
  HTML/JSON reply is the file itself there, not an error.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_writing_polish_empty_reply_never_wipes_draft():
    writing = _read("js/features/create/writing_studio.js")
    one = writing.split("async function polishAccept(id)")[1].split(
        "function polishReject")[0]
    assert "came back empty" in one
    assert one.index("came back empty") < one.index(
        "value = data.text")
    every = writing.split("async function polishAcceptAll()")[1]
    assert "came back empty" in every
    assert every.index("came back empty") < every.index(
        "value = data.text")


def test_create_exports_never_save_error_pages():
    diagrams = _read("js/features/create/diagrams.js")
    part = diagrams.split("async function exportStandalone")[1].split(
        "brandCreate.addEventListener")[0]
    assert "error page" in part
    assert part.index("error page") < part.index("download(exportedName")
    hub = _read("js/features/create/hub.js")
    part = hub.split("exportMenu?.querySelectorAll('[data-export]')")[1]
    part = part.split("[data-doc-print]")[0]
    assert "error page" in part
    assert part.index("error page") < part.index("link.click()")
    # HTML/JSON are real export formats there, not errors.
    assert "'html'" in part and "'json'" in part
    revision = _read("js/features/create/revision_diff.js")
    part = revision.split("[data-review-word]")[1]
    assert "error page" in part
    assert part.index("error page") < part.index("link.click()")
    research = _read("js/features/knowledge/research.js")
    part = research.split("const makeButton")[1].split(
        "makeButton('Download report (Markdown)'")[0]
    assert "error page" in part
    assert part.index("error page") < part.index("downloadBlob(blob, name)")
    poster = _read("js/features/design/poster-canvas.js")
    part = poster.split("async function download(kind)")[1].split(
        "[data-poster-png]').addEventListener")[0]
    assert "error page" in part
    assert part.index("error page") < part.index("downloadBlob(blob, name)")


def test_podcast_and_studio_never_play_error_pages():
    podcast = _read("js/features/polish/polish.js")
    part = podcast.split("[data-pod-render]")[1]
    assert "error page" in part
    assert part.index("error page") < part.index("createObjectURL")
    studio = _read("js/features/media/studio.js")
    part = studio.split("fileRes.ok ? await fileRes.blob()")[1].split(
        "genResult.querySelector")[0]
    assert "error page" in part
    assert part.index("error page") < part.index("createObjectURL")


def test_document_back_and_workspace_close_confirm_before_discard():
    hub = _read("js/features/create/hub.js")
    close = hub.split("const closeEditor = async")[1].split(
        "#ceBack")[0]
    assert close.index("closeConfirmOpen = true") < close.index(
        "showConfirmDialog")
    # Switching tools keeps the editor mounted. Only closing can discard it.
    tabs = _read("js/features/tabs/tabs.js")
    closing = tabs.split("async function closeTabs(")[1].split("async function mountTab(")[0]
    assert closing.index("mounts.some(hasUnsavedDocument)") < closing.index("showConfirmDialog")
    assert closing.index("if (!approvedClose) return") < closing.index("discardWorkspaceDocumentDrafts")
    assert closing.index("if (!approvedClose) return") < closing.index("stopJob(job.id)")


def test_research_switch_and_plan_back_confirms_guarded():
    research = _read("js/features/knowledge/research.js")
    switch = research.split("jobs.addEventListener('change'")[1].split(
        "runCreatedJob")[0]
    assert switch.index("jobs.disabled = true") < switch.index(
        "showConfirmDialog")
    assert "changed while you were deciding" in switch
    back = research.split("armInlineEditorBack(card, {")[1].split(
        "[data-review-plan]")[0]
    assert back.index("planCloseConfirmOpen = true") < back.index(
        "showConfirmDialog")


def test_kept_link_drafts_strip_more_secret_spellings():
    drafts = _read("js/shared/inline_editor_back.js")
    save = drafts.split("function saveFormDraft")[1].split(
        "function restoreFormDraft")[0]
    # RAW-D superseded the whole-name regex with part-wise
    # judging; these spellings strip by their parts now.
    for spelling in ("'secret'", "'token'", "'session'",
                     "'private'", "'clientsecret'"):
        assert spelling in save, spelling


def test_sheet_print_names_hidden_and_outside_area_cells():
    sheet = _read("js/features/create/spreadsheet.js")
    part = sheet.split("function printSheet()")[1].split(
        "function layoutAction")[0]
    assert "hidden row" in part
    assert "outside the print area" in part
    assert part.index("outside the print area") < part.index(
        "window.open")


def test_document_print_names_earlier_version():
    hub = _read("js/features/create/hub.js")
    part = hub.split("[data-doc-print]")[1].split(
        "a.type === 'sheet'")[0]
    assert "earlier version" in part
    assert "viewVersion" in part
