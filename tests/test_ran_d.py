"""Round AN lane D: create journeys — downloads whole + honest,
stale picks named, draft survival said plainly.

Defects reproduced before fixing:
- Studio subtitles: words edited while subtitles built left the
  download buttons live for the earlier words, with the hint
  still promising a download; the diagram check beside it
  likewise stood as current. Subtitle downloads also landed
  in silence.
- Motion: picking a render from session history never set the
  scene the video belongs to, so editing afterwards gave no
  "earlier scene" word (or judged against another render's
  scene); and editing back to the rendered scene never cleared
  that word. The guarded video/media downloads landed in
  silence, unlike neighbouring downloads.
- Data: report/CSV downloads and Insert-into-document after
  the operations or data changed said a plain "Downloaded" /
  "Inserted", never that the file/document holds the earlier
  run — including edits made while the run was running.
- Documents export: words typed while exporting were named,
  but a title or code-language pick changed meanwhile was not,
  so the file silently held the earlier title/language.
- Document drafts: if keeping the draft on this device failed
  (storage full/unavailable, or too many drafts), nothing was
  said — the edit vanished on reload with no warning.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_studio_subtitles_edited_while_building_stay_stale():
    studio = _read("js/features/media/studio.js")
    run = studio.split("buttonId: '#studioDubBtn'")[1]
    # After the build lands, the current words are compared with
    # the built source before downloads are offered.
    assert "dubInput.value !== source" in run
    stale = run.split("dubInput.value !== source")[1]
    assert "earlier words" in stale
    assert "btn.disabled = true" in stale or "disabled = !current" in run
    # The download itself says what landed.
    download = studio.split("link.download = `subtitles.")[1].split(
        "bindDraft({")[0]
    assert "Downloaded subtitles." in download


def test_studio_diagram_check_edited_while_validating_is_named():
    studio = _read("js/features/media/studio.js")
    run = studio.split("buttonId: '#studioValidate'")[1].split(
        "const subtitles")[0]
    assert "diagramInput.value !== source" in run
    assert "earlier diagram" in run.split(
        "diagramInput.value !== source")[1]


def test_motion_history_pick_and_revert_stale_words():
    motion = _read("js/features/create/motion.js")
    # The shown video's job is remembered; a history pick (not
    # rendered here) snapshots the scene as picked, so later
    # edits are named earlier-scene instead of judged against
    # another render or not judged at all.
    assert "renderedJobId" in motion
    show = motion.split("const showJob = async (job)")[1].split(
        "const refreshHistory")[0]
    assert "renderedJobId" in show
    assert "sceneSnapshot()" in show
    # Editing back to the rendered scene clears the stale word.
    sync = motion.split("const syncStaleNote = () => {")[1].split(
        "for (const field of")[0]
    assert "else" in sync
    assert "Render succeeded" in sync or "matches" in sync


def test_guarded_media_downloads_say_what_landed():
    downloads = _read("js/shared/downloads.js")
    guarded = downloads.split("wireGuardedDownloadLinks")[1].split(
        "export function downloadText")[0]
    assert "onSuccess" in guarded
    assert guarded.index("downloadBlob(blob, name)") < guarded.index(
        "onSuccess?.(name)")
    for rel in ("js/features/create/motion.js",
                "js/features/media/media.js",
                "js/features/media/studio.js"):
        assert "Downloaded ${name}" in _read(rel), rel


def test_data_download_and_insert_name_the_earlier_run():
    data = _read("js/features/create/data_analysis.js")
    # The run's operations are snapshotted when it starts, so
    # edits during the run count too, not only edits after.
    assert "runSpecKey" in data
    start = data.split("async function startRun")[1]
    assert "thisSpecKey = JSON.stringify(spec)" in start.split(
        "apiPost('/data-analysis/runs'")[0]
    assert "runSpecKey = thisSpecKey" in start
    download = data.split("link.addEventListener('click'")[1].split(
        "const insertBtn")[0]
    assert "earlier" in download
    assert "runStale" in download
    insert = data.split("insertBtn.addEventListener('click'")[1]
    assert "earlier" in insert
    assert "runStale" in insert


def test_document_export_names_stale_title_and_language():
    hub = _read("js/features/create/hub.js")
    source = hub.split("[data-export-source]')?.addEventListener")[1].split(
        "exportMenu?.querySelectorAll('[data-export]')")[0]
    assert "exportedTitle" in source
    assert "earlier title" in source
    assert "earlier language" in source
    fmt = hub.split("exportMenu?.querySelectorAll('[data-export]')")[1].split(
        "wrap.querySelector('#ceLoadLatest')")[0]
    assert "exportedTitle" in fmt
    assert "earlier title" in fmt


def test_document_draft_keep_failure_is_said_plainly():
    drafts = _read("js/features/create/document_drafts.js")
    save = drafts.split("function warnKeepFailed()")[1].split(
        "const scheduleSave")[0]
    # Storage refusing the snapshot (full/unavailable) warns
    # once, like the too-large draft beside it.
    assert "could not be kept" in save
    assert save.count("showToast") >= 2
    # Too many drafts is not a silent no-save either.
    assert "MAX_DRAFTS" in save.split("could not be kept")[0] or \
        "too many" in save
