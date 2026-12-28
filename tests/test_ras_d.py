"""Round AS lane D: create journeys — fresh stale/draft/download
variants of the RAQ-D area.

Defects reproduced before fixing:
- Writing: copying twice inside the feedback window captured
  "Copied — earlier words" as the button's own label, so the
  button stayed saying that forever.
- Data: editing operations cancelled a large-run confirmation,
  but editing the CSV/name beside it left the confirmation live
  for data that was no longer on screen.
- Motion: Send-to-chat finishing after another render was
  picked relabelled/re-enabled that render's Send button as
  sent, though it had never been sent.
- Diagram: standalone export recorded the editor words read
  after the import returned as the imported source, so the
  next export reused the earlier diagram as current; brand
  save said a plain "Brand saved" over newer brand words.
- Poster: edits typed while the discard confirm was open were
  discarded by New/Open (the snapshot was taken after it), and
  refreshing the saved list restored the pick from before the
  fetch over a newer pick.
- Research: approving a plan read Source focus / screenshot
  tick after the decide call returned, so picks changed while
  approving silently joined the run; the clarify hint stood
  over a question edited since it was checked.
- Media/podcast: gallery Delete opened a second confirm on a
  double-click; podcast Generate deleted the kept script draft
  before the call, so a failure lost it on reload; refreshing
  the episode list loaded the first episode over the current
  one; rendered audio had no download and said a plain
  "rendered" over unsaved script edits made while rendering.
- Slides: Undo after delete silently did nothing when the
  deck/slide had filled or gone meanwhile.
- Document/sheet: document Delete opened a second confirm on
  a double-click; sheet import minted a fresh idempotency key
  per attempt, so a lost response imported twice on retry.

Rejected with reasons (checked, not defects):
- Writing polish draft stays unstored by its own promise;
  word target beside it is kept and unload warns.
- Media provider key is password-typed, excluded from the
  form draft, and cleared once the job starts.
- Research Word/PDF export reuses the one saved document and
  names a double-check that changed while exporting.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_writing_copy_twice_restores_original_label():
    writing = _read("js/features/create/writing_studio.js")
    copy = writing.split("async function copyText")[1].split(
        "function showError")[0]
    assert "dataset.copyLabel" in copy
    assert "clearTimeout" in copy


def test_data_csv_edit_cancels_large_run_confirmation():
    data = _read("js/features/create/data_analysis.js")
    handler = data.split("['#daCsv', '#daName']")[1].split(
        "opsEl.addEventListener")[0]
    assert "pendingRun = null" in handler
    assert "confirmation was asked" in handler


def test_motion_send_finish_only_touches_its_own_job():
    motion = _read("js/features/create/motion.js")
    send = motion.split("sendChatBtn.addEventListener")[1].split(
        "renderHistory(historyBox, showJob);")[0]
    assert "currentJob === jobToSend" in send


def test_diagram_export_ir_records_submitted_source():
    diagrams = _read("js/features/create/diagrams.js")
    current = diagrams.split("async function currentIr()")[1].split(
        "async function exportStandalone")[0]
    assert current.index("const source = editor.value") < \
        current.index("importIr('mermaid', source)")
    assert "source: editor.value" not in current


def test_diagram_brand_save_names_earlier_brand():
    diagrams = _read("js/features/create/diagrams.js")
    brand = diagrams.split("brandCreate.addEventListener")[1].split(
        "[data-diag-apply-brand]")[0]
    assert "readBrand() !== submitted" in brand
    assert "earlier brand" in brand


def test_poster_new_open_keep_edits_made_while_deciding():
    poster = _read("js/features/design/poster-canvas.js")
    open_part = poster.split(
        "$('[data-poster-open]').addEventListener")[1].split(
        "$('[data-poster-new]')")[0]
    assert open_part.index("const beforeJson = designJson()") < \
        open_part.index("confirmDiscard")
    new_part = poster.split("$('[data-poster-new]')")[1].split(
        "$('[data-poster-delete]')")[0]
    assert new_part.index("const beforeJson = designJson()") < \
        new_part.index("confirmDiscard")
    assert "changed while you were deciding" in new_part


def test_poster_saved_list_refresh_keeps_newer_pick():
    poster = _read("js/features/design/poster-canvas.js")
    refresh = poster.split("async function refreshSavedList()")[1].split(
        "$('[data-poster-open-retry]').addEventListener")[0]
    assert refresh.index("apiGet('/artifacts?type=poster") < \
        refresh.index("const chosenBefore = select.value")


def test_research_approve_uses_picks_from_approve_time():
    research = _read("js/features/knowledge/research.js")
    decide = research.split("const decide = async (decision) => {")[1].split(
        "approveBtn.addEventListener")[0]
    assert decide.index("const pixelRead =") < \
        decide.index("/plan/decide")
    assert decide.index("const focus = selectedFocus()") < \
        decide.index("/plan/decide")


def test_research_clarify_hint_clears_when_question_edited():
    research = _read("js/features/knowledge/research.js")
    handler = research.split("question.addEventListener('input'")[1].split(
        "question.addEventListener('blur'")[0]
    assert "data-clarify" in handler
    assert "textContent = ''" in handler


def test_media_delete_guards_before_confirm():
    studio = _read("js/features/media/studio.js")
    delete = studio.split("[data-delete-job]:not([data-wired])")[1].split(
        "} catch {")[0]
    assert delete.index("b.disabled = true") < \
        delete.index("showConfirmDialog")
    assert "if (!approved) { b.disabled = false; return; }" in delete


def test_podcast_generate_keeps_draft_until_success():
    polish = _read("js/features/polish/polish.js")
    generate = polish.split("[data-pod-generate]")[1].split(
        "[data-pod-save-script]")[0]
    assert generate.index("script/generate") < \
        generate.index("saveExtraDraft('podcast-script', null)")


def test_podcast_refresh_keeps_current_episode_pick():
    polish = _read("js/features/polish/polish.js").split(
        "renderPodcastSection")[1]
    refresh = polish.split("async function refreshList")[1].split(
        "list.addEventListener('change'")[0]
    assert refresh.index("const chosenBefore = list.value") < \
        refresh.index("apiGet('/podcasts')")
    assert "selectId || chosenBefore" in refresh


def test_podcast_render_download_and_earlier_script_named():
    polish = _read("js/features/polish/polish.js")
    render = polish.split("[data-pod-render]")[1].split(
        "voice-lane check")[0]
    assert "Download episode audio" in render
    assert "earlier saved script" in render
    assert "Nothing was downloaded" in render


def test_slide_undo_says_when_it_cannot_restore():
    slides = _read("js/features/create/slide_editor.js")
    assert "Slide was not put back" in slides
    assert "Block was not put back" in slides


def test_document_delete_guards_before_confirm():
    hub = _read("js/features/create/hub.js")
    delete = hub.split("wrap.querySelector('#ceDelete')")[1].split(
        "wireVersionsMenu(wrap)")[0]
    assert delete.index("deletingArtifact = true") < \
        delete.index("showConfirmDialog")
    assert "deletingArtifact = false" in delete.split(
        "showConfirmDialog")[1].split("apiDelete")[0]


def test_sheet_import_key_kept_for_retry():
    hub = _read("js/features/create/hub.js")
    imp = hub.split("onImport: async (file) => {")[1].split(
        "wrap.querySelector('#ceLang')")[0]
    assert "pendingSheetImport" in imp
    assert "pendingSheetImport = null" in imp.split(
        "const data = await res.json();")[1]
