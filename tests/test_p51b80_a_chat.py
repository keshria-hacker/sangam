"""P51B80-A chat defects, live-probed with qwen2.5:0.5b.

1. Clicking the ACTIVE chat in the sidebar mid-reply fell through
   the FIX34-A guards (same id), beginChatHistoryLoad aborted the
   generation and the unsaved turn vanished. Any open/reopen while
   a plain reply is in flight is now refused plainly.
2. Queue-full ate typed words: the 11th queued follow-up showed
   "Queue is full" but the caller cleared the composer anyway.
   queueFollowUp now reports refusal and callers keep the words.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
SIDEBAR = (ROOT / "mainfiles/frontend/js/features/sidebar/sidebar.js"
           ).read_text(encoding="utf-8")


def test_sidebar_open_refuses_while_plain_reply_in_flight():
    assert "if (chatModule.plainReplyInFlight()) {" in SIDEBAR
    assert "plainReplyInFlight() && chatId !== getActiveChatId()" \
        not in SIDEBAR


def test_open_conversation_refuses_reopen_mid_reply():
    assert "if (plainReplyInFlight()) {" in CHAT
    assert "plainReplyInFlight() && chatId !== getActiveChatId()" \
        not in CHAT


def test_queue_full_reports_refusal_and_keeps_words():
    assert "Your words are kept in the box." in CHAT
    # Both send-path callers clear only when actually queued.
    assert CHAT.count(
        "if (queueFollowUp(text, { clearComposer: false })) "
        "clearSentDraft();") == 2
    # Chip path re-enables chips when the queue refuses.
    assert "if (!queueFollowUp(text, { clearComposer: false }))" in CHAT
