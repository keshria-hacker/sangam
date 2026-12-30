"""P51B79-A: sent prompt must not resurrect as a draft on reload.

Live probe (qwen2.5:0.5b): after a completed reply, reload put the
exact sent prompt back in the composer — the stored unsent draft for
the origin chat still held it. Sent words are held as pending until
success; the unsent-draft copy is dropped at send and at completion.
"""
from pathlib import Path

CHAT = (Path(__file__).resolve().parents[1]
        / "mainfiles/frontend/js/features/chat/chat.js").read_text(
            encoding="utf-8")


def test_send_drops_stored_draft_holding_sent_text():
    assert "composerDrafts.get(originChatId)?.text === draft" in CHAT
    assert "composerDrafts.delete(originChatId);" in CHAT


def test_completion_drops_stored_draft_holding_sent_text():
    assert "composerDrafts.get(done.chatId)?.text === done.text" in CHAT
    assert "composerDrafts.delete(done.chatId);" in CHAT
    # A retyped identical draft in the composer is never erased.
    assert "elements.messageInput?.value !== done.text" in CHAT
