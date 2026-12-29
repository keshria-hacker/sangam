"""P40-UI33-MOBILE: UI round 33 (Voice/Media/Teams honesty) + mobile
leftovers + inspector-width customization. Static pins in the style of
rounds 17-32; behaviour is probe-verified in Chromium."""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


VOICE = _read("js/features/voice/studio.js")
MEDIA = _read("js/features/media/media.js")
TEAMS = _read("js/features/teams/teams.js")
CSS = _read("css/style.css")
SCHEMA = _read("js/shared/settings_schema.js")
APPEARANCE = _read("js/features/settings/appearance.js")


def test_voice_clean_and_tidy_keep_words_typed_while_running():
    # Snapshot before the request; a changed field is never overwritten.
    assert "const submittedText = textEl.value;" in VOICE
    assert "textEl.value !== submittedText" in VOICE
    assert "your newer words are kept" in VOICE
    assert "const submittedTranscript = output.value;" in VOICE
    assert "output.value !== submittedTranscript" in VOICE


def test_voice_speak_holds_over_limit_before_spending():
    assert "text.length > 8000" in VOICE
    assert "over the 8,000 limit" in VOICE


def test_voice_transcription_never_wipes_or_fakes_ready():
    # Existing words stay; the new transcript is added below them, and
    # an empty result is named, not announced as ready.
    assert "added below your words" in VOICE
    assert "No words were heard" in VOICE
    assert "output.value = data.text || data.transcript || '';" not in VOICE


def test_voice_list_failure_is_named_with_retry():
    assert "vsVoiceNote" in VOICE
    assert "Could not load the voice list" in VOICE
    assert "loadVoices" in VOICE


def test_voice_stale_audio_is_labelled():
    assert "earlier words" in VOICE
    # Speed is part of what the audio was made from.
    assert "vsSpeed" in VOICE.split("const fingerprint")[1].split(";")[0] \
        or "speedSel" in VOICE


def test_media_ref2_submit_fires_once():
    assert "ref2Busy" in MEDIA
    assert "fetchBtn.disabled = storyBtn.disabled = true" in MEDIA


def test_media_history_search_sequenced_and_capped_note():
    assert "box.dataset.loadVersion !== current" in MEDIA
    assert "Showing ${shown} of ${plural(total" in MEDIA  # P51B89-C: plural-aware cap note


def test_media_jobs_failure_keeps_shown_list():
    assert "may be out of date" in MEDIA
    assert "box.dataset.hasJobs" in MEDIA


def test_media_local_edit_caps_and_field_words():
    # Run stays disabled until capabilities prove an operation exists;
    # switching operation keeps each operation's typed values.
    assert "runBtn.disabled = true;" in MEDIA.split("function renderLocalEditPanel")[1]
    assert "fieldValues" in MEDIA
    assert "Could not check local editing" in MEDIA


def test_media_watch_polling_honest_and_cheap():
    assert "'cancelled'" in MEDIA.split("TERMINAL_JOB_STATUSES")[1].split(";")[0]
    assert "document.hidden" in MEDIA
    assert "pollInFlight" in MEDIA


def test_teams_poll_skips_hidden_and_restart_keeps_newer_words():
    assert "document.hidden" in TEAMS
    assert "section.querySelector('#tmRestartTask').value === task" in TEAMS


def test_mobile_coarse_targets_44():
    block = CSS[CSS.index("P40-UI33"):]
    for sel in (".send-btn", ".sidebar-empty-hint-link",
                ".toast-close", ".chat-item-menu-btn", ".btn-primary"):
        assert sel in block, sel
    assert "44px" in block
    assert ".scroll-bottom-btn{width:44px;height:44px;}" in SURFACES


def test_mobile_drawer_brand_not_duplicated():
    assert ".sidebar-header .brand{display:none;}" in CSS


def test_inspector_width_setting_end_to_end():
    assert "key: 'inspectorWidth'" in SCHEMA
    assert "default: 300" in SCHEMA.split("inspectorWidth")[1].split("}")[0]
    assert "--inspector-width" in APPEARANCE
    assert "width:var(--inspector-width,300px)" in SURFACES.replace(" ", "") \
        or "width: var(--inspector-width, 300px)" in CSS


def test_backend_mirrors_inspector_width():
    from backend.schema_migration import migrate_settings, validate_setting_value

    assert validate_setting_value("inspectorWidth", 420) is True
    assert validate_setting_value("inspectorWidth", 100) is False
    assert validate_setting_value("inspectorWidth", "wide") is False
    migrated, _ = migrate_settings({"inspectorWidth": 9999})
    assert migrated["inspectorWidth"] == 300
