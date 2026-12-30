"""P51B123-C pins: chat keyboard focus never drops to <body>.

Code Run restores focus after disabling itself; phone keyboard/
switch activation of a follow-up chip or suggestion card hands
focus to the message box (plain tap summons no keyboard).
Transparent output / Thinking / draft / Speak / Copy pins stand.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def test_run_restores_focus_after_disabling_itself():
    assert "const runHadFocus = document.activeElement === run;" in VIEW
    assert "if (runHadFocus && document.activeElement === document.body" in VIEW
    assert "run.focus({ preventScroll: true });" in VIEW


def test_chip_phone_keyboard_focus_handed_to_box():
    # Captured before disabling the chips drops focus to <body>.
    assert "const chipKbd = document.activeElement?.matches(':focus-visible');" in CHAT
    assert "if (chipHadFocus && (window.matchMedia('(pointer: fine)').matches || chipKbd)) {" in CHAT
    assert CHAT.index("const chipKbd") < CHAT.index("chip.disabled = true;")


def test_card_phone_keyboard_focus_handed_to_box():
    assert "elements.messageInput.focus({ preventScroll: true });" in CHAT.split("elements.suggestionCards.forEach")[1].split("const workspaceCommands")[0]


def test_transparent_thinking_draft_speak_copy_stand():
    assert ".msg.assistant{display:block;}" in CSS
    assert ".msg-thinking details{background:transparent;" in CSS
    assert '<span class="thinking-current"></span>' in VIEW
    assert "label.textContent = 'You could ask:';" in CHAT
    assert "draftBlocksReplacement(card.dataset.prompt || '')" in CHAT
    assert "aria-label=\"Speak: read this message aloud\"" in VIEW
