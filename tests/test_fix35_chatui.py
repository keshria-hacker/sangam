"""FIX35-A pins: send-start isolation, focus hand-offs, queue cap.

Measured before (probe_fix35/35b/35c_chat.py, real backend +
Chromium): with the lazy instant-command chunk delayed 2.2s
(cold-laptop first send), Enter showed no bubble, no Stop and an
idle-looking Send for ~1.6s; words typed in that window glued
onto the sent prompt ("slow start question plus typed more" as
one bubble). Retry after a stream failure and Edit-Save both
dropped keyboard focus to <body> (focused control disabled/
hidden). Five queued follow-ups on phone grew the composer
without bound (252px with only 2 queued; cap is 10). With a
chip attached while generating, Send promised "Queue message"
then refused. After (probe_fix35d): original sends once, typed
words stay as the next draft, Send says Sending… with the
composer aria-busy; Retry/Edit-Save land focus in the box;
queue list caps ~3 rows and scrolls; the button names the
attachment wait. Desktop composer 788x100, phone 374x134 held.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
CSS = (FE / "css/style.css").read_text(encoding="utf-8")


def test_typed_more_during_send_start_is_next_draft():
    inner = CHAT[CHAT.index("async function handleSendInner()"):]
    block = inner[:inner.index("temporaryMode && text")]
    assert "const draftSuffix = () => {" in block
    assert "value.startsWith(draft) ? value.slice(draft.length) : null" in block
    assert "const clearSentDraft = () => {" in block
    # Every clear of the sent words preserves the appended suffix.
    assert CHAT.count("clearSentDraft();") >= 5
    assert "if (!clearSentDraft()) elements.messageInput.value = '';" in CHAT
    # Currency checks accept appended words, reject edited sent words.
    # P51B87-B: files currency is filesCurrent (identity, or
    # both empty after a startup reload — FIX49-E).
    assert "draftSuffix() !== null && filesCurrent" in CHAT
    assert "const filesCurrent = getAttachedFiles() === files" in CHAT
    assert "|| draftSuffix() === null" in CHAT  # upload wait
    # Queueing from the send path must not erase the suffix either.
    assert "if (queueFollowUp(text, { clearComposer: false })) clearSentDraft();" in CHAT


def test_send_start_says_sending():
    start = CHAT[CHAT.index("async function handleSend()"):]
    block = start[:start.index("async function handleSendInner()")]
    assert "elements.composer?.setAttribute('aria-busy', 'true');" in block
    assert "elements.composer?.removeAttribute('aria-busy');" in block
    sync = CHAT[CHAT.index("function syncComposerSendState()"):]
    block = sync[:sync.index("function syncComposerPrefs")]
    assert "const sending = sendStarting && !generating;" in block
    assert "btn.dataset.sending = String(sending);" in block
    assert "'Sending…'" in block
    assert '.send-btn[data-sending="true"]' in CSS


def test_queue_button_names_attachment_wait():
    sync = CHAT[CHAT.index("function syncComposerSendState()"):]
    block = sync[:sync.index("function syncComposerPrefs")]
    assert "const attachmentsWait = queueing" in block
    assert "getAttachedFiles().length > 0 || Boolean(projectSource)" in block
    assert "'Wait for this reply to send attachments'" in block
    # The plain queue promise stays for text-only follow-ups.
    assert "'Queue message — sends after this reply'" in block


def test_retry_and_edit_save_keep_focus():
    retry = CHAT[CHAT.index("elements.retryBtn?.addEventListener('click'"):]
    block = retry[:retry.index("elements.attachBtn")]
    assert "const handFocusToComposer = () => {" in block
    assert block.count("handFocusToComposer();") >= 4
    assert "window.matchMedia('(pointer: fine)').matches" in block
    # Disabling Retry for a generation also hands focus over.
    state = CHAT[CHAT.index("function setSendButtonState"):]
    assert "document.activeElement === elements.retryBtn" in state[:1200]
    # Edit-Save: focus moves before controls disable, scoped to
    # this chat's composer (workspace tabs have their own box).
    save = VIEW[VIEW.index("async function doSave()"):]
    block = save[:save.index("function doCancel()")]
    assert "node.closest('.chat-view')" in block
    assert block.index("composerInput?.focus") < block.index("control.disabled = true")
    assert "document.querySelector('#messageInput')?.focus();" not in block


def test_queue_list_capped_and_scrolls():
    queue = CSS[CSS.index(".chat-queue{"):]
    block = queue[:queue.index(".chat-queue[hidden]")]
    assert "max-height:168px" in block
    assert "overflow-y:auto" in block
    assert "overscroll-behavior:contain" in block
    assert "@media (pointer:coarse){.chat-queue{max-height:196px;}}" in CSS
