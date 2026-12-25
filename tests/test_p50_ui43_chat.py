"""P50-UI43: chat parity round 43.

Collapsed Thinking must not re-render full reasoning markdown every
stream frame, the More menu must behave like a menu (one open,
outside click closes), empty replies must not fake-save/copy,
feedback toggles must be race-safe and always expose aria-pressed,
editing a message must be IME-safe, auto-scroll-off must still offer
the jump button, and unseen failures (load-older, routing check,
custom actions, panel loads) must say so instead of silence.
Static pins in rounds 17-42 style; behaviour probe-verified.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


CHAT = _read("js/features/chat/chat.js")
VIEW = _read("js/features/chat/message_view.js")
AUTOSCROLL = _read("js/features/chat/autoscroll.js")
SCHEMA_JS = _read("js/shared/settings_schema.js")
CORE = _read("js/shared/settings_core.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")
CSS = _read("css/style.css")


def test_collapsed_thinking_defers_reasoning_render():
    # Every reasoning frame re-rendered the whole markdown (plus a
    # dynamic import) even while the panel was collapsed — jank on
    # weak laptops for text nobody could see.
    assert "pendingReasoning" in VIEW
    assert "renderPendingReasoning" in VIEW
    assert "details.open" in VIEW


def test_more_menu_is_one_open_and_outside_click_closes():
    assert "closeOtherMessageMenus" in VIEW
    assert "document.addEventListener('pointerdown'" in VIEW


def test_empty_reply_actions_say_nothing_to_do():
    assert "Nothing to copy" in VIEW
    assert "Nothing to save" in VIEW


def test_feedback_toggle_race_and_aria_pressed():
    assert 'aria-pressed="${msg.feedback === ' in VIEW
    assert "feedbackSaving" in VIEW


def test_message_edit_is_ime_safe_and_restores_rendering():
    # Enter during IME composition confirms a candidate; it must not
    # save the edit (composer already guards this, the editor didn't).
    assert "e.isComposing" in VIEW
    assert "renderUserMarkdown" in VIEW.split("function doCancel")[1][:400]


def test_autoscroll_off_still_offers_jump_button():
    body = AUTOSCROLL.split("noteNewContent() {")[1].split("},")[0]
    assert "autoScrollResponses" in body


def test_unseen_failures_say_so():
    assert "Could not load older messages" in CHAT
    assert "Routing check could not run" in CHAT
    assert "custom actions could not be loaded" in VIEW
    assert "Could not open that panel" in VIEW


def test_message_action_labels_setting():
    assert "messageActionLabels" in SCHEMA_JS
    assert '"messageActionLabels"' in CORE
    assert '"messageActionLabels"' in BACKEND
    assert "msg-action-label" in VIEW
    assert "data-message-action-labels" in CSS
    assert "messageActionLabels" in CHAT


def test_mobile_floors_for_edit_and_clarify():
    tail = CSS.rsplit("P50-UI43", 1)[-1]
    assert "P50-UI43" in CSS and ".msg-edit-actions button" in tail
    assert ".clarify-btn" in tail


def test_design_records_ui43():
    assert "collapsed Thinking never re-renders unseen" in DESIGN
    assert "empty replies never fake-copy or fake-save" in DESIGN
