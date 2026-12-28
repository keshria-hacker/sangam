"""Round AU lane D: create journeys — fresh variants beyond AT.

Defects reproduced before fixing:
- Writing: an empty citation from the model showed a blank
  result with a Copy BibTeX button that copied nothing and
  said a plain "Copied" (rewrite/comments twins, RAT-D).
- Data/media: a guarded download whose reply was a 200 HTML
  or JSON error page (ended sign-in behind a proxy) saved
  that error body under the result/report name; only
  non-OK and empty replies were refused.
- Motion: the template pick confirmed without disabling the
  pick, so a second pick while deciding opened a second
  confirm for a different scene.
- Diagram: Open / import-paste / import-file / catalogue
  chip / type chooser set the one-operation guard only
  after the discard confirm, so a double-click opened two
  confirms and Save could race the deciding; the source
  download toast never named the file that landed.
- Poster: checked — download guards, stale title/size
  naming, draft keep-failure and list-pick freshness all
  already hold (no change).
- Research: Review plan set busy only after the discard
  confirm, so a double-click opened two confirms and could
  create two plans; words edited while deciding joined the
  plan unnamed (snapshot was taken after the confirm).
- Media/studio: a kept link/service-address draft stored
  the whole pasted address, including a secret part
  (?api_key=, ?token=, user:pass@) — keys are never stored.
  Local-edit numbers that could not be kept were silent.
- Podcast: script edits that could not be kept on this
  device were silent, so they vanished on reload unnamed;
  the rendered-audio download toast named earlier script
  but not a music-bed/format pick changed after rendering.
- Slides/document/sheet: Load-latest, Restore-version and
  template-preview confirms had no double-click guard;
  printing an empty document opened a blank page in
  silence; sheet print silently covered only the current
  sheet and dropped cell notes/links with no word.

Rejected with reasons (checked, not defects):
- Research Word/PDF/Markdown exports carry report,
  findings, sources, source notes and double-check whole;
  apiFetch throws on an error reply (re-probed).
- Document/sheet/slides format exports carry footnotes,
  links, tables, code and speaker/cell notes or name what
  a format drops in the export note (probed every format).
- Media provider key stays password-typed, out of the
  kept draft, cleared once the job starts.
- Synchronous local downloads (diagram SVG, subtitles):
  a second deliberate click is a second download.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_writing_empty_citation_refused_plainly():
    writing = _read("js/features/create/writing_studio.js")
    cite = writing.split("[data-ws-cite-run]")[1].split(
        "Rewrite code comments")[0]
    assert "came back empty" in cite
    assert cite.index("came back empty") < cite.index(
        "data-ws-cite-copy")


def test_guarded_downloads_never_save_error_bodies():
    downloads = _read("js/shared/downloads.js")
    guarded = downloads.split("wireGuardedDownloadLinks")[1].split(
        "export function downloadText")[0]
    assert "error page" in guarded
    assert guarded.index("error page") < guarded.index(
        "downloadBlob(blob, name)")
    data = _read("js/features/create/data_analysis.js")
    link = data.split("#daReportLink")[1].split(
        "insertBtn.addEventListener")[0]
    assert "error page" in link
    assert "Nothing was downloaded" in link


def test_motion_template_confirm_guarded_before_it_opens():
    motion = _read("js/features/create/motion.js")
    part = motion.split("templateSelect.addEventListener('change'")[1]
    part = part.split("data-motion-add-step")[0]
    assert part.index("templateSelect.disabled = true") < part.index(
        "showConfirmDialog")
    assert "templateSelect.disabled = false" in part


def test_diagram_confirms_guarded_before_they_open():
    diagrams = _read("js/features/create/diagrams.js")
    for marker, end in (
            ("querySelector('[data-diag-open]')", "querySelector('[data-diag-copy]')"),
            ("querySelector('[data-diag-import-paste]')", "importInput.addEventListener"),
            ("importInput.addEventListener('change'",
             "[data-diag-export-source]")):
        part = diagrams.split(marker)[1].split(end)[0]
        assert part.index("setOpBusy(true)") < part.index(
            "confirmReplace()"), marker
    chip = diagrams.split("picker.querySelectorAll('[data-diag-type]')")[1]
    chip = chip.split("starter diagram")[0]
    assert chip.index("setOpBusy(true)") < chip.index("confirmReplace()")
    chooser = diagrams.split("sel.addEventListener('change'")[1]
    chooser = chooser.split("Type chooser could not be loaded")[0]
    assert chooser.index("setOpBusy(true)") < chooser.index(
        "confirmReplace()")


def test_diagram_source_download_names_the_file():
    diagrams = _read("js/features/create/diagrams.js")
    part = diagrams.split("[data-diag-export-source]")[1].split(
        "currentSvg")[0]
    assert "Downloaded ${name}" in part


def test_research_review_plan_guarded_and_snapshot_first():
    research = _read("js/features/knowledge/research.js")
    part = research.split("querySelector('[data-review-plan]').addEventListener")[1]
    assert part.index("setBusy(true)") < part.index("showConfirmDialog")
    assert part.index("const submitted = signature()") < part.index(
        "showConfirmDialog")
    assert "changed while you were deciding" in part


def test_kept_link_drafts_never_store_the_secret_part():
    drafts = _read("js/shared/inline_editor_back.js")
    save = drafts.split("function saveFormDraft")[1].split(
        "function restoreFormDraft")[0]
    assert "secret part" in save
    assert "api_key" in save and "token" in save
    assert "username" in save


def test_media_local_edit_keep_failure_warned():
    media = _read("js/features/media/media.js")
    part = media.split("fieldsBox.addEventListener('input'")[1].split(
        "wireExtraDraft(panel, 'media-local-edit-fields'")[0]
    assert "could not be kept" in part


def test_podcast_script_keep_failure_warned():
    podcast = _read("js/features/polish/polish.js")
    part = podcast.split("const keepScriptDraft")[1].split(
        "function showEpisode")[0]
    assert "could not be kept" in part
    assert "lost on reload" in part


def test_podcast_download_names_earlier_picks():
    podcast = _read("js/features/polish/polish.js")
    render = podcast.split("[data-pod-render]")[1]
    toast = render.split("Downloaded ${base}")[1][:600]
    assert "data-pod-bed" in toast
    assert "data-pod-format" in toast


def test_document_confirms_guarded_before_they_open():
    hub = _read("js/features/create/hub.js")
    load = hub.split("#ceLoadLatest")[1].split("markDirty")[0]
    assert load.index("disabled = true") < load.index(
        "showConfirmDialog")
    restore = hub.split("#ceRestore')?.addEventListener")[1].split(
        "#ceUndoRestore")[0]
    assert restore.index("disabled = true") < restore.index(
        "showConfirmDialog")
    template = hub.split("wrap.querySelectorAll('[data-tpl]')")[1].split(
        "syncRovingTabStops")[0]
    assert template.index("templateBusy = true") < template.index(
        "previewTemplate")


def test_document_print_refuses_empty():
    hub = _read("js/features/create/hub.js")
    part = hub.split("[data-doc-print]")[1].split("a.type === 'sheet'")[0]
    assert "nothing to print" in part
    assert part.index("nothing to print") < part.index("window.open")


def test_sheet_print_names_what_it_leaves_out():
    sheet = _read("js/features/create/spreadsheet.js")
    part = sheet.split("function printSheet()")[1].split(
        "function layoutAction")[0]
    assert "nothing to print" in part
    assert "Not in this print" in part
    assert "other sheet" in part
    assert "cell notes" in part
