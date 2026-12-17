"""P41-UI34: UI round 34 (Studio/Polish/Notifications honesty) +
message-spacing customization + mobile. Static pins in the style of
rounds 17-33; behaviour is probe-verified in Chromium."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


STUDIO = _read("js/features/media/studio.js")
POLISH = _read("js/features/polish/polish.js")
NOTIF = _read("js/features/notifications/notifications.js")
CSS = _read("css/style.css")
SCHEMA = _read("js/shared/settings_schema.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")


def test_studio_gallery_never_fake_empty_or_wiped():
    # Loading is named, not "No pipeline jobs yet" before the answer.
    assert "Loading pipeline jobs" in STUDIO
    # A failed refresh keeps shown jobs, labelled, with retry in place.
    assert "may be out of date" in STUDIO
    assert "data-studio-jobs-retry" in STUDIO
    assert "jobs.dataset.hasJobs" in STUDIO


def test_studio_cancelled_is_terminal_and_polling_is_cheap():
    assert "'succeeded', 'failed', 'cancelled'" in STUDIO
    # No overlap, hidden tabs skip, failures back off (media watchJob parity).
    assert "pollInFlight" in STUDIO
    assert "document.hidden" in STUDIO
    assert "Math.min(15000" in STUDIO


def test_studio_stale_outputs_labelled_and_downloads_held():
    # Editing after a result must not leave it standing as current;
    # subtitle downloads of the earlier words are held.
    assert "for the earlier" in STUDIO
    assert "builtDiagramSource" in STUDIO
    assert "builtSubtitleSource" in STUDIO


def test_studio_generation_draft_tracked_and_poll_honest():
    # Typed generation words warn on tab close (key never tracked).
    assert "genDraftFields" in STUDIO
    assert "setWorkspaceDraftStatus(genSection" in STUDIO
    # Poll failures are named and back off instead of silent forever.
    assert "Still checking" in STUDIO
    assert "genPollDelay" in STUDIO


def test_polish_search_failure_keeps_earlier_results_labelled():
    assert "showing the earlier results" in POLISH
    # Results are not blanked at the start of a search.
    assert "mediaBox.replaceChildren();\n    resultsBox.replaceChildren();\n    try" not in POLISH


def test_polish_created_but_list_refresh_failed_is_honest():
    # A created group/episode whose list refresh failed must not read
    # as "could not create" (that invites a duplicate).
    assert "Group created, but the list could not refresh" in POLISH
    assert "Episode created, but the list could not refresh" in POLISH


def test_polish_podcast_typed_while_saving_or_generating_kept():
    assert "submittedScript" in POLISH
    assert "Your newer edits are kept" in POLISH


def test_polish_podcast_voice_lane_failure_does_not_hide_episodes():
    # Profiles/TTS check and the episode list load independently.
    assert "Could not check the voice lane" in POLISH
    assert "data-pod-retry" in POLISH or "retryStatus" in POLISH


def test_notifications_failure_keeps_shown_list_labelled():
    assert "may be out of date" in NOTIF
    # The shown list is only cleared when there is nothing shown.
    assert "if (!list?.children.length) list?.replaceChildren();" in NOTIF


def test_message_spacing_customization():
    assert "key: 'messageSpacing'" in SCHEMA
    assert '"messageSpacing"' in BACKEND
    # Default writes no rule (exact previous gap); choices are token gaps.
    assert 'body[data-pref-message-spacing="compact"] .messages{gap:var(--space-6);}' in CSS
    assert 'body[data-pref-message-spacing="roomy"] .messages{gap:var(--space-16);}' in CSS
    assert 'data-pref-message-spacing="comfortable"' not in CSS


def test_mobile_summary_targets_44px():
    assert "summary,.tool-tab-body summary{min-height:44px;" in CSS
