"""P51B82-A chat defects, live-probed with qwen2.5:0.5b.

1. "Open in new Chat tab" on the chat whose reply was streaming
   opened a second workspace on the same conversation: the
   in-flight turn was invisible there and an idle composer
   invited a duplicate send into the same chat. It now refuses
   mid-reply, like archive/delete (P51B81-A/FIX34-A).
2. A plain stream error (offline) kept the failed user turn in
   the transcript AND returned its words to the composer;
   pressing Enter appended the same prompt a second time.
   Resending those exact words now retries the failed turn.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIDEBAR = (ROOT / "mainfiles/frontend/js/features/sidebar/sidebar.js"
           ).read_text(encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js"
        ).read_text(encoding="utf-8")


def test_open_tab_refuses_streaming_active_chat():
    menu = SIDEBAR.split("action === 'open-tab'", 1)[1]
    menu = menu.split("action === 'rename'", 1)[0]
    assert "getIsGenerating() && chatId === getActiveChatId()" in menu
    assert "Press Stop first, then open this chat in a new tab." in menu
    # The refusal comes before any workspace is opened.
    assert menu.index("getIsGenerating()") \
        < menu.index("openChatWorkspace(undefined, chatId)")


def test_resending_failed_words_retries_turn_not_duplicate():
    send = CHAT.split("async function handleSendInner", 1)[1]
    assert "text === failedLatest.content.trim()" in send
    assert "interruptedReplies.get(failedLatest)" in send
    assert "runGeneration({ ...failedRecovery, pendingDraftId: pending?.id })" \
        in send
    # Only an unsaved failed turn qualifies; a saved prompt sent
    # again on purpose is a new turn, as before.
    assert "!failedLatest.id" in send
