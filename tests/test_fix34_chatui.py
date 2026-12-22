"""FIX34-A pins: leave guard, stop holds queue, queue-send, preview focus.

Measured before (probe_fix34/34b/34c/34d_chat.py, real backend +
Chromium, fetch-delayed stream): New chat mid-reply aborted
silently — no sidebar row, no reply, the sent prompt resurfaced
as a draft in the new chat (the chat row is only created when
the first reply lands); opening another chat did the same via
beginChatHistoryLoad. Stop drained the queue instantly: the
queued follow-up sent and a new generation started. While
streaming only Stop showed — queueing needed Enter (desktop) or
Shift+Enter (phone, Enter = new line), no tappable control.
Attachment preview Escape landed in the composer when the
upload had finished while the dialog was open (chips rebuilt,
trigger disconnected, replacement lookup was editing-only).
After (probe_fix34e): leaving is refused plainly with the reply
untouched; Stop returns queued words to the box and nothing
sends; Send sits beside Stop as Queue once words exist
(desktop send x1158/stop x1200, no other control moves; phone
model 160->112px, stop corner held); preview Escape returns to
the chip. Desktop composer 788x100 and phone 374x134 held.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
SIDEBAR = (FE / "js/features/sidebar/sidebar.js").read_text(encoding="utf-8")


def test_plain_reply_guard_exempts_council_agent():
    # Council/agent late results are isolated across a switch by
    # design (tabs verifier); only plain replies are refused.
    helper = CHAT[CHAT.index("function plainReplyInFlight()"):]
    block = helper[:helper.index("async function openConversation")]
    assert "getIsGenerating()" in block
    assert "!getAgentModeEnabled()" in block
    assert "getMode() === 'council'" in block


def test_new_chat_refused_while_generating():
    start = CHAT[CHAT.index("async function startNewChat("):]
    block = start[:start.index("releaseInlineChatAudio")]
    assert "if (plainReplyInFlight())" in block
    assert "Starting a new chat now would lose this reply" in block
    assert "return false;" in block
    # Prefill path honours the refusal instead of overwriting.
    prefill = CHAT[CHAT.index("async function startNewChatWithText"):]
    assert "if (await reset === false) return;" in prefill[:600]


def test_open_chat_refused_before_abort():
    # Sidebar: guard sits before beginChatHistoryLoad (which aborts).
    opening = SIDEBAR[SIDEBAR.index("export async function openChat"):]
    block = opening[:opening.index("switchTab('main')")]
    # P51B80-A: guard covers the active chat too — clicking it
    # mid-reply aborted generation and lost the unsaved turn.
    assert "if (chatModule.plainReplyInFlight()) {" in block
    assert block.index("plainReplyInFlight()") < block.index("beginChatHistoryLoad()")
    assert "return false;" in block
    # Refusal keeps the search filter and focus where they were.
    assert "if (opened === false) return;" in SIDEBAR
    # Chat module: same guard, history load begins only after it
    # (covers branch-dialog rows and other direct callers).
    conv = CHAT[CHAT.index("async function openConversation"):]
    head = conv[:conv.index("ensureKnownWorkspaceFiles")]
    assert "if (plainReplyInFlight()) {" in head
    assert head.index("plainReplyInFlight()") < head.index("beginChatHistoryLoad()")
    # Deleting the streaming chat is refused before the confirm.
    delete = SIDEBAR[SIDEBAR.index("export async function deleteChat"):]
    assert delete.index("getIsGenerating()") < delete.index("showConfirmDialog")
    # Phone New chat keeps the drawer open on the reply.
    assert "if (await newChatGuarded()) closeMobileSidebar();" in SIDEBAR


def test_stop_returns_queue_instead_of_sending_it():
    stop = CHAT[CHAT.index("function stopGeneration()"):]
    block = stop[:stop.index("ac.abort()")]
    assert "clearQueue({ restore: true, focus: false })" in block
    assert "scheduleDraftSnapshot();" in block
    # Put-back focus behaviour is opt-out, not removed.
    assert "function restoreQueuedText(texts, { focus = true } = {})" in CHAT
    assert "if (focus) elements.messageInput.focus" in CHAT


def test_queue_send_beside_stop_while_generating():
    sync = CHAT[CHAT.index("function syncComposerSendState()"):]
    block = sync[:sync.index("function syncComposerPrefs")]
    assert "const queueing = generating && hasText;" in block
    assert "btn.classList.toggle('hidden', generating && !hasText);" in block
    assert "'Queue message — sends after this reply'" in block
    # Hiding the focused Send hands focus to the box, not <body>.
    assert "document.activeElement === btn" in block
    # setSendButtonState delegates visibility to the sync.
    state = CHAT[CHAT.index("function setSendButtonState"):]
    assert "sendBtn.classList.add('hidden')" not in state[:state.index("function updateSendAvailability")]
    assert state.count("syncComposerSendState();") >= 2


def test_preview_close_focus_survives_chip_rebuild():
    preview = CHAT[CHAT.index("async function showAttachmentPreview"):]
    block = preview[:preview.index("if (editing) {", preview.index("dialog.addEventListener('close'"))]
    # Replacement chip lookup is no longer editing-only.
    assert "const replacement = elements.fileChips?.querySelector(" in block
    assert "editing ? elements.fileChips" not in block
    assert "(trigger.isConnected ? trigger : replacement || elements.messageInput)?.focus();" in block
