"""P43-UI36-CUSTOM: UI round 36 (Analytics/Setup presets/Workspace
presets honesty) + analytics default-range customization + mobile.
Static pins in rounds 17-35 style; behaviour probe-verified."""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


ANALYTICS = _read("js/features/analytics/analytics.js")
SETUP = _read("js/features/setup-presets/setup_presets.js")
SECTIONS = _read("js/features/settings/sections.js")
CSS = _read("css/style.css")
SCHEMA = _read("js/shared/settings_schema.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")


def test_analytics_failed_refresh_keeps_shown_stats_labelled():
    # A failed refresh must not blank shown usage into fake-empty.
    assert "content.replaceChildren();\n  if (hadContentFocus)" not in ANALYTICS
    assert "may be out of date" in ANALYTICS
    assert "data-analytics-retry" in ANALYTICS


def test_analytics_malformed_rows_do_not_crash_screen():
    # d.day.slice / t.type.replace threw on unexpected shapes.
    assert "day: String(d?.day" in ANALYTICS
    assert "t.type.replace" not in ANALYTICS


def test_analytics_arena_retry_fires_once():
    assert "arenaRetry.disabled = true" in ANALYTICS


def test_setup_preset_preview_failure_keeps_earlier_preview():
    assert "region.innerHTML = '<p class=\"settings-hint\">Preview unavailable.</p>';" not in SETUP
    assert "data-preview-retry" in SETUP
    assert "may be out of date" in SETUP
    # Malformed preview shape is named, not a crash.
    assert "Array.isArray(preview.changes)" in SETUP


def test_setup_preset_apply_refresh_failure_not_fake_success():
    assert "refreshLocalState" in SETUP
    assert "may show old settings" in SETUP


def test_setup_preset_render_race_guarded():
    assert "setupPresetsSeq" in SETUP


def test_workspace_presets_load_failure_has_retry():
    assert "'<p class=\"settings-hint\">Presets unavailable.</p>'" not in SECTIONS
    assert "data-workspace-presets-retry" in SECTIONS


def test_workspace_preset_buttons_really_disabled_while_applying():
    assert "button.disabled = true" in SECTIONS


def test_analytics_default_range_customization():
    assert "key: 'analyticsDefaultRange'" in SCHEMA
    assert '"analyticsDefaultRange"' in BACKEND
    assert "getSetting('analyticsDefaultRange')" in ANALYTICS


def test_mobile_analytics_controls_44px():
    assert ".analytics-controls select,.analytics-controls button{min-height:44px;}" in SURFACES
