"""P48-UI41: chat parity + UI round 41 + mobile latency.

Thinking auto-collapse must not overwrite the user's expand choice,
empty message edits must not silently discard, sidebar/notifications
malformed rows must not blank the surface, inline rename fires once
(Escape really cancels), the telling poll revalidates by ETag, and
Home's recent-chat count is the user's setting. Static pins in
rounds 17-40 style; behaviour probe-verified.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


VIEW = _read("js/features/chat/message_view.js")
SIDEBAR = _read("js/features/sidebar/sidebar.js")
NOTIF = _read("js/features/notifications/notifications.js")
TELLING_JS = _read("js/features/telling/strip.js")
HOME = _read("js/features/home/home.js")
SCHEMA_JS = _read("js/shared/settings_schema.js")
CORE = _read("js/shared/settings_core.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")
NOTIF_ROUTES = (ROOT / "mainfiles/backend/api_routes/notifications_routes.py").read_text(encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")


def test_thinking_auto_collapse_does_not_overwrite_expand_choice():
    # setThinkingPhase('done') closing <details> fired the toggle
    # listener, which recorded remembered=0 + userToggled — so the
    # Expand setting silently stopped working after the first reply.
    assert "programmaticToggle" in VIEW
    # P49 seam: the user choice is also recorded synchronously on
    # summary click — the async toggle event lost the race against
    # the done-phase auto-collapse on a fast-finishing reply.
    assert "querySelector('summary').addEventListener('click'" in VIEW
    # Changing Show thinking in Settings clears the remembered
    # manual choice, so the setting is live again.
    assert "sangam:settings-changed" in VIEW
    assert "showThinking" in VIEW.split("sangam:settings-changed")[1][:400]


def test_empty_message_edit_keeps_editor_and_says_so():
    # Clearing the text and pressing Save silently cancelled the
    # edit and restored the original with no word.
    assert "Message cannot be empty" in VIEW
    # A malformed (non-number) response_time crashed the whole
    # message render via .toFixed on a string.
    assert "Number.isFinite(msg.response_time)" in VIEW


def test_sidebar_malformed_chat_rows_do_not_blank_history():
    # Null/id-less rows crashed renderChatHistory after the
    # container was cleared — a blank sidebar. All three ingress
    # paths (list, search, load-older) normalise.
    assert SIDEBAR.count("normalizeChatRows") >= 4


def test_inline_rename_fires_once_and_escape_cancels():
    # Enter/Escape replaced the input; the blur that followed ran
    # finish(true) again — a double rename, or a rename despite
    # Escape.
    assert "renameFinished" in SIDEBAR


def test_notifications_malformed_rows_render_good_ones():
    # A null row crashed renderList and read as a load failure;
    # the badge count trusted a non-array payload.
    assert "normalizeNotes" in NOTIF


def test_telling_poll_is_conditional():
    # The calm strip polled GET /telling every 60 s with the full
    # body forever on a phone. Unchanged answers now 304 — except
    # while a speak sentence is pending, so a failed voice attempt
    # still retries on the next poll exactly as before.
    assert "X-Sangam-If-None-Match" in TELLING_JS
    assert "conditional_json" in NOTIF_ROUTES
    assert 'payload.get("speak")' in NOTIF_ROUTES


def test_home_recent_count_is_a_setting():
    assert "homeRecentChats" in SCHEMA_JS
    assert '"homeRecentChats"' in CORE
    assert '"homeRecentChats"' in BACKEND
    assert "homeRecentChats" in HOME
    assert "/chats?limit=3" not in HOME


def test_design_records_ui41():
    # DESIGN.md states principles, not round history.
    assert "expand/collapse choice" in DESIGN
    assert "malformed rows never crash" in DESIGN
