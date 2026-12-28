"""Round AO lane D: create journeys — stale results/downloads named,
download names carry the person's own title, draft keep-failure said.

Defects reproduced before fixing (fresh variants of the RAN-D area):
- Writing: a result was named stale only when words changed *while*
  it ran. Editing after the result landed left the earlier result
  (and its Copy button) standing as current with no word said.
- Data: report/CSV downloads landed as analysis-<run-id>.md/.csv
  even though the dataset has a name the person typed, so two
  datasets' files were indistinguishable.
- Motion: the stale note named the earlier scene and Send, but the
  Download toast said a plain "Downloaded <name>".
- Diagrams: standalone/PNG exports named words typed while
  exporting, but a name typed meanwhile was not — the file silently
  held the earlier name.
- Poster: a draft that could not be kept because storage refused
  (not too large) showed plain "Unsaved changes", unlike the
  too-large case beside it.
- Motion steps: the storyboard-steps extra draft's keep result was
  ignored, so steps too large / storage-full vanished on reload
  with no leave warning, beside kept title/code.
- Research: downloading while the double-check was still running
  said the file holds the report/findings/sources and never said
  the check is not in it (Markdown, and Word/PDF finishing first).
- Media studio generation: words/kind changed during the minutes
  a video/music job runs left the result and its download standing
  as current, and the download landed in silence.
- Slides: a picture/artwork finishing loading after the person
  moved to another slide was added to the earlier slide in
  silence — nothing on screen changed, yet exports gained it.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_writing_result_edited_afterwards_is_named_earlier():
    writing = _read("js/features/create/writing_studio.js")
    # One watcher mechanism: a shown result keeps its snapshot and
    # later edits (or editing back) update the stale word.
    assert "watchResultStale" in writing
    assert "data-ws-stale-note" in writing
    for panel in ("reader", "purge", "rewrite", "cite", "comments"):
        assert f"watchResultStale('{panel}'" in writing, panel
    # The reader Copy names stale words as they are at copy time,
    # not as they were when the report landed.
    copy = writing.split("data-ws-reader-copy]')")[1]
    assert "staleNow" in copy.split("copyText(")[0]


def test_data_downloads_carry_the_dataset_name():
    data = _read("js/features/create/data_analysis.js")
    download = data.split("for (const [id,")[1].split(
        "const insertBtn")[0]
    assert "runDatasetName" in download
    assert "-report.md" in download
    # Own letters kept (Hindi dataset names), like poster/diagram.
    assert "\\p{L}" in download


def test_motion_download_names_the_earlier_scene():
    motion = _read("js/features/create/motion.js")
    result = motion.split("function renderResult(")[1].split(
        "function renderHistory")[0]
    assert "earlier scene" in result
    assert "staleCheck" in result
    show = motion.split("const showJob = async (job)")[1].split(
        "const refreshHistory")[0]
    assert "renderResult(resultBox, result" in show
    assert "sceneSnapshot() !== renderedScene" in show


def test_diagram_async_exports_name_the_earlier_name():
    diagrams = _read("js/features/create/diagrams.js")
    standalone = diagrams.split("async function exportStandalone")[1].split(
        "brandCreate.addEventListener")[0]
    assert "earlier name" in standalone
    assert "exportedBase" in standalone
    png = diagrams.split("[data-diag-export-png]")[1]
    assert "earlier name" in png
    assert "exportedBase" in png


def test_poster_draft_keep_failure_is_said_plainly():
    poster = _read("js/features/design/poster-canvas.js")
    sync = poster.split("function syncDirty()")[1].split(
        "function setOpBusy")[0] if "function setOpBusy" in poster.split(
        "function syncDirty()")[1] else poster.split(
        "function syncDirty()")[1][:3000]
    assert "could not be kept on this device" in sync


def test_motion_steps_draft_keep_failure_warns_on_leave():
    motion = _read("js/features/create/motion.js")
    assert "stepsKept" in motion
    save = motion.split("const saveStepsDraft = () => {")[1].split(
        "const onSteps")[0]
    assert "stepsKept = saveExtraDraft" in save
    sync = motion.split("const syncDraft = () =>")[1].split(
        "bodyEl.addEventListener('input', syncDraft)")[0]
    assert "warnOnUnload" in sync
    assert "!stepsKept" in sync


def test_research_download_names_a_running_double_check():
    research = _read("js/features/knowledge/research.js")
    assert "doubleCheckBusy" in research
    check = research.split("check.addEventListener('click'")[1].split(
        "results.append(check)")[0]
    assert "doubleCheckBusy = true" in check
    assert "doubleCheckBusy = false" in check
    export = research.split("const makeButton = (label, format)")[1].split(
        "makeButton('Download report (Markdown)'")[0]
    assert "double-check is still running" in export
    # Both the instant Markdown and the fetched Word/PDF name it.
    assert export.count("still running") >= 2 or \
        "exportedCheckBusy" in export


def test_studio_generation_names_earlier_words_and_download():
    studio = _read("js/features/media/studio.js")
    gen = studio.split("select('#genCreate').addEventListener")[1]
    assert "earlier words" in gen
    assert "readGenDraft() !== submittedGenDraft" in gen
    # RAW-D: the download name carries the submitted prompt
    # now, not one generic generated-video/music name.
    assert "Downloaded ${genName}" in gen


def test_slide_picture_on_another_slide_is_named():
    slides = _read("js/features/create/slide_editor.js")
    for marker in ("async function addArtwork",
                   "querySelector('[data-picture-file]').addEventListener"):
        part = slides.split(marker)[1]
        assert "added to slide" in part, marker
