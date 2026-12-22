"""P51B81-A chat defects, live-probed with qwen2.5:0.5b.

1. Archiving the active chat mid-reply hid it from the sidebar
   while the reply kept writing into it; archiving it idle left
   it open but invisible, so later messages saved into a chat
   the user could no longer find. Archive now refuses mid-reply
   (like delete, FIX34-A) and closes to a fresh chat when idle.
2. IME-composing Enter/Escape in the rename box finished the
   rename half-written (Hindi candidate confirmation); the
   composer already guarded this, rename now does too.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIDEBAR = (ROOT / "mainfiles/frontend/js/features/sidebar/sidebar.js"
           ).read_text(encoding="utf-8")


def test_archive_refuses_active_chat_mid_reply():
    assert "archived && getIsGenerating() && chatId === getActiveChatId()" \
        in SIDEBAR
    assert "Press Stop first, then archive this chat." in SIDEBAR


def test_archive_active_idle_chat_closes_to_fresh():
    archive = SIDEBAR.split("async function archiveChat", 1)[1]
    archive = archive.split("function openGroupDialog", 1)[0]
    assert "if (archived && getActiveChatId() === chatId)" in archive
    # P51B112-C: side-effect fresh chat keeps the working sidebar view.
    assert "callChatModule('startNewChat', { resetSidebar: false })" in archive


def test_rename_ime_enter_does_not_finish():
    rename = SIDEBAR.split("function startInlineRename", 1)[1]
    rename = rename.split("function appendHistoryStatus", 1)[0]
    assert "if (e.isComposing || e.keyCode === 229) return;" in rename
