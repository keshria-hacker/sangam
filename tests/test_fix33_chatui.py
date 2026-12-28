"""FIX33-A pins: instant-command welcome, focus hand-offs.

Measured before (probe_fix33/33b/33c_chat.py, real backend +
Chromium): "What is 2+2?" left the 788x387 welcome greeting +
4 suggestion cards + shortcut hints above the 2 messages (and
after a second instant command, 4 messages); clicking a
follow-up chip or a suggestion card dropped focus to <body>
(chip disabled/hidden, card hidden with the welcome); rename
Enter/Escape dropped focus to <body> and the rename input had
no accessible name; picking a tab with the mouse dropped focus
to <body> (only keyboard picks, detail 0, landed on the tab);
opening a chat from the sidebar left focus on the row and left
an active search filter hiding every other chat. After: welcome
leaves on instant sends, focus lands in the composer / chat row
/ new tab, search filter clears on open. Phone: no keyboard
summon (fine-pointer / >900px guards), composer 374x134 held.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
SIDEBAR = (FE / "js/features/sidebar/sidebar.js").read_text(encoding="utf-8")
TABS = (FE / "js/features/tabs/tabs.js").read_text(encoding="utf-8")


def test_instant_command_hides_welcome():
    instant = CHAT[CHAT.index("const done = await instant.tryInstantCommand"):]
    block = instant[:instant.index("const userMsg")]
    assert "elements.welcomeScreen?.classList.add('hidden');" in block
    assert "hideFollowupChips();" in block


def test_followup_chip_click_hands_focus_to_composer():
    chip = CHAT[CHAT.index("chip.addEventListener('click'"):]
    block = chip[:chip.index("return chip;")]
    assert "const chipHadFocus = box.contains(document.activeElement);" in block
    # Focus moves before the queue/send paths, fine pointer only.
    assert block.index("chipHadFocus") < block.index("queueFollowUp")
    assert "window.matchMedia('(pointer: fine)').matches" in block
    assert "elements.messageInput.focus({ preventScroll: true });" in block
    # Insert-to-input path keeps its existing focus.
    assert "insertFollowUpToInput" in block


def test_suggestion_cards_prepare_drafts_without_sending():
    cards = CHAT.split("elements.suggestionCards.forEach", 1)[1].split("const workspaceCommands", 1)[0]
    assert "handleSend(" not in cards
    assert "openToolTab(card.dataset.welcomeTool)" in cards
    assert "dispatchEvent(new Event('input'" in cards
    assert "elements.messageInput.focus({ preventScroll: true });" in cards


def test_rename_input_named_and_focus_returns_to_row():
    rename = SIDEBAR[SIDEBAR.index("function startInlineRename"):]
    block = rename[:rename.index("function appendHistoryStatus")]
    assert "input.setAttribute('aria-label', 'Rename chat: '" in block
    assert "var hadFocus = document.activeElement === input;" in block
    assert "if (hadFocus) item.focus({ preventScroll: true });" in block
    # Once-only finish (Enter/Escape vs blur) is preserved.
    assert "renameFinished" in block
    # Rename keys must not bubble to the row's open handler
    # (Space/Enter reopened the chat; Space never entered the title).
    assert "e.target.closest?.('.chat-rename-input')" in SIDEBAR


def test_tab_picker_mouse_pick_lands_focus_on_new_tab():
    choose = TABS[TABS.index("const choose = (event, open) => {"):]
    block = choose[:choose.index("picker.querySelector('[data-new-chat-workspace]')")]
    assert "event.detail === 0" not in block
    assert "if (id) document.getElementById(`tab-${id}`)?.focus" in block


def test_opening_chat_clears_search_and_focuses_composer_desktop():
    handler = SIDEBAR[SIDEBAR.index("var openHandler = function(e) {"):]
    block = handler[:handler.index("item.addEventListener('click', openHandler);")]
    assert "var wasSearching = Boolean(elements.searchChats?.value.trim());" in block
    # P51B124-G: clearing now goes through clearSearchQuery()
    # (clears the input, aborts the search, re-renders), and a
    # refused open (reply streaming) keeps the filter.
    assert "if (opened === false) return;" in block
    assert "clearSearchQuery();" in block
    # Desktop only: phones close the drawer without a keyboard summon.
    assert "window.innerWidth > 900" in block
    assert "document.getElementById('messageInput')" in block
    # Never steal focus the user moved during the load.
    assert "active === item || active === elements.searchChats" in block
    assert "active?.dataset?.chatId === chat.id" in block
    assert "closeMobileSidebar();" in block
