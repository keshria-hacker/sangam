"""P51B118-C pins: Thinking/streaming/Continue/suggestions.

Collapsed Thinking speaks its current real step, Continue/
Regenerate hide the old reply in place (and its Continue button
while generating), phone keyboard focus is handed to the box.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def test_collapsed_thinking_current_step_is_spoken():
    # Summary is aria-live; the current step must not be aria-hidden.
    assert '<span class="thinking-current"></span>' in VIEW
    assert 'thinking-current" aria-hidden' not in VIEW
    assert 'class="msg-phase-status connecting" aria-live="polite"' in VIEW
    # While open the current step is display:none, so no duplicate.
    assert ".msg-thinking details[open] .thinking-current{display:none;}" in CSS


def test_old_reply_hidden_while_continuing():
    # .msg/.msg.assistant display must not override [hidden].
    assert ".messages>.msg[hidden]{display:none;}" in CSS
    assert "previousReplyNode.hidden = true;" in CHAT
    assert "previousReplyNode.hidden = false;" in CHAT


def test_continue_hidden_while_generating_beats_older_rule():
    older = ".messages > .msg:not(:last-child) .msg-truncated-notice .continue-reply-btn{display:inline-flex;}"
    generating = (".messages[data-generating] .msg :is(.msg-truncated-notice,"
                  ".msg-code-incomplete-notice) .continue-reply-btn{display:none;}")
    assert older in CSS and generating in CSS
    assert CSS.index(older) < CSS.index(generating)


def test_phone_keyboard_continue_focus_handed_to_box():
    assert "|| active.matches(':focus-visible'))) {" in CHAT
    assert "active.matches('.continue-reply-btn, .regenerate-btn')" in CHAT


def test_transparent_output_and_plain_suggestions_stand():
    # Assistant reply has no box; chips stay plain-filtered.
    assert ".msg.assistant{display:block;}" in CSS
    assert ".msg-thinking details{background:transparent;" in CSS
    assert "label.textContent = 'You could ask:';" in CHAT
    assert "vague.has(key)" in CHAT
