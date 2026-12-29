"""P46-UI39: UI round 39 (Design/Poster/Data unseen states) +
design preview-width customization + mobile floors.
Static pins in rounds 17-38 style; behaviour probe-verified."""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


DESIGN = _read("js/features/design/design-studio.js")
POSTER = _read("js/features/design/poster-canvas.js")
DATA = _read("js/features/create/data_analysis.js")
CSS = _read("css/style.css")
SCHEMA = _read("js/shared/settings_schema.js")
CORE = _read("js/shared/settings_core.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")


def test_design_guide_malformed_and_failed_check_keeps_findings():
    assert "normalizeGuideFindings" in DESIGN
    assert "Number(stats.token_count) || 0" in DESIGN
    # A failed check used to wipe the findings shown from the last
    # good check; they now stay, labelled as possibly out of date.
    assert "renderGuideFindings([]);\n      showGuideStatus" not in DESIGN
    assert "may be out of date" in DESIGN


def test_design_guide_file_pick_while_busy_is_not_silent():
    assert "guideBusy) { showGuideStatus('Wait for the current guide check" in DESIGN


def test_design_preview_failure_keeps_shown_preview_labelled_and_openable():
    assert "preview still shows the previous design" in DESIGN
    assert "may be out of date" in DESIGN
    # Open/Download must not be disabled while a preview is shown.
    assert "openBtn.disabled = true;\n      downloadBtn.disabled" not in DESIGN


def test_design_brief_edited_after_generate_labels_preview_stale():
    assert "preview is for the earlier brief" in DESIGN


def test_poster_lists_keep_shown_on_failure_and_malformed():
    assert "data-poster-files-stale" in POSTER
    assert "data-poster-saved-stale" in POSTER
    assert "Array.isArray(data.files)" in POSTER
    assert "Array.isArray(data.artifacts)" in POSTER


def test_poster_save_open_download_never_fake_success():
    assert "The save did not return" in POSTER
    assert "blob.size === 0" in POSTER


def test_poster_image_landing_rechecks_page_and_busy_pick_speaks():
    # onload re-checks the epoch: a page replaced while the picture
    # decoded must not receive the layer.
    assert POSTER.count("epoch !== designEpoch") >= 2
    assert "Wait for the current poster step" in POSTER


def test_data_malformed_rows_and_stats_do_not_crash():
    assert "normalizeColumns" in DATA
    assert "Number.isFinite(Number(s.mean))" in DATA
    assert "Array.isArray(stats?.correlations)" in DATA


def test_data_load_cannot_race_a_starting_run():
    assert "$('#daLoad').disabled = loading || runActive || starting" in DATA
    assert "if (loading || runActive || starting) return;" in DATA


def test_data_ops_edited_after_results_labels_them_stale():
    assert "results below are for the earlier operations" in DATA


def test_data_insert_and_run_start_never_fake_success():
    assert "no report to insert" in DATA
    assert "did not return a run" in DATA
    assert "Array.isArray(preview.columns)" in DATA


def test_design_preview_width_customization():
    assert "key: 'designPreviewWidth'" in SCHEMA
    assert '"designPreviewWidth"' in BACKEND
    assert "designPreviewWidth" in CORE
    assert "getSetting('designPreviewWidth')" in DESIGN


def test_mobile_design_poster_data_targets_44px():
    assert ".design-studio :is(select,input:not([type=\"checkbox\"]):not([type=\"file\"]),textarea){min-height:44px" in CSS
    assert ".poster-studio :is(select,input:not([type=\"checkbox\"]):not([type=\"color\"]):not([type=\"file\"])){min-height:44px" in SURFACES
    assert ".data-analysis :is(select,input:not([type=\"checkbox\"]),textarea){min-height:44px" in CSS
    assert ".data-analysis label:has(> input[type=\"checkbox\"]){min-height:44px" in CSS
    assert ".poster-studio summary{min-height:44px" in SURFACES
