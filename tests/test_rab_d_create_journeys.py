"""Round AB lane D: research/documents/design/media/code exports.

Reproduced in real Chromium (desktop 1280 + phone 390) before
fixing: typed words in Writing (rewrite/clean/comments/reader),
Data (pasted CSV), Motion (scene code) and Diagrams (source)
vanished on reload with no warning — Diagrams came back as the
starter template — and closing the tab never asked for
Writing/Data/Motion. Media studio words were dirty-guarded on
close but still died on reload. A finished research report
could not leave Sangam at all: no download, copy or
save-as-document, only selecting text by hand and losing the
source list. Data report/CSV anchor downloads saved the
server's error reply as the file, and corrupt-result errors
leaked the run id and the word "corrupt".

The writing-polish draft is deliberately not kept: that panel
promises nothing is stored.
"""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_create_surfaces_keep_typed_words_across_reload():
    writing = _read("js/features/create/writing_studio.js")
    assert "wireFormDraft(bodyEl, 'writing'" in writing
    for field in ("data-ws-purge-input", "data-ws-rewrite-input",
                  "data-ws-comments-input", "data-ws-reader-input",
                  "data-ws-cite-title"):
        assert field in writing
    # Polish promises nothing is stored: never in the draft list.
    draft_list = writing.split("const draftFields =")[1].split(";")[0]
    assert "data-ws-polish-input" not in draft_list

    data = _read("js/features/create/data_analysis.js")
    assert "wireFormDraft(container, 'data-analysis'" in data
    for name in ('name="csv"', 'name="dataset-name"',
                 'name="derive-expr"'):
        assert name in data

    motion = _read("js/features/create/motion.js")
    assert "wireFormDraft(bodyEl, 'motion'" in motion
    assert "[data-motion-title], [data-motion-code]" in motion
    # A template pick syncs kept words, never resurrects replaced.
    assert "syncFormDraft(bodyEl)" in motion

    diagrams = _read("js/features/create/diagrams.js")
    assert "wireFormDraft(bodyEl, 'diagram'" in diagrams
    assert "[data-diag-editor], [data-diag-name]" in diagrams
    # Saved/opened diagrams forget the draft; replaces sync it.
    assert diagrams.count("forgetFormDraft(bodyEl)") >= 2
    assert diagrams.count("syncFormDraft(bodyEl)") >= 2

    studio = _read("js/features/media/studio.js")
    assert "wireFormDraft(container, 'media-studio'" in studio
    draft_only = studio.split("only: '#studioText")[1].split("max:")[0]
    assert "genKey" not in draft_only
    # RAF-D superseded the born-off checkpoint: restoring a
    # ticked approval pause only ever adds a pause.
    assert "studioCheckpoint" in draft_only
    # RAE-D: the service address (not a secret) is kept with
    # the kind/model picks; only the key stays unstored.
    assert "genBaseUrl" in draft_only


def test_form_draft_sync_and_forget_helpers_exist():
    helper = _read("js/shared/inline_editor_back.js")
    assert "export function syncFormDraft(root)" in helper
    assert "export function forgetFormDraft(root)" in helper


def test_research_report_can_be_downloaded_whole():
    research = _read("js/features/knowledge/research.js")
    assert "export function researchReportMarkdown(job)" in research
    for heading in ("## Per-question findings",
                    "## How well each claim is backed",
                    "## Sources", "## Source notes", "## Search log"):
        assert heading in research
    for label in ("Download report (Markdown)",
                  "Download report (Word)",
                  "Download report (PDF)"):
        assert label in research
    # Word/PDF save a document and say where it lives.
    assert "also saved in Create → Documents" in research
    assert "Nothing was " in research


def test_data_downloads_never_save_an_error_as_the_file():
    data = _read("js/features/create/data_analysis.js")
    assert "daReportLink" in data and "daDatasetLink" in data
    assert "Nothing was downloaded." in data
    assert "apiFetch(path)" in data


def test_data_analysis_errors_are_plain_and_name_no_run_id():
    routes = (ROOT / "mainfiles" / "backend" / "api_routes"
              / "data_analysis_routes.py").read_text(encoding="utf-8")
    assert "stored result is corrupt" not in routes
    assert "stored run spec is corrupt" not in routes
    assert "could not be read" in routes
    assert "not finished yet. Wait for it to finish" in routes
